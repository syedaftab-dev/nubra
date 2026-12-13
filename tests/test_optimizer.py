import asyncio
from argparse import Namespace
from decimal import Decimal
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from pydantic import BaseModel
from qdrant_client import AsyncQdrantClient
from test_evaluation import case

from planner.config import Settings
from planner.documents import InputError
from planner.gateway import Message, RequestContext
from planner.gateway.accounting import InMemoryBudgetStore, InMemoryRateLimiter, RequestBudget
from planner.gateway.contracts import GatewayError
from planner.gateway.redis_budget import LedgerStatus
from planner.optimizer import (
    STAGES,
    Combination,
    ExperimentGateway,
    Trial,
    load_search_config,
    plan_search,
    prepare_reports,
    proxy,
    publish_selection,
    run_optimizer,
    search,
)
from planner.runtime import build_mock_runtime, resolve_mock_registry

REFERENCE = Combination("reference", "reference", "reference")
CANDIDATES = {stage: ("reference", "cheap") for stage in STAGES}


def test_archive_existing_optimizer_reports_and_resume_matching_identity(tmp_path):
    existing = {
        "optimize.csv": "previous report\n",
        "per_trial_cases.jsonl": "previous cases\n",
        "optimizer_run.json": '{"run_id":"previous"}\n',
    }
    for name, body in existing.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    identity = {"run_id": "new"}
    assert not prepare_reports(tmp_path, identity)
    (archive,) = (tmp_path / "archive").glob("previous-*Z")
    assert {p.name: p.read_text(encoding="utf-8") for p in archive.iterdir()} == existing
    assert prepare_reports(tmp_path, identity)
    assert list((tmp_path / "archive").iterdir()) == [archive]


def test_preflight_reduces_screening_then_finalists_or_explains_minimum():
    scenarios = [case()] * 4
    cap = Decimal("0.05")
    plan = plan_search(scenarios, cap, Decimal("0.65"), 4, 1)
    assert (plan.cases_per_category, plan.additional_finalists) == (1, 2)
    assert "screen up to 1 per category" in plan.message
    plan = plan_search(scenarios, cap, Decimal("0.45"), 4, 1)
    assert (plan.cases_per_category, plan.additional_finalists) == (1, 1)
    plan = plan_search(scenarios, cap, Decimal("0.20"), 4, 1)
    assert (plan.cases_per_category, plan.additional_finalists) == (0, 0)
    assert "complete reference only" in plan.message
    with pytest.raises(InputError, match=r"\$0\.20.*\$0\.19.*--budget-usd"):
        plan_search(scenarios, cap, Decimal("0.19"), 4, 1)


@pytest.mark.asyncio
async def test_shipped_optimizer_runs_with_custom_registry_and_resumes(tmp_path, monkeypatch):
    import planner.optimizer as optimizer

    models = yaml.safe_load(Path("config/models-mock.yaml").read_text(encoding="utf-8"))
    model_ids = ("external-standard", "external-economy", "external-judge")
    for model, model_id in zip(models["models"], model_ids, strict=True):
        model.update(id=model_id, model=model_id)
    registry_path = tmp_path / "models.yaml"
    registry_path.write_text(yaml.safe_dump(models), encoding="utf-8")
    pipeline_path = tmp_path / "pipeline.yaml"
    pipeline_path.write_text(
        yaml.safe_dump(
            {
                "stages": {
                    stage: {
                        "model": model_ids[2] if stage == "judge" else model_ids[0],
                        "max_output_tokens": 1000,
                    }
                    for stage in (*STAGES, "judge")
                }
            }
        ),
        encoding="utf-8",
    )
    config_path = Path("config/optimizer-live.yaml")
    config = load_search_config(config_path, registry_path, pipeline_path)
    assert all(models == model_ids for models in config.candidates.values())
    assert config.max_case_cost_usd == Decimal("0.05")
    uncapped = tmp_path / "uncapped.yaml"
    uncapped.write_text("cases_per_category: 1\n", encoding="utf-8")
    assert load_search_config(uncapped, registry_path, pipeline_path).max_case_cost_usd > 0
    args = Namespace(
        mock=True,
        eval=Path("eval/scenarios.jsonl"),
        registry=registry_path,
        pipeline=pipeline_path,
        selected=tmp_path / "selected.yaml",
        config=config_path,
        output=tmp_path / "reports",
        model_cache=tmp_path / "embeddings",
        run_id="test",
        min_quality=0.80,
        budget_usd=Decimal("5"),
    )
    args.output.mkdir()
    (args.output / "optimize.csv").write_text("shipped result\n", encoding="utf-8")
    redis = SimpleNamespace(aclose=AsyncMock(), lock=lambda *_, **__: AsyncMock())
    monkeypatch.setattr(optimizer, "create_redis_client", lambda _: redis)
    monkeypatch.setattr(optimizer, "create_qdrant_client", lambda _: AsyncMock())
    monkeypatch.setattr(
        optimizer,
        "published_manifest",
        AsyncMock(return_value=SimpleNamespace(fingerprint="index", collection="index")),
    )
    ledger = LedgerStatus(Decimal(5), Decimal(0), Decimal(0), Decimal(0), 0, 0)
    monkeypatch.setattr(
        optimizer,
        "RedisBudgetStore",
        lambda *_, **__: SimpleNamespace(status=AsyncMock(return_value=ledger)),
    )
    calls = []

    async def evaluate(runtime, settings, scenario, **kwargs):
        routes = runtime.gateway.pipeline.stages
        combination = Combination(*(getattr(routes, stage).model for stage in STAGES))
        assert routes.judge.model == model_ids[2]
        calls.append(combination)
        return evaluated(scenario, combination, gate_quality=0.92)

    monkeypatch.setattr(optimizer, "evaluate_case", evaluate)
    result = await run_optimizer(args)
    assert result["status"] == "selected"
    assert result["trials"][0]["case_count"] == 22
    assert all(value in model_ids for row in calls for value in vars(row).values())
    assert args.selected.exists() and (args.output / "optimize.csv").exists()
    assert len(list((args.output / "archive").glob("previous-*/optimize.csv"))) == 1
    count = len(calls)
    assert (await run_optimizer(args))["status"] == "selected"
    assert len(calls) == count


def evaluated(scenario, combination, *, gate_quality):
    return {
        "id": scenario.id,
        "schema_valid": True,
        "gc_applicable": True,
        "final_claims": 1,
        "quality": gate_quality,
        "kp": gate_quality,
        "gc": gate_quality,
        "st": gate_quality,
        "cost_usd": 0,
        "judge_cost_usd": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "attempts": [],
        "projected_attempts": [],
        "projected_runtime_cost_usd": str(
            Decimal("0.01")
            * (1 + sum(getattr(combination, stage) == "reference" for stage in STAGES))
        ),
        "recall_at_context_limit": 0.80,
        "verifier_counts": {"tp": 1, "fp": 0, "fn": 0},
        "gap_verdicts": {"q1": "insufficient_evidence"},
    }


@pytest.mark.asyncio
async def test_search_retains_reference_and_selects_one_corrected_finalist(tmp_path):
    async def run(combination, scenario):
        quality = 0.94 if "reference" in vars(combination).values() else 0.73
        return evaluated(scenario, combination, gate_quality=quality)

    async def budget():
        return LedgerStatus(Decimal("5"), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    trials = []
    result = await search(
        [case()],
        REFERENCE,
        CANDIDATES,
        run,
        budget,
        trials.append,
        case_cap=Decimal("0.10"),
        min_quality=0.80,
    )
    assert [trial.phase for trial in trials] == [
        "reference",
        "sweep",
        "sweep",
        "sweep",
        "combined",
        "backtrack",
    ]
    assert all(trial.proxy_passed for trial in trials[1:4])
    assert result is trials[-1]
    assert result.combination == Combination("cheap", "cheap", "reference")
    selection = tmp_path / "selected.yaml"
    publish_selection(selection, result)
    assert yaml.safe_load(selection.read_text(encoding="utf-8")) == {
        "stages": {"analyzer": "cheap", "planner": "cheap", "verifier": "reference"}
    }


@pytest.mark.asyncio
async def test_resumed_budget_rejects_reference_before_any_call_and_preserves_selection(tmp_path):
    async def budget():
        return LedgerStatus(Decimal("1"), Decimal("0.81"), Decimal(0), Decimal(0), 0, 0)

    async def run(*_):
        pytest.fail("Reference and finalist cannot both fit")

    trials = []
    result = await search(
        [case()],
        REFERENCE,
        CANDIDATES,
        run,
        budget,
        trials.append,
        case_cap=Decimal("0.10"),
        min_quality=0.80,
    )
    assert result is None
    assert [trial.status for trial in trials] == ["insufficient_budget"]
    selection = tmp_path / "selected.yaml"
    selection.write_text("prior selection", encoding="utf-8")
    publish_selection(selection, result)
    assert selection.read_text(encoding="utf-8") == "prior selection"


@pytest.mark.asyncio
async def test_failed_correction_cannot_trigger_another_backtrack():
    async def run(combination, scenario):
        expensive = sum(getattr(combination, stage) == "reference" for stage in STAGES)
        return evaluated(scenario, combination, gate_quality=0.92 if expensive >= 2 else 0.79)

    async def budget():
        return LedgerStatus(Decimal("5"), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    trials = []
    selected = await search(
        [case()],
        REFERENCE,
        CANDIDATES,
        run,
        budget,
        trials.append,
        case_cap=Decimal("0.10"),
        min_quality=0.80,
    )
    assert selected is trials[0]
    assert [trial.phase for trial in trials].count("backtrack") == 1
    assert not trials[-1].report["passed"]


@pytest.mark.asyncio
async def test_failed_candidate_is_recorded_and_the_cheapest_passing_candidate_wins():
    async def budget():
        return LedgerStatus(Decimal("5"), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    async def run(combination, scenario):
        if combination.analyzer == "missing":
            raise GatewayError("missing_model")
        row = evaluated(scenario, combination, gate_quality=0.91)
        row["projected_runtime_cost_usd"] = {
            "reference": "0.09",
            "medium": "0.07",
            "lowest": "0.03",
        }[combination.analyzer]
        return row

    trials = []
    selected = await search(
        [case()],
        REFERENCE,
        {
            "analyzer": ("reference", "medium", "missing", "lowest"),
            "planner": ("reference",),
            "verifier": ("reference",),
        },
        run,
        budget,
        trials.append,
        case_cap=Decimal("0.10"),
        min_quality=0.80,
    )
    failure = next(trial for trial in trials if trial.combination.analyzer == "missing")
    assert (failure.status, failure.error) == ("case_failures", "missing_model")
    assert selected.phase == "combined"
    assert selected.combination.analyzer == "lowest"


@pytest.mark.asyncio
async def test_single_model_uses_reference_without_reserving_a_second_finalist(tmp_path):
    config_path = tmp_path / "search.yaml"
    registry_path = tmp_path / "models.yaml"
    pipeline_path = tmp_path / "pipeline.yaml"
    config_path.write_text("max_case_cost_usd: 0.10\n", encoding="utf-8")
    models = yaml.safe_load(Path("config/models-mock.yaml").read_text(encoding="utf-8"))
    models["models"] = [{**models["models"][0], "id": "one-configured-model"}]
    registry_path.write_text(yaml.safe_dump(models), encoding="utf-8")
    pipeline_path.write_text(
        yaml.safe_dump(
            {
                "stages": dict.fromkeys(
                    (*STAGES, "judge"), {"model": "one-configured-model", "max_output_tokens": 250}
                )
            }
        ),
        encoding="utf-8",
    )
    config = load_search_config(config_path, registry_path, pipeline_path)

    async def budget():
        return LedgerStatus(Decimal("0.10"), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    async def run(combination, scenario):
        return evaluated(scenario, combination, gate_quality=0.88)

    trials = []
    selected = await search(
        [case()],
        config.reference(),
        config.candidates,
        run,
        budget,
        trials.append,
        case_cap=config.max_case_cost_usd,
        min_quality=0.80,
    )
    assert [trial.phase for trial in trials] == ["reference"]
    assert selected is trials[0]


@pytest.mark.asyncio
async def test_interrupted_trial_is_recorded():
    async def budget():
        return LedgerStatus(Decimal("5"), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    async def run(*_):
        raise asyncio.CancelledError

    trials = []
    with pytest.raises(asyncio.CancelledError):
        await search(
            [case()],
            REFERENCE,
            CANDIDATES,
            run,
            budget,
            trials.append,
            case_cap=Decimal("0.10"),
            min_quality=0.80,
        )
    assert [trial.status for trial in trials] == ["interrupted"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["quality", "hallucination", "schema"])
async def test_no_selection_when_full_evaluation_fails_any_gate(failure, tmp_path):
    async def budget():
        return LedgerStatus(Decimal("5"), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    async def run(combination, scenario):
        row = evaluated(scenario, combination, gate_quality=0.79 if failure == "quality" else 0.93)
        if failure == "hallucination":
            row.update(final_claims=10, final_unsupported=1)
        if failure == "schema":
            row["schema_valid"] = False
        return row

    trials = []
    result = await search(
        [case()],
        REFERENCE,
        {stage: ("reference",) for stage in STAGES},
        run,
        budget,
        trials.append,
        case_cap=Decimal("0.10"),
        min_quality=0.80,
    )
    assert result is None
    assert not trials[0].report["passed"]
    selection = tmp_path / "selected.yaml"
    publish_selection(selection, trials[0], mode="deterministic_mock")
    assert not selection.exists()


@pytest.mark.asyncio
async def test_serving_consumes_published_selection_through_configured_adapter(tmp_path):
    from planner.analyzer import analyze_scenario

    registry_path = tmp_path / "models.yaml"
    models = yaml.safe_load(Path("config/models-mock.yaml").read_text(encoding="utf-8"))
    models["models"][1].update(id="custom-id", model="custom-anthropic", api="anthropic")
    registry_path.write_text(yaml.safe_dump(models), encoding="utf-8")
    selection = tmp_path / "selected.yaml"
    trial = Trial(
        "combined",
        Combination("custom-id", "mock-reference", "mock-reference"),
        [],
        {"passed": True},
        "completed",
    )
    publish_selection(selection, trial, mode="deterministic_mock")
    settings = Settings(model_registry_path=registry_path, model_selected_path=selection)
    qdrant = AsyncQdrantClient(":memory:")
    runtime = build_mock_runtime(
        settings, qdrant, InMemoryBudgetStore(Decimal(5)), InMemoryRateLimiter()
    )
    assert runtime.gateway.pipeline.stages.judge.model == "mock-independent-judge"
    context = RequestContext(RequestBudget(Decimal(1)))
    try:
        async with runtime.gateway:
            analysis = await analyze_scenario(
                "A hypothetical local test",
                runtime.gateway,
                context,
                deadline=monotonic() + 10,
            )
    finally:
        await qdrant.close()
    assert analysis.elements
    assert context.attempts[0].model_id == "custom-id"
    assert context.attempts[0].actual_provider_model == "custom-anthropic"


def test_verifier_proxy_preserves_undefined_f1_and_penalizes_missing_gaps():
    baseline = [{"id": "S01", "gap_verdicts": {"q1": "unsettled"}}]
    assert proxy("verifier", [{"id": "S01"}], baseline) == (None, 0.0)
    candidate = {
        **baseline[0],
        "verifier_counts": {"tp": 1, "fp": 1, "fn": 1},
    }
    assert proxy("verifier", [candidate], baseline) == (0.5, 1.0)


@pytest.mark.asyncio
async def test_stage_cache_keeps_projected_usage_and_excludes_failed_executions():
    class Reply(BaseModel):
        value: str

    config = load_search_config(
        Path("config/optimizer-mock.yaml"),
        Path("config/models-mock.yaml"),
        Path("config/pipeline-mock.yaml"),
    )
    assert config.reference().analyzer == "mock-reference"
    dispatched = []

    def respond(request):
        dispatched.append(request)
        return httpx.Response(
            200,
            json={
                "model": "mock-reference",
                "choices": [
                    {
                        "message": {"content": '```json\n{"value":"valid"}\n```'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 30, "completion_tokens": 20},
            },
        )

    usd = Decimal(1)
    budgets = InMemoryBudgetStore(usd)
    async with ExperimentGateway(
        resolve_mock_registry(config.models),
        budgets,
        InMemoryRateLimiter(),
        pipeline=config.pipeline,
        transport=httpx.MockTransport(respond),
        index_fingerprint="test-index",
        as_of="2026-12-09",
    ) as gateway:
        rows = []
        for success in (False, True, True):
            gateway.begin_case()
            context = RequestContext(RequestBudget(usd))
            request = gateway.request_for(
                "analyzer",
                (Message(role="user", content="A test prompt"),),
                context,
                deadline=monotonic() + 5,
            )
            assert (await gateway.generate_json(request, Reply)).value == "valid"
            row = {"attempts": [usage.model_dump(mode="json") for usage in context.attempts]}
            if not success:
                row["error"] = "schema_validation"
            gateway.finish_case(row)
            rows.append(row)

    assert len(dispatched) == 2
    assert rows[2]["attempts"] == []
    assert rows[2]["cache_hits"] == 1
    assert Decimal(rows[2]["projected_runtime_cost_usd"]) == Decimal("0.000050")
    assert (await budgets.snapshot()).confirmed == Decimal("0.000100")
