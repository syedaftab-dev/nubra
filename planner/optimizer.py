"""Budget-capped optimizer-lite over the frozen optimization split."""

import asyncio
import csv
import json
from argparse import Namespace
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from re import fullmatch
from statistics import mean
from tempfile import NamedTemporaryFile
from typing import Literal, Self, TypeVar

import httpx
import yaml
from pydantic import BaseModel, Field, PositiveInt, model_validator
from redis.exceptions import RedisError

from planner.amendments import AmendmentResolver
from planner.config import ModelRegistry, RegistryModel, Settings, load_model_registry
from planner.documents import InputError
from planner.embeddings import LocalEmbeddings
from planner.evaluation import (
    AnswerItem,
    Judgment,
    Scenario,
    aggregate,
    evaluate_case,
    load_cases,
    mock_evaluation_completion,
)
from planner.gateway import ModelGateway
from planner.gateway.accounting import MICRO_USD, reserve_cost
from planner.gateway.contracts import AttemptUsage, GatewayError, LLMRequest, LLMResponse
from planner.gateway.redis_budget import LedgerStatus, RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.gateway.routing import PipelineConfig, SelectedConfig, load_pipeline
from planner.gateway.service import DEFAULT_CONTEXT, validate_json
from planner.infrastructure import create_qdrant_client, create_redis_client
from planner.knowledge import KNOWLEDGE_COLLECTION, fingerprint, published_manifest
from planner.mock_models import mock_wire
from planner.retrieval import Retriever
from planner.runtime import (
    PlanRuntime,
    approved_live_registry,
    require_judge_permission,
    resolve_mock_registry,
)
from planner.verification import VerificationBatch
from planner.workflow import WorkflowState, compile_workflow

Stage = Literal["analyzer", "planner", "verifier"]
STAGES: tuple[Stage, ...] = ("analyzer", "planner", "verifier")
T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class Combination:
    analyzer: str
    planner: str
    verifier: str


class SearchConfig(RegistryModel):
    models: ModelRegistry
    candidates: dict[Stage, tuple[str, ...]]
    pipeline: PipelineConfig
    max_case_cost_usd: Decimal = Field(gt=0, decimal_places=6, allow_inf_nan=False)
    cases_per_category: PositiveInt = 1
    reference_strategy: Literal["highest_price", "configured"] = "highest_price"

    @model_validator(mode="after")
    def validate_candidates(self) -> Self:
        if set(self.candidates) != set(STAGES):
            raise ValueError("All three stage candidate lists are required")
        judge = self.pipeline.stages.judge.model
        models = {model.id: model for model in self.models.models}
        for stage, ids in self.candidates.items():
            if not ids or len(ids) != len(set(ids)):
                raise ValueError("Candidate lists must be nonempty and unique")
            if any(model not in models or not models[model].enabled for model in ids) or (
                self.reference_strategy == "configured"
                and self.pipeline.route(stage).model not in ids
            ):
                raise ValueError("The configured reference must be in the stage candidate list")
        if judge not in models or any(
            self.pipeline.route(stage).skip for stage in (*STAGES, "judge")
        ):
            raise ValueError("Optimization requires active stages, a fixed judge and no fallback")
        return self

    def reference(
        self, unavailable: dict[tuple[Stage | Literal["judge"], str], str] | None = None
    ) -> Combination:
        if self.reference_strategy == "configured":
            routes = self.pipeline.stages
            assert routes.analyzer.model and routes.planner.model and routes.verifier.model
            return Combination(routes.analyzer.model, routes.planner.model, routes.verifier.model)
        rates = {
            model.id: model.price_per_million_tokens.input + model.price_per_million_tokens.output
            for model in self.models.models
        }
        analyzer, planner, verifier = (
            max(
                self.candidates[stage],
                key=lambda model: ((stage, model) not in (unavailable or {}), rates[model]),
            )
            for stage in STAGES
        )
        return Combination(analyzer, planner, verifier)


def load_search_config(config_path: Path, registry_path: Path, pipeline_path: Path) -> SearchConfig:
    options = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    registry = load_model_registry(registry_path)
    models = {model.id: model for model in registry.models if model.enabled}
    judge = PipelineConfig.model_validate(
        yaml.safe_load(pipeline_path.read_text(encoding="utf-8"))
    ).stages.judge.model
    if judge not in models:
        raise InputError("Set pipeline.yaml stages.judge.model to an enabled registry model ID.")
    pipeline = load_pipeline(pipeline_path, registry)
    candidates = options.get("candidates", dict.fromkeys(STAGES, tuple(models)))
    if "max_case_cost_usd" not in options:
        # A controlled retrieval case can verify twice and repair once. Each non-repair
        # call can get one transient retry and one JSON correction.
        call_bounds = {"analyzer": 3, "planner": 4, "verifier": 6, "judge": 3}
        case_cost = Decimal(0)
        for stage, calls in call_bounds.items():
            route = pipeline.route(stage)
            ids = candidates.get(stage, ()) if stage != "judge" else (judge,)
            bounds = []
            for model_id in ids:
                model = models.get(model_id)
                if model is None:
                    raise InputError("Optimizer candidates must name enabled registry model IDs.")
                total = min(
                    model.context_window or DEFAULT_CONTEXT,
                    model.limits.tokens_per_minute,
                )
                output = min(route.max_output_tokens, model.output_limit or route.max_output_tokens)
                if output >= total:
                    continue  # Admission cannot dispatch this stage with this model.
                price = model.price_per_million_tokens
                bounds.append(
                    max(
                        reserve_cost(price, total - output, output),
                        reserve_cost(price, total - 1, 1),
                    )
                )
            case_cost += calls * max(bounds, default=Decimal(0))
        options["max_case_cost_usd"] = max(MICRO_USD, case_cost)
    return SearchConfig.model_validate(
        {**options, "models": registry, "pipeline": pipeline, "candidates": candidates}
    )


@dataclass(frozen=True)
class CachedCall:
    response: LLMResponse
    attempts: tuple[AttemptUsage, ...]


class ExperimentGateway(ModelGateway):
    """Reuse validated outputs locally within one optimization process."""

    def __init__(self, *args, index_fingerprint: str, as_of: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.cache_version = (1, index_fingerprint, as_of)
        self.cache: dict[str, CachedCall] = {}
        self.begin_case()

    def begin_case(self) -> None:
        self.pending: dict[str, CachedCall] = {}
        self.hits: list[AttemptUsage] = []
        self.hit_count = 0
        self.verification: VerificationBatch | None = None

    async def generate_json_with_response(
        self,
        request: LLMRequest,
        schema: type[T],
        *,
        optimization: bool = False,
        fallback: tuple[str, ...] | None = None,
    ) -> tuple[T, LLMResponse]:
        model = self.registry.models.get(request.model_id)
        if model is None:
            raise GatewayError("missing_model")
        key = fingerprint(
            [
                self.cache_version,
                request.stage,
                model.config.model_dump(mode="json"),
                request.max_output_tokens,
                request.temperature,
                [message.model_dump(mode="json") for message in request.messages],
                schema.model_json_schema(),
            ]
        )
        if cached := self.cache.get(key):
            self._remaining(request.deadline)
            result = validate_json(cached.response.text, schema)
            response = cached.response
            self.hits.extend(cached.attempts)
            self.hit_count += 1
        else:
            before = len(request.context.attempts)
            result, response = await super().generate_json_with_response(
                request, schema, optimization=True, fallback=()
            )
            self.pending[key] = CachedCall(response, request.context.attempts[before:])
        if isinstance(result, VerificationBatch) and self.verification is None:
            self.verification = result
        return result, response

    def finish_case(self, row: dict) -> None:
        if "error" not in row:
            self.cache.update(self.pending)
        projected = [*row["attempts"], *(hit.model_dump(mode="json") for hit in self.hits)]
        row["projected_attempts"] = projected
        row["cache_hits"] = self.hit_count
        row["cached_runtime_provider_latency_ms"] = sum(
            hit.latency_ms for hit in self.hits if hit.stage != "judge"
        )
        row["projected_runtime_cost_usd"] = str(
            sum(
                (
                    Decimal(attempt["confirmed_cost"]) + Decimal(attempt["uncertain_cost"])
                    for attempt in projected
                    if attempt["stage"] != "judge"
                ),
                Decimal(0),
            )
        )


def observe_case(
    case: Scenario,
    batch: VerificationBatch | None,
    state: WorkflowState,
    judgment: Judgment,
    raw: list[AnswerItem],
) -> dict:
    anchors = {(chunk.document_id, chunk.page) for chunk in state["pipeline"].evidence.chunks}
    expected = {anchor for point in case.key_points for anchor in point.acceptable_citations}
    predicted = {}
    gaps = {}
    if batch is not None:
        for verdict in batch.claims:
            item_id = verdict.id.split(":", 1)[0]
            predicted[item_id] = predicted.get(item_id, True) and verdict.verdict == "supported"
        gaps = {gap.id: gap.verdict for gap in batch.gaps}
    labels = {
        f"{prefix}{item.id.rsplit(':', 1)[1]}": item.valid
        and judgment.claims[item.id] == "supported"
        for item in raw
        if (prefix := {"plan": "p", "not_allowed": "n"}.get(item.kind))
    }
    return {
        "recall_at_context_limit": len(anchors & expected) / len(expected) if expected else None,
        "verifier_counts": {
            "tp": sum(label and predicted.get(key, False) for key, label in labels.items()),
            "fp": sum(not label and predicted.get(key, False) for key, label in labels.items()),
            "fn": sum(label and not predicted.get(key, False) for key, label in labels.items()),
        },
        "gap_verdicts": gaps,
    }


def proxy(stage: Stage, rows: list[dict], baseline: list[dict]) -> tuple[float | None, ...]:
    if stage == "analyzer":
        recalls = [
            row["recall_at_context_limit"]
            for row in rows
            if row.get("recall_at_context_limit") is not None
        ]
        return (mean(recalls) if recalls else None,)
    if stage == "planner":
        return (mean(row.get("quality", 0) for row in rows),)
    counts: Counter[str] = Counter()
    pairs = []
    control = {row["id"]: row.get("gap_verdicts", {}) for row in baseline}
    for row in rows:
        counts.update(row.get("verifier_counts", {}))
        gaps = row.get("gap_verdicts", {})
        prior = control[row["id"]]
        pairs.extend(gaps.get(key) == prior.get(key) for key in gaps.keys() | prior.keys())
    denominator = 2 * counts["tp"] + counts["fp"] + counts["fn"]
    return (
        2 * counts["tp"] / denominator if denominator else None,
        mean(pairs) if pairs else None,
    )


@dataclass
class Trial:
    phase: str
    combination: Combination
    rows: list[dict]
    report: dict
    status: str
    stage: Stage | None = None
    metrics: tuple[float | None, ...] = ()
    proxy_passed: bool | None = None
    error: str | None = None

    @property
    def cost(self) -> Decimal:
        return sum((Decimal(row["projected_runtime_cost_usd"]) for row in self.rows), Decimal(0))


RunCase = Callable[[Combination, Scenario], Awaitable[dict]]
TrialKey = tuple[str, str | None, Combination]


@dataclass(frozen=True)
class SearchPlan:
    cases_per_category: int
    additional_finalists: int
    reservation: Decimal
    message: str


def plan_search(
    cases: list[Scenario],
    case_cap: Decimal,
    budget: Decimal,
    cases_per_category: int,
    sweep_count: int,
) -> SearchPlan:
    full = len(cases) * case_cap
    if budget < full:
        raise InputError(
            f"Optimizer minimum reservation is ${full:.2f} for {len(cases)} cases; "
            f"available budget is ${budget:.2f}. Increase --budget-usd or lower "
            "max_case_cost_usd in the optimizer config using your registry prices."
        )
    counts = Counter(case.category for case in cases)
    screening_limit = min(cases_per_category, max(counts.values()))
    if sweep_count:
        for finalists in (2, 1):
            for per_category in range(screening_limit, 0, -1):
                screen = sum(min(n, per_category) for n in counts.values())
                required = full * (1 + finalists) + screen * sweep_count * case_cap
                if required <= budget:
                    return SearchPlan(
                        per_category,
                        finalists,
                        required,
                        f"Reserve ${required:.2f} of ${budget:.2f}; screen up to "
                        f"{per_category} per category with {finalists} additional finalists.",
                    )
    message = (
        "Budget permits a complete reference only after reducing screening and finalists."
        if sweep_count
        else "All stages use a single candidate; evaluate the complete reference."
    )
    return SearchPlan(0, 0, full, message)


def prepare_reports(directory: Path, identity: dict) -> bool:
    run_file = directory / "optimizer_run.json"
    if run_file.exists():
        try:
            if json.loads(run_file.read_text(encoding="utf-8")) == identity:
                return True
        except (ValueError, UnicodeError):
            pass
    names = ("optimize.csv", "per_trial_cases.jsonl", "before_after.json", "optimizer_run.json")
    existing = [directory / name for name in names if (directory / name).exists()]
    if existing:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        archive = directory / "archive" / f"previous-{stamp}"
        archive.mkdir(parents=True, exist_ok=False)
        for path in existing:
            path.rename(archive / path.name)
    atomic_text(run_file, json.dumps(identity, indent=2) + "\n")
    return False


async def search(
    cases: list[Scenario],
    reference: Combination,
    candidates: dict[Stage, tuple[str, ...]],
    run_case: RunCase,
    budget_status: Callable[[], Awaitable[LedgerStatus]],
    record: Callable[[Trial], None],
    *,
    case_cap: Decimal,
    min_quality: float,
    cases_per_category: int = 1,
    additional_finalists: int = 2,
    prior_cases: dict[TrialKey, dict[str, dict]] | None = None,
) -> Trial | None:
    finalist_cap = len(cases) * case_cap
    counts: Counter[str] = Counter()
    subset = []
    for case in sorted(cases, key=lambda case: case.id):
        if counts[case.category] < cases_per_category:
            subset.append(case)
            counts[case.category] += 1
    subset_ids = {case.id for case in subset}

    async def evaluate(
        phase: str,
        combination: Combination,
        selected: list[Scenario],
        *,
        reserve: Decimal = Decimal(0),
        stage: Stage | None = None,
        control: list[dict] | None = None,
    ) -> Trial:
        trial = Trial(phase, combination, [], {}, "insufficient_budget", stage)
        saved = (prior_cases or {}).get((phase, stage, combination), {})
        pending = sum(case.id not in saved for case in selected)
        for case in selected:
            if case.id in saved:
                trial.rows.append(saved[case.id])
                continue
            try:
                if (await budget_status()).remaining < reserve + pending * case_cap:
                    break
                row = await run_case(combination, case)
            except asyncio.CancelledError:
                trial.status = "interrupted"
                trial.error = "interrupted"
                record(trial)
                raise
            except (GatewayError, RedisError, TimeoutError) as exc:
                trial.error = exc.code if isinstance(exc, GatewayError) else type(exc).__name__
                trial.status = (
                    "accounting_unavailable"
                    if isinstance(exc, RedisError) or trial.error == "accounting_unavailable"
                    else "case_failures"
                )
                break
            trial.rows.append(row)
            pending -= 1
            if row.get("error") == "accounting_unavailable":
                trial.status = "accounting_unavailable"
                break
        else:
            projected_rows = [{**row, "attempts": row["projected_attempts"]} for row in trial.rows]
            trial.report = aggregate(projected_rows)
            trial.report["gates"]["quality"] = trial.report["quality"] >= min_quality
            trial.report["passed"] = all(trial.report["gates"].values())
            trial.status = "completed" if not trial.report["failed_scenarios"] else "case_failures"
            if stage is not None and control is not None:
                trial.metrics = proxy(stage, trial.rows, control)
                floors = proxy(stage, control, control)
                trial.proxy_passed = (
                    trial.status == "completed"
                    and trial.report["gates"]["deterministic_citations"]
                    and all(
                        value is not None and floor is not None and value >= floor
                        for value, floor in zip(trial.metrics, floors, strict=True)
                    )
                )
        record(trial)
        return trial

    has_changes = additional_finalists > 0 and any(
        set(candidates[stage]) - {getattr(reference, stage)} for stage in STAGES
    )
    baseline = await evaluate(
        "reference", reference, cases, reserve=finalist_cap if has_changes else Decimal(0)
    )
    if baseline.status != "completed":
        return None
    if not has_changes:
        return baseline if baseline.report.get("passed") else None
    control = [row for row in baseline.rows if row["id"] in subset_ids]
    substitutions: dict[Stage, str] = {}
    for stage in STAGES:
        accepted = []
        cost_floor = sum(Decimal(row["projected_runtime_cost_usd"]) for row in control)
        for model in candidates[stage]:
            if model == getattr(reference, stage):
                continue
            trial = await evaluate(
                "sweep",
                replace(reference, **{stage: model}),
                subset,
                reserve=finalist_cap,
                stage=stage,
                control=control,
            )
            if trial.status == "accounting_unavailable":
                return None
            if trial.proxy_passed and trial.cost < cost_floor:
                accepted.append((trial.cost, model))
        if accepted:
            substitutions[stage] = min(accepted, key=lambda item: item[0])[1]

    finalists = [baseline]
    if substitutions:
        combined = await evaluate("combined", replace(reference, **substitutions), cases)
        finalists.append(combined)
        if combined.status == "accounting_unavailable":
            return None
        if (
            additional_finalists > 1
            and combined.status in {"completed", "case_failures"}
            and not combined.report.get("passed")
        ):
            # Revert the verifier first, then the analyzer, to restore the reference
            # safety checks before retaining any remaining savings.
            reverted = next(
                stage for stage in ("verifier", "analyzer", "planner") if stage in substitutions
            )
            corrected = replace(combined.combination, **{reverted: getattr(reference, reverted)})
            if corrected != reference:
                backtrack = await evaluate("backtrack", corrected, cases)
                if backtrack.status == "accounting_unavailable":
                    return None
                finalists.append(backtrack)
    return min(
        (trial for trial in finalists if trial.report.get("passed")),
        key=lambda trial: trial.cost,
        default=None,
    )


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(content)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def publish_selection(
    path: Path, selected: Trial | None, *, mode: Literal["deterministic_mock"] | None = None
) -> None:
    if selected is not None and selected.report.get("passed"):
        document = SelectedConfig.model_validate(
            {"stages": asdict(selected.combination), "mode": mode}
        )
        atomic_text(path, yaml.safe_dump(document.model_dump(exclude_none=True)))


async def run_optimizer(args: Namespace) -> dict:
    if not args.budget_usd.is_finite() or args.budget_usd <= 0 or not 0.8 <= args.min_quality <= 1:
        raise ValueError("Use a positive search budget and a quality gate from 0.80 to 1.00")
    if not fullmatch(r"[A-Za-z0-9_-]{1,70}", args.run_id):
        raise ValueError("Use an alphanumeric run ID with optional underscores or hyphens")
    cases = load_cases(args.eval)
    defaults = Settings.from_env()
    registry_path = args.registry or defaults.model_registry_path
    pipeline_path = args.pipeline or defaults.model_pipeline_path
    selected_path = args.selected or defaults.model_selected_path
    config = load_search_config(args.config, registry_path, pipeline_path)
    settings = defaults.model_copy(
        update={
            "as_of_date": cases[0].as_of_date,
            "max_cost_per_request_usd": config.max_case_cost_usd,
        }
    )
    registry = (
        resolve_mock_registry(config.models)
        if args.mock
        else approved_live_registry(settings, config.models)
    )
    if not args.mock:
        if config.pipeline.stages.judge.model not in registry.models:
            raise InputError("Set the credential for pipeline.yaml stages.judge.model in .env.")
        require_judge_permission(settings, registry, config.pipeline)
    quota = {}
    unavailable = {}
    for stage in (*STAGES, "judge"):
        route = config.pipeline.route(stage)
        for model_id in config.candidates[stage] if stage != "judge" else (route.model,):
            model = registry.models.get(model_id)
            if model is None:
                unavailable[(stage, model_id)] = "missing_model"
                continue
            cap = min(route.max_output_tokens, model.config.output_limit or route.max_output_tokens)
            limits = model.limits
            if limits.tokens_per_minute is not None and (
                cap + model.config.token_estimation.overhead_tokens > limits.tokens_per_minute
            ):
                unavailable[(stage, model_id)] = "rate_limited"
            quota[model_id] = limits.model_dump(mode="json")
    reference = config.reference(unavailable)

    metadata = {
        "mode": "deterministic_mock" if args.mock else "real",
        "run_id": args.run_id,
        "fallback_disabled": True,
        "minimum_quality": args.min_quality,
        "case_cap_usd": str(config.max_case_cost_usd),
        "reference_strategy": config.reference_strategy,
        "finalist_reserve_usd": str(len(cases) * config.max_case_cost_usd),
        "configured_limits": quota,
        "verifier_proxy": "Claim F1 against the fixed judge and gap agreement with the reference",
        "analyzer_proxy": "Acceptable page-anchor recall at the pipeline context limit",
        "latency_basis": "Observed answer latency with the search cache enabled",
    }
    async with AsyncExitStack() as stack:
        redis = create_redis_client(settings)
        stack.push_async_callback(redis.aclose)
        qdrant = create_qdrant_client(settings)
        stack.push_async_callback(qdrant.close)
        manifest = await published_manifest(qdrant, KNOWLEDGE_COLLECTION)
        if manifest is None:
            raise ValueError("The published knowledge index is unavailable")
        identity = {
            "version": 2,
            "run_id": args.run_id,
            "mode": metadata["mode"],
            "budget_usd": str(args.budget_usd),
            "config_fingerprint": fingerprint(config.model_dump(mode="json")),
            "case_fingerprint": fingerprint([case.model_dump(mode="json") for case in cases]),
            "index_fingerprint": manifest.fingerprint,
            "minimum_quality": args.min_quality,
        }
        namespace = f"optimizer:{fingerprint(identity)}"
        metadata["budget_namespace"] = namespace
        lock = redis.lock(
            f"nubra:optimizer:reports:{fingerprint(str(args.output.resolve()))}",
            timeout=600,
            blocking=False,
        )
        await stack.enter_async_context(lock)
        budgets = RedisBudgetStore(redis, args.budget_usd, namespace=namespace)
        start = await budgets.status()
        sweep_count = sum(
            model_id != getattr(reference, stage)
            for stage in STAGES
            for model_id in config.candidates[stage]
        )
        search_plan = plan_search(
            cases, config.max_case_cost_usd, args.budget_usd, config.cases_per_category, sweep_count
        )
        resumed = prepare_reports(args.output, identity)
        if not resumed:
            search_plan = plan_search(
                cases,
                config.max_case_cost_usd,
                start.remaining,
                config.cases_per_category,
                sweep_count,
            )
        metadata["preflight"] = {
            **asdict(search_plan),
            "requested_cases_per_category": config.cases_per_category,
            "requested_additional_finalists": 2 if sweep_count else 0,
        }
        trial_file = args.output / "optimize.csv"
        case_file = args.output / "per_trial_cases.jsonl"
        prior_cases: dict[TrialKey, dict[str, dict]] = {}
        if resumed and case_file.is_file():
            with case_file.open(encoding="utf-8") as stream:
                for line in stream:
                    evidence = json.loads(line)
                    trial, case = evidence["trial"], evidence["case"]
                    if "error" not in case:
                        key = (
                            trial["phase"],
                            trial["stage"],
                            Combination(*(trial[stage] for stage in STAGES)),
                        )
                        prior_cases.setdefault(key, {})[case["id"]] = case
        gateway = await stack.enter_async_context(
            ExperimentGateway(
                registry,
                budgets,
                RedisRateLimiter(redis, namespace=settings.rate_limit_namespace),
                transport=httpx.MockTransport(
                    lambda request: mock_wire(request, mock_evaluation_completion)
                )
                if args.mock
                else None,
                configured_live_models=frozenset() if args.mock else frozenset(registry.models),
                index_fingerprint=manifest.fingerprint,
                as_of=settings.as_of_date.isoformat(),
            )
        )
        retriever = Retriever(
            qdrant, LocalEmbeddings(args.model_cache), collection=manifest.collection
        )
        graph = compile_workflow(settings, gateway, retriever, AmendmentResolver.load())
        runtime = PlanRuntime(graph, gateway, asyncio.Semaphore(1), retriever)
        summaries = []

        async def run_case(combination: Combination, case: Scenario) -> dict:
            await lock.extend(600, replace_ttl=True)
            routes = config.pipeline.model_dump()
            for stage, model_id in {
                **asdict(combination),
                "judge": config.pipeline.stages.judge.model,
            }.items():
                if reason := unavailable.get((stage, model_id)):
                    raise GatewayError(reason)
                routes["stages"][stage].update(model=model_id, fallback=())
            gateway.pipeline = PipelineConfig.model_validate(routes)
            gateway.begin_case()
            row = await evaluate_case(
                runtime,
                settings,
                case,
                observe=lambda state, judgment, raw: observe_case(
                    case, gateway.verification, state, judgment, raw
                ),
            )
            gateway.finish_case(row)
            return row

        def record(trial: Trial) -> None:
            summary = {
                "mode": metadata["mode"],
                "run_id": args.run_id,
                "phase": trial.phase,
                "stage": trial.stage,
                **asdict(trial.combination),
                "status": trial.status,
                "trial_error": trial.error,
                "case_count": len(trial.rows),
                "quality": trial.report.get("quality"),
                "hallucination": trial.report.get("final_hallucination_rate"),
                "proxy": json.dumps(trial.metrics),
                "proxy_passed": trial.proxy_passed,
                "search_cost_usd": str(
                    sum(
                        (
                            Decimal(attempt["confirmed_cost"]) + Decimal(attempt["uncertain_cost"])
                            for row in trial.rows
                            for attempt in row["attempts"]
                        ),
                        Decimal(0),
                    )
                ),
                "projected_runtime_cost_usd": str(trial.cost),
                "cost_per_answer_usd": str(trial.cost / len(trial.rows)) if trial.rows else None,
                "p50_latency_ms": trial.report.get("p50_latency_ms"),
                "p95_latency_ms": trial.report.get("p95_latency_ms"),
                "cache_hits": sum(row["cache_hits"] for row in trial.rows),
                "failures": json.dumps(
                    {row["id"]: row["error"] for row in trial.rows if "error" in row}
                ),
                "passed": trial.report.get("passed", False),
            }
            summaries.append({**summary, "evaluation": trial.report})
            saved = prior_cases.get((trial.phase, trial.stage, trial.combination), {})
            new_rows = [row for row in trial.rows if row["id"] not in saved]
            if saved and not new_rows and trial.status == "completed":
                return
            with trial_file.open("a", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(summary))
                if stream.tell() == 0:
                    writer.writeheader()
                writer.writerow(summary)
            with case_file.open("a", encoding="utf-8") as stream:
                for row in new_rows:
                    stream.write(
                        json.dumps({"trial": summary, "case": row}, allow_nan=False) + "\n"
                    )

        interrupted = False
        try:
            result = await search(
                cases,
                reference,
                config.candidates,
                run_case,
                budgets.status,
                record,
                case_cap=config.max_case_cost_usd,
                min_quality=args.min_quality,
                cases_per_category=search_plan.cases_per_category,
                additional_finalists=search_plan.additional_finalists,
                prior_cases=prior_cases,
            )
        except asyncio.CancelledError:
            result = None
            interrupted = True
        try:
            end = await budgets.status()
        except GatewayError:
            result = None
            end = None
        comparison = None
        if result is not None:
            comparison = next(summary for summary in summaries if summary["phase"] == result.phase)
        else:
            comparison = min(
                (
                    summary
                    for summary in summaries
                    if summary["phase"] in {"combined", "backtrack"}
                    and summary["status"] == "completed"
                ),
                key=lambda summary: (
                    -summary["quality"],
                    Decimal(summary["projected_runtime_cost_usd"]),
                ),
                default=None,
            )
        report = {
            **metadata,
            "index_fingerprint": manifest.fingerprint,
            "status": "interrupted" if interrupted else "selected" if result else "infeasible",
            "selected": asdict(result.combination) if result is not None else None,
            "before": summaries[0] if summaries else None,
            "after": comparison,
            "trials": summaries,
            "notice": (
                "No cases completed. Inspect trial_error and the optimizer preflight reservation."
                if not any(row["case_count"] for row in summaries)
                else None
            ),
            "search_cost_this_execution_usd": None
            if end is None
            else str(end.confirmed + end.uncertain - start.confirmed - start.uncertain),
            "ledger": None if end is None else {**asdict(end), "remaining": end.remaining},
        }
        report = json.loads(json.dumps(report, default=str, allow_nan=False))
        atomic_text(args.output / "before_after.json", json.dumps(report, indent=2) + "\n")
        publish_selection(selected_path, result, mode="deterministic_mock" if args.mock else None)
        return report
