from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from demo_analyzer_retrieval import mock_gateway, mock_reply
from test_amendment_planner import AS_OF, QUOTE, chunk, resolver, state
from test_verification import draft, step

from planner.amendments import ResolvedContext
from planner.analyzer import ScenarioAnalysis
from planner.full_context import FullContextGateway, bind_aliases, full_context_state
from planner.gateway import Message
from planner.gateway.adapters import OpenAIAdapter
from planner.gateway.contracts import GatewayError
from planner.planning import (
    FULL_CONTEXT_PROMPT,
    FullContextPlannerEnvelope,
    UnverifiedPlanDraft,
    _validate_full_context_items,
    plan_scenario,
)
from planner.verification import VerificationBatch


def test_short_ids_accept_only_the_trusted_page_suffix():
    hit = chunk("hash", "old", 2)
    entry = resolver().annotate(hit, as_of=AS_OF)
    resolved = ResolvedContext(AS_OF, (entry,), {"e1": ("hash",)}, ())
    for name, expected in (("E1", "hash"), ("E1 p2", "hash"), ("E1 p99", "E1 p99")):
        result = bind_aliases(draft(step(key=name)), resolved, {"hash": "E1"})
        assert result.plan[0].citations[0].evidence_id == expected


def test_full_context_item_validation_drops_wrong_shapes_individually():
    original = state()
    item = step()
    envelope = FullContextPlannerEnvelope.model_validate(
        {
            "plan": [
                item,
                {"claim": "wrong field name"},
                {"fact": "wrong field name"},
                {"text": "wrong field name"},
                {"element_id": "e1", "step": "wrong singular field"},
                {"element_ids": ["e1"], "step": "x", "why": "y", "quotes": []},
            ],
            "not_allowed": [
                {
                    "element_ids": ["e1"],
                    "what": "No",
                    "compliant_alternative": "wrong field name",
                    "citations": [],
                }
            ],
            "open_questions": [],
        }
    )
    result = _validate_full_context_items(envelope, original)
    assert len(result.plan) == 1
    assert len(original.full_context_dropped) == 6
    assert all(entry["reason"] for entry in original.full_context_dropped)


def test_full_context_prompt_names_only_the_project_schema():
    assert '"element_ids":["e1"]' in FULL_CONTEXT_PROMPT
    assert '"evidence_id":"E1"' in FULL_CONTEXT_PROMPT
    assert "at most 16 items" in FULL_CONTEXT_PROMPT
    assert "claim" not in FULL_CONTEXT_PROMPT.lower()
    assert "fact" not in FULL_CONTEXT_PROMPT.lower()


def test_full_context_fenced_json_is_stripped_before_validation():
    from planner.gateway.service import validate_json

    value = validate_json(
        '```json\n{"plan":[],"not_allowed":[],"open_questions":[]}\n```',
        FullContextPlannerEnvelope,
    )
    assert value.plan == ()


@pytest.mark.asyncio
async def test_full_context_planner_sends_native_json_schema():
    hit = chunk("full-hit", "old", 2)
    original = replace(state(hit), full_context=True)
    resolved = ResolvedContext(
        AS_OF, (resolver().annotate(hit, as_of=AS_OF),), {"e1": (hit.chunk_id,)}, ()
    )
    base = mock_gateway(lambda request: mock_reply({}))
    base_request_for = base.request_for
    envelope = FullContextPlannerEnvelope.model_validate(
        {"plan": [step(key="E1")], "not_allowed": [], "open_questions": []}
    )
    captured = {}

    def request_for(stage, messages, context, *, deadline):
        return base_request_for(stage, messages, context, deadline=deadline)

    async def generate_json(request, schema, **kwargs):
        captured["request"] = request
        captured["schema"] = schema
        return envelope

    base.generate_json = generate_json
    base.request_for = request_for
    result = await plan_scenario(original, resolved, base)
    assert result.plan
    request = captured["request"]
    assert request.single_attempt
    assert request.response_format["type"] == "json_schema"
    assert request.response_format["json_schema"]["schema"]["required"] == [
        "plan",
        "not_allowed",
        "open_questions",
    ]
    prepared = OpenAIAdapter().build(
        base.registry.models[request.model_id], request, request.max_output_tokens
    )
    assert prepared.body["response_format"] == request.response_format


@pytest.mark.asyncio
async def test_full_context_keeps_all_eligible_chunks_without_retrieval_caps():
    hits = [chunk(f"h{i}", "old", 1, trusted_text=QUOTE) for i in range(20)]
    hits += [chunk("history", "old", 2, content_type="footnote_history")]
    retriever = SimpleNamespace(client=AsyncMock(), collection="test")
    retriever.client.scroll.return_value = (
        [SimpleNamespace(payload=h.model_dump()) for h in hits],
        None,
    )
    original = state(hits[0])
    gateway = SimpleNamespace(
        generate_json=AsyncMock(return_value=original.analysis),
        request_for=lambda *a, **kw: object(),
    )
    result = await full_context_state(
        {"scenario": original.scenario, "context": original.context, "deadline": original.deadline},
        gateway,
        retriever,
        resolver(),
        AS_OF,
    )
    assert len(result.evidence.chunks) == 20
    assert result.evidence_token_limit is None and result.full_context


@pytest.mark.asyncio
async def test_durable_cache_does_not_repeat_finished_provider_calls(tmp_path):
    calls = []
    body = {"elements": [{"id": "e1", "concern": "API", "queries": ["API"]}]}

    def provider(request):
        calls.append(request)
        return mock_reply(body)

    base = mock_gateway(provider)
    request = base.request_for(
        "analyzer",
        (Message(role="user", content="Synthetic test"),),
        state().context,
        deadline=state().deadline,
    )
    async with FullContextGateway(
        base.registry,
        base.budgets,
        base.limiter,
        pipeline=base.pipeline,
        transport=httpx.MockTransport(provider),
        cache=tmp_path,
    ) as gateway:
        first, _ = await gateway.generate_json_with_response(request, ScenarioAnalysis)
    assert len(request.context.attempts) == 1
    resumed_context = state().context
    async with FullContextGateway(
        base.registry,
        base.budgets,
        base.limiter,
        pipeline=base.pipeline,
        transport=httpx.MockTransport(provider),
        cache=tmp_path,
    ) as gateway:
        resumed_request = request.model_copy(update={"context": resumed_context})
        resumed, _ = await gateway.generate_json_with_response(resumed_request, ScenarioAnalysis)
    assert resumed == first and len(calls) == 1
    assert len(resumed_context.attempts) == 1
    assert len([p for p in tmp_path.glob("*.json") if not p.name.endswith(".wire.json")]) == 1
    await base.aclose()


@pytest.mark.asyncio
async def test_single_attempt_blocks_json_reasks_and_repeat_after_failure(tmp_path):
    calls = []

    def provider(request):
        calls.append(request)
        return mock_reply({"invalid": True})

    base = mock_gateway(provider)
    request = base.request_for(
        "analyzer",
        (Message(role="user", content="Synthetic test"),),
        state().context,
        deadline=state().deadline,
    )
    async with FullContextGateway(
        base.registry,
        base.budgets,
        base.limiter,
        pipeline=base.pipeline,
        transport=httpx.MockTransport(provider),
        cache=tmp_path,
    ) as gateway:
        for _ in range(2):
            with pytest.raises(GatewayError):
                await gateway.generate_json_with_response(request, ScenarioAnalysis)
    assert len(calls) == 1
    await base.aclose()


@pytest.mark.asyncio
async def test_full_context_verifier_gets_one_json_correction_attempt(tmp_path):
    calls = []

    def provider(request):
        calls.append(request)
        return mock_reply(
            {"claims": [], "gaps": []} if len(calls) == 2 else {"claims": "malformed"}
        )

    base = mock_gateway(provider)
    context = state().context
    request = base.request_for(
        "verifier",
        (Message(role="user", content='{"claims":[],"gaps":[]}'),),
        context,
        deadline=state().deadline,
    )
    async with FullContextGateway(
        base.registry,
        base.budgets,
        base.limiter,
        pipeline=base.pipeline,
        transport=httpx.MockTransport(provider),
        cache=tmp_path,
    ) as gateway:
        result = await gateway.generate_json_with_response(request, VerificationBatch)
    assert result[0].claims == () and result[0].gaps == ()
    assert len(calls) == 2
    assert "valid JSON" in calls[1].content.decode()
    await base.aclose()


@pytest.mark.asyncio
async def test_planner_uses_redis_spacing_and_only_one_dispatch(tmp_path):
    calls = []

    def provider(request):
        calls.append(request)
        return mock_reply(draft(step()).model_dump(mode="json"))

    base = mock_gateway(provider)
    redis = AsyncMock()
    redis.eval.return_value = 0
    request = base.request_for(
        "planner",
        (Message(role="user", content="Synthetic test"),),
        state().context,
        deadline=state().deadline,
    )
    async with FullContextGateway(
        base.registry,
        base.budgets,
        base.limiter,
        pipeline=base.pipeline,
        transport=httpx.MockTransport(provider),
        cache=tmp_path,
        spacing_redis=redis,
    ) as gateway:
        await gateway.generate_json_with_response(request, UnverifiedPlanDraft)
        await gateway.generate_json_with_response(request, UnverifiedPlanDraft)
    assert len(calls) == 1
    redis.eval.assert_awaited_once()
    await base.aclose()


def test_configured_strong_planner_has_32768_high_reasoning():
    from pathlib import Path

    from planner.config import load_model_registry
    from planner.gateway.routing import load_pipeline

    models = load_model_registry(Path("config/models-full-context.yaml"))
    model = next(model for model in models.models if model.id == "gemini-planner")
    pipeline = load_pipeline(Path("config/pipeline-full-context.yaml"), models)
    assert model.output_limit == pipeline.route("planner").max_output_tokens == 32768
    by_id = {entry.id: entry for entry in models.models}
    assert by_id[pipeline.route("verifier").model].model == "gemini-3.5-flash-lite"
    assert by_id[pipeline.route("judge").model].model == "openai/gpt-oss-120b"
    assert model.extra_body["reasoning_effort"] == "high"
    assert not model.price_per_million_tokens.input and not model.price_per_million_tokens.output


def test_failed_first_case_is_reported_as_zero_of_twenty_two(tmp_path):
    from scripts.full_context_batch import progress_report

    cases = [SimpleNamespace(id=f"S{i:02d}") for i in range(1, 23)]
    report = progress_report(cases, [{"id": "S01", "error": "schema_validation"}], 2.0, tmp_path)
    assert report["status"] == "partial" and report["completed"] == 0
    assert report["unfinished_ids"] == [case.id for case in cases]
    assert report["metrics_on_completed_cases_only"] is None


@pytest.mark.parametrize(
    "body",
    [
        '[{"error":{"code":503,"message":"High demand","status":"UNAVAILABLE"}}]',
        "<html>Service unavailable</html>",
    ],
)
def test_partial_report_preserves_non_object_provider_failures(tmp_path, body):
    import json

    from scripts.full_context_batch import progress_report

    (tmp_path / "failure.wire.json").write_text(
        json.dumps({"case_id": "S01", "status": 503, "body": body}), encoding="utf-8"
    )
    report = progress_report(
        [SimpleNamespace(id="S01", scenario="Synthetic")],
        [{"id": "S01", "error": "provider_error"}],
        1,
        tmp_path,
    )
    assert report["completed"] == 0
    assert report["provider_usage"][0]["status"] == 503
    assert report["provider_usage"][0]["usage"] is None
    if body.startswith("["):
        assert report["provider_usage"][0]["provider_errors"][0]["code"] == 503
