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
from planner.gateway.contracts import GatewayError
from planner.planning import UnverifiedPlanDraft


def test_short_ids_accept_only_the_trusted_page_suffix():
    hit = chunk("hash", "old", 2)
    entry = resolver().annotate(hit, as_of=AS_OF)
    resolved = ResolvedContext(AS_OF, (entry,), {"e1": ("hash",)}, ())
    for name, expected in (("E1", "hash"), ("E1 p2", "hash"), ("E1 p99", "E1 p99")):
        result = bind_aliases(draft(step(key=name)), resolved, {"hash": "E1"})
        assert result.plan[0].citations[0].evidence_id == expected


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
    async with FullContextGateway(
        base.registry,
        base.budgets,
        base.limiter,
        pipeline=base.pipeline,
        transport=httpx.MockTransport(provider),
        cache=tmp_path,
    ) as gateway:
        second, _ = await gateway.generate_json_with_response(request, ScenarioAnalysis)
    assert first == second and len(calls) == 1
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
