import asyncio
import json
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
from planner.gateway.redis_rate import RedisRateLimiter
from planner.optimizer import (
    STAGES,
    Combination,
    ExperimentGateway,
    OptimizerQuota,
    Trial,
    load_checkpoints,
    load_search_config,
    plan_search,
    prepare_reports,
    proxy,
    publish_selection,
    reference_order,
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


def test_historical_replay_refuses_to_overwrite_a_serving_selection(tmp_path):
    from planner.saved_optimization import run_saved_optimization

    selected = tmp_path / "selected.yaml"
    original = "measured_quality: 0.8012987012987013\n"
    selected.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError, match="Omit --selected"):
        run_saved_optimization(Namespace(selected=selected))
    assert selected.read_text(encoding="utf-8") == original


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


def test_reference_checks_combined_daily_demand_and_tpm_without_provider_names():
    config = load_search_config(
        Path("config/optimizer-mock.yaml"),
        Path("config/models-mock.yaml"),
        Path("config/pipeline-mock.yaml"),
    )
    high, low, judge = config.models.models
    models = config.models.model_copy(
        update={
            "models": [
                high.model_copy(
                    update={
                        "quota_scope": "model",
                        "limits": high.limits.model_copy(update={"requests_per_day": 44}),
                    }
                ),
                low,
                judge,
            ]
        }
    )
    registry = resolve_mock_registry(models)
    references = reference_order(config, registry, {}, 22, {})
    assert sum(model == high.id for model in vars(references[0]).values()) == 2
    assert Combination(*([high.id] * 3)) not in references
    unavailable = {("planner", high.id): "reservation_exceeds_tpm"}
    assert all(
        combination.planner != high.id
        for combination in reference_order(config, registry, unavailable, 22, {})
    )
    high_only = config.model_copy(update={"candidates": dict.fromkeys(STAGES, (high.id,))})
    only = Combination(*([high.id] * 3))
    assert reference_order(high_only, registry, {}, 22, {}) == []
    assert reference_order(high_only, registry, {}, 22, {only: 8}) == [only]
    remaining = {registry.models[high.id].quota_group: 3}
    ready = reference_order(config, registry, {}, 22, {}, daily_remaining=remaining)[0]
    assert high.id not in vars(ready).values()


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
    namespaces = []

    def budget_store(*_, namespace):
        namespaces.append(namespace)
        return SimpleNamespace(status=AsyncMock(return_value=ledger))

    monkeypatch.setattr(
        optimizer,
        "RedisBudgetStore",
        budget_store,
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
    assert Decimal(result["preflight"]["reservation"]) <= Decimal(5)
    assert all(value in model_ids for row in calls for value in vars(row).values())
    assert args.selected.exists() and (args.output / "optimize.csv").exists()
    assert len(list((args.output / "archive").glob("previous-*/optimize.csv"))) == 1
    count = len(calls)
    assert (await run_optimizer(args))["status"] == "selected"
    assert len(calls) == count
    assert len(set(namespaces)) == 1
    assert (
        len(
            {
                entry["case"]["id"]
                for entry in (
                    json.loads(line)
                    for line in (args.output / "per_trial_cases.jsonl")
                    .read_text(encoding="utf-8")
                    .splitlines()
                )
                if entry["trial"]["phase"] == "reference"
            }
        )
        == 22
    )

    monkeypatch.setenv("SPARSE_CONTEXT_CHUNKS", "14")
    assert (await run_optimizer(args))["status"] == "selected"
    assert len(calls) > count and len(set(namespaces)) == 1
    assert len(list((args.output / "archive").glob("previous-*/optimize.csv"))) == 2

    for model in models["models"]:
        model["limits"]["requests_per_day"] = 1
    registry_path.write_text(yaml.safe_dump(models), encoding="utf-8")
    count = len(calls)
    selection_contents = args.selected.read_bytes()
    unavailable = await run_optimizer(args)
    assert unavailable["status"] == "infeasible"
    assert unavailable["before"] is None and unavailable["trials"] == []
    assert "No reference can fit" in unavailable["notice"]
    assert len(calls) == count and args.selected.read_bytes() == selection_contents
    assert len((args.output / "optimize.csv").read_text(encoding="utf-8").splitlines()) == 1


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
async def test_daily_quota_switches_reference_and_only_successful_cases_resume():
    first = case()
    second = first.model_copy(update={"id": "S02"})
    alternate = Combination("cheap", "cheap", "cheap")
    calls = []
    trials = []
    saved = {}

    async def run(combination, scenario):
        calls.append((combination, scenario.id))
        row = evaluated(scenario, combination, gate_quality=0.91)
        if combination == REFERENCE and scenario.id == second.id:
            row.update(error="rate_limited", rate_limit={"hint": "provider_daily_quota"})
        return row

    async def budget():
        return LedgerStatus(Decimal("5"), Decimal("1.10"), Decimal(0), Decimal(0), 0, 0)

    def checkpoint(trial, row):
        if "error" not in row:
            saved.setdefault((trial.phase, trial.stage, trial.combination), {})[row["id"]] = row

    result = await search(
        [first, second],
        REFERENCE,
        CANDIDATES,
        run,
        budget,
        trials.append,
        case_cap=Decimal("0.05"),
        min_quality=0.80,
        additional_finalists=0,
        alternate_references=(alternate,),
        checkpoint=checkpoint,
    )
    assert result.combination == alternate
    assert trials[0].status == "quota_deferred"
    assert trials[0].report == {}
    assert calls == [
        (REFERENCE, first.id),
        (REFERENCE, second.id),
        (alternate, first.id),
        (alternate, second.id),
    ]
    assert set(saved[("reference", None, REFERENCE)]) == {first.id}

    async def after_reset(combination, scenario):
        assert scenario.id == second.id
        return evaluated(scenario, combination, gate_quality=0.91)

    resumed = await search(
        [first, second],
        REFERENCE,
        CANDIDATES,
        after_reset,
        budget,
        trials.append,
        case_cap=Decimal("0.05"),
        min_quality=0.80,
        additional_finalists=0,
        prior_cases=saved,
    )
    assert resumed.status == "completed"
    assert [row["id"] for row in resumed.rows] == [first.id, second.id]


@pytest.mark.asyncio
async def test_nonqualifying_reference_does_not_rule_out_equal_cost_quality_improvement():
    async def run(combination, scenario):
        quality = 0.75 if combination == REFERENCE else 0.85
        row = evaluated(scenario, combination, gate_quality=quality)
        row["projected_runtime_cost_usd"] = "0"
        return row

    async def budget():
        return LedgerStatus(Decimal(5), Decimal(0), Decimal(0), Decimal(0), 0, 0)

    final = await search(
        [case()],
        REFERENCE,
        CANDIDATES,
        run,
        budget,
        lambda _: None,
        case_cap=Decimal("0.05"),
        min_quality=0.80,
    )
    assert final.phase == "combined" and final.report["passed"]


def test_selection_preserves_serving_fallbacks_and_measured_result(tmp_path):
    config = load_search_config(
        Path("config/optimizer-mock.yaml"),
        Path("config/models-mock.yaml"),
        Path("config/pipeline-mock.yaml"),
    )
    path = tmp_path / "selected.yaml"
    current = {
        "quality_bar_met": True,
        "measured_quality": 0.8012987012987013,
        "stages": {"planner": "mock-reference"},
        "fallbacks": {"planner": ["mock-economy", "mock-independent-judge"]},
    }
    original = yaml.safe_dump(current)
    path.write_text(original, encoding="utf-8")
    result = Trial(
        "reference",
        Combination("mock-reference", "mock-economy", "mock-reference"),
        [],
        {"passed": False},
        "quota_deferred",
    )
    publish_selection(path, result, config=config)
    assert path.read_text(encoding="utf-8") == original
    result.status = "completed"
    result.report = {"passed": True, "quality": 0.92}
    publish_selection(path, result, config=config, mode="deterministic_mock")
    assert path.read_text(encoding="utf-8") == original
    publish_selection(path, result, config=config)
    selected = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert selected["fallbacks"]["planner"] == ["mock-independent-judge"]
    assert selected["measured_quality"] == 0.92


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
async def test_validated_stage_cache_survives_restart_and_keeps_projected_usage(tmp_path):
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
    rows = []
    for success in (False, True, True):
        async with ExperimentGateway(
            resolve_mock_registry(config.models),
            budgets,
            InMemoryRateLimiter(),
            pipeline=config.pipeline,
            transport=httpx.MockTransport(respond),
            index_fingerprint="test-index",
            as_of="2026-12-09",
            cache_path=tmp_path / "calls.jsonl",
        ) as gateway:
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

    assert len(dispatched) == 1
    assert rows[2]["attempts"] == []
    assert rows[2]["cache_hits"] == 1
    assert Decimal(rows[2]["projected_runtime_cost_usd"]) == Decimal("0.000050")
    assert (await budgets.snapshot()).confirmed == Decimal("0.000050")
    assert "A test prompt" not in (tmp_path / "calls.jsonl").read_text(encoding="utf-8")


def test_resume_ignores_failed_case_rows_and_truncates_only_a_torn_tail(tmp_path):
    path = tmp_path / "per_trial_cases.jsonl"
    trial = {"phase": "reference", "stage": None, **vars(REFERENCE)}
    partial = {"trial": trial, "case": {"id": "S02", "error": "rate_limited"}}
    completed = {"trial": trial, "case": {"id": "S01", "quality": 0.85}}
    valid = ("\n".join(map(json.dumps, (partial, completed))) + "\n").encode()
    path.write_bytes(valid + b'{"trial":')
    assert load_checkpoints(path) == {("reference", None, REFERENCE): {"S01": completed["case"]}}
    assert path.read_bytes() == valid


@pytest.mark.asyncio
async def test_provider_daily_429_pauses_quota_group_across_gateway_restarts(monkeypatch):
    import planner.optimizer as optimizer

    class Reply(BaseModel):
        value: str

    now = 1_800_000_000
    expiry = {}
    monkeypatch.setattr(optimizer, "time", lambda: now)

    async def store(script, key_count, key, px):
        expiry[key] = max(expiry.get(key, 0), now + px / 1000)
        return int((expiry[key] - now) * 1000)

    async def ttl(key):
        return int((expiry[key] - now) * 1000) if expiry.get(key, 0) > now else -2

    redis = SimpleNamespace(eval=AsyncMock(side_effect=store), pttl=AsyncMock(side_effect=ttl))
    limiter = RedisRateLimiter(redis)
    config = load_search_config(
        Path("config/optimizer-mock.yaml"),
        Path("config/models-mock.yaml"),
        Path("config/pipeline-mock.yaml"),
    )
    original, alternative, judge = config.models.models
    models = config.models.model_copy(
        update={
            "models": [original.model_copy(update={"quota_scope": "model"}), alternative, judge]
        }
    )
    registry = resolve_mock_registry(models)
    calls = []

    def respond(request):
        model = json.loads(request.content)["model"]
        calls.append(model)
        if model == original.id and len(calls) == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "30"},
                json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "daily quota used"}},
            )
        return httpx.Response(
            200,
            json={
                "model": model,
                "choices": [{"message": {"content": '{"value":"valid"}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 20},
            },
        )

    async def call(model, quota):
        async with ExperimentGateway(
            registry,
            InMemoryBudgetStore(Decimal(1)),
            InMemoryRateLimiter(),
            pipeline=config.pipeline,
            transport=httpx.MockTransport(respond),
            index_fingerprint="index",
            as_of="2026-12-09",
            quota=quota,
        ) as gateway:
            request = gateway.request_for(
                "analyzer",
                (Message(role="user", content="Synthetic"),),
                RequestContext(RequestBudget(Decimal(1))),
                deadline=monotonic() + 5,
            ).model_copy(update={"model_id": model})
            return await gateway.generate_json(request, Reply)

    with pytest.raises(GatewayError) as first:
        await call(original.id, OptimizerQuota(redis, limiter))
    assert first.value.provider_hint == "provider_daily_quota"
    with pytest.raises(GatewayError) as paused:
        await call(original.id, OptimizerQuota(redis, limiter))
    assert paused.value.provider_hint == "provider_daily_quota"
    assert redis.eval.await_count == 1 and calls == [original.id]
    assert (await call(alternative.id, OptimizerQuota(redis, limiter))).value == "valid"
    now += 31
    assert (await call(original.id, OptimizerQuota(redis, limiter))).value == "valid"
    assert calls == [original.id, alternative.id, original.id]
