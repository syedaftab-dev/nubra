import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from planner.config import load_model_registry
from planner.evaluation import AnswerItem, Judgment, load_cases, score
from planner.gateway.accounting import InMemoryBudgetStore, InMemoryRateLimiter, RequestBudget
from planner.gateway.contracts import RequestContext
from planner.gateway.routing import load_pipeline, resolve_registry
from planner.gateway.service import ModelGateway
from scripts.rag_final_evaluation import quote_window
from scripts.rag_saved_judge import (
    PACKET_LIMIT,
    SavedJudge,
    binding_error,
    header_delay,
    packet_data,
    response_format,
)

ARTIFACTS = Path("data/processed/rag-final")


def test_quote_window_bounds():
    quoted = "An order must carry a client-specific identifier."
    source = "left " * 80 + quoted + " right" * 80
    assert quote_window(source, quoted) == source[250 : 400 + len(quoted) + 150]
    assert quote_window(source, quoted, 0) == quoted


def test_native_schema_has_disjoint_exact_keys_and_nullable_final_ids():
    schema = response_format(["S05.k01"], ["raw:plan:1"], ["final:plan:1"])
    assert schema["json_schema"]["strict"] is True
    props = schema["json_schema"]["schema"]["properties"]
    assert props["key_points"]["required"] == ["S05.k01"]
    assert props["claims"]["required"] == ["raw:plan:1"]
    assert props["key_points"]["properties"]["S05.k01"]["anyOf"][0]["enum"] == ["final:plan:1"]
    assert props["claims"]["additionalProperties"] is False
    assert header_delay("1m2.5s") == 62.5
    assert header_delay("750ms") == 0.75


@pytest.mark.asyncio
async def test_fixed_judge_rotates_credentials_with_independent_counters(tmp_path, monkeypatch):
    from scripts import rag_saved_judge

    monkeypatch.setattr(rag_saved_judge, "ROOT", tmp_path)
    monkeypatch.setattr(rag_saved_judge, "time_left", lambda: 60)
    model = "groq-rag-judge"
    models = load_model_registry(Path("config/models-rag-free.yaml"))
    registry = resolve_registry(models, {"GROQ_API_KEY": "primary-test-fixture"})
    first = registry.models[model].credential
    second = (
        resolve_registry(models, {"GROQ_API_KEY": "secondary-test-fixture"})
        .models[model]
        .credential
    )
    redis = SimpleNamespace(eval=AsyncMock(side_effect=[1, 1, 0, 1, 1]))
    async with ModelGateway(
        registry, InMemoryBudgetStore(Decimal(5)), InMemoryRateLimiter()
    ) as gateway:
        harness = SavedJudge(gateway, redis, credentials={"key1": first, "key2": second})
        harness.key_limit = 100
        harness.run_tokens = Counter(key1=80)
        seen = []

        async def generate(request, **kwargs):
            seen.append(gateway.registry.models[request.model_id].credential)
            assert kwargs == {"optimization": True, "fallback": ()}
            return SimpleNamespace(input_tokens=10, output_tokens=10)

        monkeypatch.setattr(gateway, "generate", generate)
        request = SimpleNamespace(
            context=RequestContext(RequestBudget(Decimal("0.25"))),
            model_id=model,
            deadline=monotonic() + 30,
        )
        await harness.dispatch(request, 20)
        await harness.dispatch(request, 20)
        assert seen == [first, second]
        calls = redis.eval.await_args_list
        assert calls[0].args[2:5] == rag_saved_judge.daily_keys("key1")
        assert calls[3].args[2:5] == rag_saved_judge.daily_keys("key2")
        assert harness.run_tokens == {"key1": 100, "key2": 20}
        assert gateway.registry is registry


def artifact_items(answer, side):
    output = []
    for group, kind, left, right in (
        ("plan", "plan", "step", "why"),
        ("not_allowed", "not_allowed", "what", "alternative"),
        ("open_questions", "open_question", "question", "why_unclear"),
    ):
        for i, item in enumerate(answer[group], 1):
            quotes = tuple(
                (cite.get("evidence_id", cite.get("document")), cite["quote"])
                for cite in item.get("citations", ())
            )
            anchors = frozenset(
                ("doc_" + c["document"][:2], c["page"])
                for c in item.get("citations", ())
                if "document" in c
            )
            output.append(
                AnswerItem(
                    f"{side}:{kind}:{i}",
                    kind,
                    (item[left], item[right]),
                    tuple(k for k, _ in quotes),
                    quotes,
                    anchors,
                    bool(quotes) or kind == "open_question",
                )
            )
    return output


@pytest.mark.asyncio
@pytest.mark.parametrize("folder", ["flashlite-schema", "gemini38-medium"])
async def test_saved_s05_keypoints_claims_and_scoring(folder):
    path = ARTIFACTS / folder / "S05-answer.json"
    dataset = Path("eval/scenarios.jsonl")
    if not path.exists() or not dataset.exists():
        pytest.skip("Saved local S05 artifact and local data required")
    saved = json.loads(path.read_text(encoding="utf-8"))
    raw = artifact_items(saved["draft"], "raw")
    final = artifact_items(saved["answer"], "final")
    evidence = {}
    for item in (*raw, *final):
        for key, quote in item.quote_texts:
            evidence.setdefault(key, {"id": key, "windows": {}})["windows"][quote] = quote
    case = next(case for case in load_cases(dataset) if case.id == "S05")
    model_path = Path("config/models-rag-free.yaml")
    models = load_model_registry(model_path)
    registry = resolve_registry(models, {"GROQ_API_KEY": "offline-fixture"})
    pipeline = load_pipeline(Path("config/pipeline-rag-free.yaml"), models)
    ctx = RequestContext(RequestBudget(Decimal("0.25")))
    async with ModelGateway(
        registry, InMemoryBudgetStore(Decimal(5)), InMemoryRateLimiter(), pipeline=pipeline
    ) as gateway:
        harness = SavedJudge(gateway, None)
        deadline = monotonic() + 30
        points = harness.fitting_packet(case, final, evidence, ctx, deadline, key_points=True)
        raw_claim = next(item for item in raw if item.kind != "open_question")
        claims = packet_data(case, [raw_claim], evidence, key_points=False, surround=150)
        assert points[1] == [point.id for point in case.key_points] and points[2] == []
        assert claims[1] == [] and claims[2] == [raw_claim.id]
        assert claims[0]["rubric"] == []
        assert harness.prepare(ctx, deadline, points)[1] <= PACKET_LIMIT
        assert harness.prepare(ctx, deadline, claims)[1] <= PACKET_LIMIT
        if folder == "flashlite-schema":
            bad = Judgment.model_validate_json((path.parent / "S05-judge.json").read_text())
            assert "claims expected IDs" in binding_error(bad, points[1], points[2], points[3])
        else:
            bad = Judgment(
                key_points={}, claims={key: "supported" for key in points[1]}, scenario_correct=True
            )
        good = Judgment(key_points=dict.fromkeys(points[1]), claims={}, scenario_correct=False)
        harness.dispatch = AsyncMock(
            side_effect=[
                SimpleNamespace(text=bad.model_dump_json()),
                SimpleNamespace(text=good.model_dump_json()),
            ]
        )
        assert await harness.judge_packet(ctx, deadline, points) == good
        assert harness.dispatch.await_count == 2
        corrected, size = harness.dispatch.await_args.args
        assert "previous_output_mismatch" in corrected.messages[-1].content and size <= PACKET_LIMIT
        combined = good.model_copy(
            update={
                "claims": {
                    item.id: "supported" for item in (*raw, *final) if item.kind != "open_question"
                }
            }
        )
        assert score(case, raw, final, combined)["kp"] == 0


@pytest.mark.asyncio
async def test_failed_judgment_records_error_and_continues(tmp_path, monkeypatch):
    from planner.config import Settings
    from planner.gateway.contracts import GatewayError
    from scripts import rag_saved_judge

    folder = tmp_path / "flashlite"
    folder.mkdir()
    monkeypatch.setattr(rag_saved_judge, "ROOT", tmp_path)
    monkeypatch.setattr(rag_saved_judge, "time_left", lambda: 60)
    for case_id in ("S01", "S02"):
        (folder / f"{case_id}-result.json").write_text(
            json.dumps(
                {
                    "id": case_id,
                    "planner": "flashlite",
                    "schema_valid": True,
                    "answer_latency_ms": 10,
                    "input_tokens": 20,
                    "output_tokens": 30,
                    "cost_usd": 0,
                    "attempts": [],
                }
            )
        )
    cases = [SimpleNamespace(id=case_id, key_points=()) for case_id in ("S01", "S02")]
    fixed = Judgment(key_points={}, claims={}, scenario_correct=True)
    judge = SimpleNamespace(
        judge=AsyncMock(
            side_effect=[
                GatewayError("schema_validation"),
                (fixed, {"kp": 1, "gc": None, "st": 1, "quality": 1, "missed_key_points": {}}),
            ]
        )
    )
    assert await rag_saved_judge.run_folder(judge, Settings(), cases, "flashlite")
    assert judge.judge.await_count == 2
    first = json.loads((folder / "S01-judged.json").read_text())
    second = json.loads((folder / "S02-judged.json").read_text())
    assert first["status"] == "judge_failed" and "quality" not in first
    assert second["status"] == "judged" and second["quality"] == 1
