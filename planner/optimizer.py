"""Budget-capped optimizer-lite over the frozen optimization split."""

import asyncio
import csv
import json
import sys
from argparse import Namespace
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from itertools import product
from math import ceil
from pathlib import Path
from re import fullmatch
from statistics import mean
from tempfile import NamedTemporaryFile
from time import time
from typing import Literal, Self, TypeVar

import httpx
import yaml
from pydantic import BaseModel, Field, PositiveInt, model_validator
from redis.asyncio import Redis
from redis.exceptions import LockError, RedisError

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
from planner.gateway.redis_rate import RedisRateLimiter, daily_bounds
from planner.gateway.routing import (
    PipelineConfig,
    RuntimeRegistry,
    SelectedConfig,
    load_pipeline,
    read_selection,
)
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
DAILY_QUOTA_HINTS = {"provider_daily_quota", "requests_per_day"}
DAILY_PAUSE_SCRIPT = """
local current = redis.call('PTTL', KEYS[1])
if current == -1 then return current end
local proposed = tonumber(ARGV[1])
if current >= proposed then return current end
redis.call('SET', KEYS[1], '1', 'PX', proposed)
return proposed
"""
TRIAL_COLUMNS = (
    "mode",
    "run_id",
    "phase",
    "stage",
    *STAGES,
    "status",
    "trial_error",
    "case_count",
    "completed_cases",
    "quality",
    "hallucination",
    "proxy",
    "proxy_passed",
    "search_cost_usd",
    "projected_runtime_cost_usd",
    "cost_per_answer_usd",
    "p50_latency_ms",
    "p95_latency_ms",
    "cache_hits",
    "failures",
    "passed",
)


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


def reference_order(
    config: SearchConfig,
    registry: RuntimeRegistry,
    unavailable: dict[tuple[str, str], str],
    case_count: int,
    saved_counts: dict[Combination, int],
    *,
    daily_remaining: dict[str, int] | None = None,
    deadline_s: float = float("inf"),
) -> list[Combination]:
    """Fit the minimum per-case calls across the shared quota groups."""
    choices = [
        [model for model in config.candidates[stage] if (stage, model) not in unavailable]
        for stage in STAGES
    ]
    judge = config.pipeline.stages.judge.model
    if judge is None or ("judge", judge) in unavailable:
        return []
    preferred = config.reference()

    def capacity(combination: Combination) -> int | None:
        pending = case_count - saved_counts.get(combination, 0)
        calls_per_case: Counter[str] = Counter()
        tokens: Counter[str] = Counter()
        room = 2
        for stage, model_id in {**asdict(combination), "judge": judge}.items():
            model = registry.models[model_id]
            group = model.quota_group
            calls_per_case[group] += 1
            cap = config.pipeline.route(stage).max_output_tokens
            tokens[group] += pending * (
                min(cap, model.config.output_limit or cap)
                + model.config.token_estimation.overhead_tokens
            )
            limits = model.limits
            calls = pending * calls_per_case[group]
            if (
                pending
                and ((calls_per_case[group] - 1) // limits.requests_per_minute) * 60 >= deadline_s
            ):
                return None
            if limits.requests_per_day is not None and calls > limits.requests_per_day:
                return None
            if limits.tokens_per_day is not None and tokens[group] > limits.tokens_per_day:
                return None
            remaining = (daily_remaining or {}).get(group)
            if remaining is not None and remaining < calls:
                room = min(room, 1 if remaining else 0)
        return room

    def rank(entry: tuple[Combination, int]) -> tuple:
        combination, room = entry
        models = [registry.models[getattr(combination, stage)] for stage in STAGES]
        return (
            saved_counts.get(combination, 0) == case_count,
            room,
            config.reference_strategy == "configured" and combination == preferred,
            sum(
                model.config.price_per_million_tokens.input
                + model.config.price_per_million_tokens.output
                for model in models
            ),
            saved_counts.get(combination, 0),
            sum(
                config.pipeline.route(stage).model == getattr(combination, stage)
                for stage in STAGES
            ),
            min(model.limits.requests_per_minute for model in models),
            min(model.limits.tokens_per_minute for model in models),
        )

    combinations = (Combination(*ids) for ids in product(*choices))
    feasible = ((comb, room) for comb in combinations if (room := capacity(comb)) is not None)
    return [comb for comb, _ in sorted(feasible, key=rank, reverse=True)]


class OptimizerQuota:
    """Pause an exhausted provider quota group across optimizer invocations."""

    def __init__(self, redis: Redis, limiter: RedisRateLimiter) -> None:
        self.redis = redis
        self.limiter = limiter
        self.resume_at: dict[str, float] = {}

    def key(self, group: str) -> str:
        return self.limiter.keys(group)[0].removesuffix(":window") + ":optimizer-daily-pause"

    async def refresh(self, groups: set[str]) -> None:
        try:
            async with asyncio.timeout(3):
                for group in groups:
                    ttl = await self.redis.pttl(self.key(group))
                    if ttl == -1:
                        raise GatewayError("accounting_unavailable")
                    if ttl >= 0:
                        self.resume_at[group] = time() + max(ttl, 1) / 1000
        except (RedisError, OSError, TimeoutError) as exc:
            raise GatewayError("accounting_unavailable") from exc

    def blocked(self, group: str) -> bool:
        return self.resume_at.get(group, 0) > time()

    async def defer(self, group: str, zone: str | None, retry_after: float | None) -> None:
        now = time()
        boundary = daily_bounds(zone)[1] / 1_000_000 if zone else 0
        delay = retry_after if retry_after is not None else (0 if zone else 86_400)
        seconds = max(1, boundary - now, delay)
        try:
            async with asyncio.timeout(3):
                ttl = await self.redis.eval(
                    DAILY_PAUSE_SCRIPT, 1, self.key(group), ceil(seconds * 1000)
                )
        except (RedisError, OSError, TimeoutError) as exc:
            raise GatewayError("accounting_unavailable") from exc
        if type(ttl) is not int or ttl <= 0:
            raise GatewayError("accounting_unavailable")
        self.resume_at[group] = time() + ttl / 1000


class CachedCall(RegistryModel):
    response: LLMResponse
    attempts: tuple[AttemptUsage, ...]


class ExperimentGateway(ModelGateway):
    """Reuse validated calls within the same fingerprinted optimization run."""

    def __init__(
        self,
        *args,
        index_fingerprint: str,
        as_of: str,
        quota: OptimizerQuota | None = None,
        cache_path: Path | None = None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.quota = quota
        self.cache_path = cache_path
        self.cache_version = (2, index_fingerprint, as_of)
        self.cache: dict[str, CachedCall] = {}
        if cache_path is not None and cache_path.is_file():
            for row in read_checkpoint_rows(cache_path):
                self.cache[row["key"]] = CachedCall.model_validate(row["call"])
        self.begin_case()

    def begin_case(self) -> None:
        self.hits: list[AttemptUsage] = []
        self.hit_count = 0
        self.verification: VerificationBatch | None = None
        self.rate_failure: dict | None = None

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
                request.response_format,
                request.single_attempt,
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
            try:
                if self.quota and not self.quota.blocked(model.quota_group):
                    await self.quota.refresh({model.quota_group})
                if self.quota and self.quota.blocked(model.quota_group):
                    raise GatewayError(
                        "rate_limited",
                        provider_hint="provider_daily_quota",
                        retry_after=self.quota.resume_at[model.quota_group] - time(),
                    )
                result, response = await super().generate_json_with_response(
                    request, schema, optimization=True, fallback=()
                )
            except GatewayError as error:
                if error.code == "rate_limited":
                    daily = error.provider_hint in DAILY_QUOTA_HINTS
                    if daily and self.quota and not self.quota.blocked(model.quota_group):
                        await self.quota.defer(
                            model.quota_group, model.limits.daily_quota_timezone, error.retry_after
                        )
                    self.rate_failure = {
                        "stage": request.stage,
                        "model": request.model_id,
                        "hint": error.provider_hint,
                        "provider_status": error.provider_status,
                        "provider_error_class": error.provider_error_class,
                        "retry_after_s": error.retry_after,
                        "reset_at_utc": (
                            datetime.fromtimestamp(
                                self.quota.resume_at[model.quota_group], UTC
                            ).isoformat()
                            if daily and self.quota
                            else None
                        ),
                    }
                raise
            entry = CachedCall(
                response=response.model_copy(
                    update={"text": result.model_dump_json(by_alias=True)}
                ),
                attempts=request.context.attempts[before:],
            )
            if self.cache_path is not None:
                append_checkpoint(
                    self.cache_path, {"key": key, "call": entry.model_dump(mode="json")}
                )
            self.cache[key] = entry
        if isinstance(result, VerificationBatch) and self.verification is None:
            self.verification = result
        return result, response

    def finish_case(self, row: dict) -> None:
        if self.rate_failure is not None:
            row["rate_limit"] = self.rate_failure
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
    names = (
        "optimize.csv",
        "per_trial_cases.jsonl",
        "optimizer_calls.jsonl",
        "before_after.json",
        "optimizer_run.json",
    )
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
    alternate_references: tuple[Combination, ...] = (),
    unavailable_reason: Callable[[Combination], str | None] | None = None,
    checkpoint: Callable[[Trial, dict], None] | None = None,
    progress: Callable[[str], None] | None = None,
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
        if progress:
            routes = ", ".join(f"{name}={model}" for name, model in asdict(combination).items())
            progress(f"{phase} trial ({routes}): {len(selected)} cases, {pending} pending")
        for index, case in enumerate(selected, 1):
            if case.id in saved:
                trial.rows.append(saved[case.id])
                if progress:
                    progress(f"{phase} case {index}/{len(selected)} {case.id}: resumed")
                continue
            try:
                if unavailable_reason and (reason := unavailable_reason(combination)):
                    trial.error = reason
                    trial.status = (
                        "quota_deferred" if reason in DAILY_QUOTA_HINTS else "case_failures"
                    )
                    break
                if (await budget_status()).remaining < reserve + pending * case_cap:
                    trial.error = "insufficient_budget"
                    break
                if progress:
                    progress(f"{phase} case {index}/{len(selected)} {case.id}: running")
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
                if isinstance(exc, GatewayError) and exc.provider_hint in DAILY_QUOTA_HINTS:
                    trial.error = exc.provider_hint
                    trial.status = "quota_deferred"
                break
            trial.rows.append(row)
            if checkpoint:
                checkpoint(trial, row)
            pending -= 1
            if row.get("error") == "accounting_unavailable":
                trial.status = "accounting_unavailable"
                break
            if row.get("error") == "rate_limited":
                failure = row.get("rate_limit", {})
                hint = failure.get("hint")
                trial.error = hint if hint in DAILY_QUOTA_HINTS else "rate_limited"
                trial.status = "quota_deferred" if hint in DAILY_QUOTA_HINTS else "case_failures"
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
        if progress:
            progress(
                f"{phase} trial: {trial.status}" + (f" ({trial.error})" if trial.error else "")
            )
        record(trial)
        return trial

    for index, candidate in enumerate((reference, *alternate_references)):
        has_changes = additional_finalists > 0 and any(
            set(candidates[stage]) - {getattr(candidate, stage)} for stage in STAGES
        )
        if index:
            saved = (prior_cases or {}).get(("reference", None, candidate), {})
            pending = sum(case.id not in saved for case in cases)
            if pending and unavailable_reason and unavailable_reason(candidate):
                continue
            if has_changes:
                try:
                    has_changes = (
                        await budget_status()
                    ).remaining >= finalist_cap + pending * case_cap
                except (GatewayError, RedisError, TimeoutError):
                    record(
                        Trial(
                            "reference",
                            candidate,
                            [],
                            {},
                            "accounting_unavailable",
                            error="accounting_unavailable",
                        )
                    )
                    return None
        baseline = await evaluate(
            "reference", candidate, cases, reserve=finalist_cap if has_changes else Decimal(0)
        )
        if baseline.status == "completed":
            reference = candidate
            break
        if baseline.error not in {*DAILY_QUOTA_HINTS, "rate_limited", "insufficient_budget"}:
            return None
    else:
        return None
    if not has_changes:
        return baseline if baseline.report.get("passed") else None
    control = [row for row in baseline.rows if row["id"] in subset_ids]
    control_quality = mean(row["quality"] for row in control)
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
            if trial.proxy_passed:
                quality = trial.report["quality"]
                if baseline.report["passed"] and trial.cost < cost_floor:
                    accepted.append((trial.cost, -quality, model))
                elif not baseline.report["passed"] and quality > control_quality:
                    accepted.append((-quality, trial.cost, model))
        if accepted:
            substitutions[stage] = min(accepted)[2]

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
    path: Path,
    selected: Trial | None,
    *,
    mode: Literal["deterministic_mock"] | None = None,
    config: SearchConfig | None = None,
    min_quality: float = 0.80,
) -> None:
    if selected is None or selected.status != "completed" or not selected.report.get("passed"):
        return
    existing = read_selection(path)
    if mode == "deterministic_mock" and existing is not None and existing.mode is None:
        return
    stages = asdict(selected.combination)
    document = SelectedConfig.model_validate({"stages": stages, "mode": mode})
    if config is not None:
        enabled = {model.id for model in config.models.models if model.enabled}
        fallbacks = {}
        for stage in STAGES:
            previous = (existing.fallbacks or {}).get(stage, ()) if existing else ()
            base = config.pipeline.route(stage).fallback or ()
            fallbacks[stage] = tuple(
                model
                for model in dict.fromkeys((*previous, *base))
                if model in enabled and model != stages[stage]
            )
        document = document.model_copy(
            update={
                "fallbacks": fallbacks,
                "planner_prompt_version": config.pipeline.planner_prompt_version,
                "quality_bar_met": True,
                "measured_quality": selected.report["quality"],
                "quality_bar": min_quality,
                "reason": "Cheapest fully evaluated combination passing all gates in this search",
            }
        )
    atomic_text(path, yaml.safe_dump(document.model_dump(exclude_none=True)))


def checkpoint_fingerprint(settings: Settings) -> str:
    sources = Path(__file__).parent
    files = (
        "evaluation.py",
        "workflow.py",
        "analyzer.py",
        "planning.py",
        "pipeline.py",
        "completion.py",
        "full_context.py",
        "mock_models.py",
        "plan_api.py",
        "verification.py",
        "citations.py",
        "quote_matching.py",
        "amendments.py",
        "retrieval.py",
        "gateway/adapters.py",
        "gateway/contracts.py",
        "gateway/service.py",
    )
    return fingerprint(
        {
            "checkpoint_version": 1,
            "sources": {
                file: sha256((sources / file).read_text(encoding="utf-8").encode()).hexdigest()
                for file in files
            },
            "amendments": sha256(
                Path("config/amendments.yaml").read_text(encoding="utf-8").encode()
            ).hexdigest(),
            "settings": settings.model_dump(
                mode="json",
                include={
                    "planner_mode",
                    "retrieval_profile",
                    "sparse_context_chunks",
                    "sparse_context_tokens",
                    "sparse_total_evidence_tokens",
                    "request_deadline_s",
                    "max_rate_queue_wait_s",
                },
            ),
        }
    )


def read_checkpoint_rows(path: Path) -> Iterator[dict]:
    with path.open("r+b") as stream:
        while line := stream.readline():
            if not line.endswith(b"\n"):
                # A killed process can leave the last append incomplete.
                stream.truncate(stream.tell() - len(line))
                break
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError
            except (UnicodeError, ValueError) as exc:
                raise InputError(
                    "Invalid optimizer checkpoint. Keep it for review and choose a separate "
                    "--output with the same run ID to reevaluate within the existing budget."
                ) from exc
            yield row


def load_checkpoints(path: Path) -> dict[TrialKey, dict[str, dict]]:
    saved: dict[TrialKey, dict[str, dict]] = {}
    for row in read_checkpoint_rows(path):
        trial, case = row["trial"], row["case"]
        if "error" not in case:
            key = trial["phase"], trial["stage"], Combination(*(trial[stage] for stage in STAGES))
            saved.setdefault(key, {})[case["id"]] = case
    return saved


def append_checkpoint(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, allow_nan=False) + "\n")


async def run_optimizer(args: Namespace) -> dict:
    if not args.budget_usd.is_finite() or args.budget_usd <= 0 or not 0.8 <= args.min_quality <= 1:
        raise ValueError("Use a positive search budget and a quality gate from 0.80 to 1.00")
    if not fullmatch(r"[A-Za-z0-9_-]{1,70}", args.run_id):
        raise ValueError("Use an alphanumeric run ID with optional underscores or hyphens")
    try:
        cases = load_cases(args.eval)
    except OSError as error:
        raise InputError("Cannot read the evaluation dataset. Check --eval.") from error
    defaults = Settings.from_env()
    registry_path = args.registry or defaults.model_registry_path
    pipeline_path = args.pipeline or defaults.model_pipeline_path
    selected_path = args.selected or defaults.model_selected_path
    try:
        config = load_search_config(args.config, registry_path, pipeline_path)
    except OSError as error:
        raise InputError(
            "Cannot read optimizer settings, model registry or pipeline YAML."
        ) from error
    except yaml.YAMLError as error:
        raise InputError(
            "Invalid YAML in optimizer settings, model registry or pipeline."
        ) from error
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
    unavailable: dict[tuple[str, str], str] = {}
    for stage in (*STAGES, "judge"):
        route = config.pipeline.route(stage)
        for model_id in config.candidates[stage] if stage != "judge" else (route.model,):
            model = registry.models.get(model_id)
            if model is None:
                unavailable[(stage, model_id)] = "missing_model"
                continue
            cap = min(route.max_output_tokens, model.config.output_limit or route.max_output_tokens)
            limits = model.limits
            minimum = cap + model.config.token_estimation.overhead_tokens
            if minimum > limits.tokens_per_minute:
                unavailable[(stage, model_id)] = "reservation_exceeds_tpm"
            elif minimum > (model.config.context_window or DEFAULT_CONTEXT):
                unavailable[(stage, model_id)] = "reservation_exceeds_context"
            quota[model_id] = limits.model_dump(mode="json")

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
        # Keep the existing ledger identity stable when report/cache formats change.
        namespace = f"optimizer:{fingerprint(identity)}"
        identity["checkpoint_fingerprint"] = checkpoint_fingerprint(settings)
        metadata["budget_namespace"] = namespace
        lease_s = max(600, ceil(settings.request_deadline_s) + 60)
        lock = redis.lock(
            f"nubra:optimizer:reports:{fingerprint(str(args.output.resolve()))}",
            timeout=lease_s,
            blocking=False,
        )
        try:
            await stack.enter_async_context(lock)
        except LockError as error:
            raise InputError(
                "This optimizer output directory is in use. Resume after that run ends."
            ) from error
        except RedisError as error:
            raise GatewayError("accounting_unavailable") from error
        budgets = RedisBudgetStore(redis, args.budget_usd, namespace=namespace)
        start = await budgets.status()
        sweep_count = sum(len(config.candidates[stage]) - 1 for stage in STAGES)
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
        prior_cases = load_checkpoints(case_file) if resumed and case_file.is_file() else {}
        limiter = RedisRateLimiter(redis, namespace=settings.rate_limit_namespace)
        quota_guard = None if args.mock else OptimizerQuota(redis, limiter)
        daily_remaining: dict[str, int] = {}
        if quota_guard is not None:
            groups = {model.quota_group: model.limits for model in registry.models.values()}
            await quota_guard.refresh(set(groups))
            for group, limits in groups.items():
                remaining = await limiter.remaining_daily_requests(group, limits)
                if quota_guard.blocked(group):
                    daily_remaining[group] = 0
                elif remaining is not None:
                    daily_remaining[group] = remaining
        references = reference_order(
            config,
            registry,
            unavailable,
            len(cases),
            {
                comb: len(rows)
                for (phase, _, comb), rows in prior_cases.items()
                if phase == "reference"
            },
            daily_remaining=daily_remaining,
            deadline_s=settings.request_deadline_s,
        )
        print(
            f"Budget ${args.budget_usd:.2f}. Reserved by preflight ${search_plan.reservation:.2f}. "
            f"Ledger remaining ${start.remaining:.6f}. {search_plan.message}",
            file=sys.stderr,
            flush=True,
        )
        print(
            f"Reference preflight found {len(references)} configured combinations. "
            f"Fixed judge: {config.pipeline.stages.judge.model}. Ranking prefers reusable completed "
            f"references and local quota headroom before {config.reference_strategy}.",
            file=sys.stderr,
            flush=True,
        )
        gateway = await stack.enter_async_context(
            ExperimentGateway(
                registry,
                budgets,
                limiter,
                transport=httpx.MockTransport(
                    lambda request: mock_wire(request, mock_evaluation_completion)
                )
                if args.mock
                else None,
                configured_live_models=frozenset() if args.mock else frozenset(registry.models),
                index_fingerprint=manifest.fingerprint,
                as_of=settings.as_of_date.isoformat(),
                quota=quota_guard,
                cache_path=args.output / "optimizer_calls.jsonl",
            )
        )
        retriever = Retriever(
            qdrant, LocalEmbeddings(args.model_cache), collection=manifest.collection
        )
        graph = compile_workflow(settings, gateway, retriever, AmendmentResolver.load())
        runtime = PlanRuntime(graph, gateway, asyncio.Semaphore(1), retriever)
        summaries = []
        transient_routes: set[tuple[str, str]] = set()

        def unavailable_reason(combination: Combination) -> str | None:
            for stage, model_id in {
                **asdict(combination),
                "judge": config.pipeline.stages.judge.model,
            }.items():
                if reason := unavailable.get((stage, model_id)):
                    return reason
                group = registry.models[model_id].quota_group
                if quota_guard and quota_guard.blocked(group):
                    return "provider_daily_quota"
                if daily_remaining.get(group) == 0:
                    return "requests_per_day"
                if (stage, model_id) in transient_routes:
                    return "rate_limited"
            return None

        def progress(message: str) -> None:
            print(message, file=sys.stderr, flush=True)

        async def run_case(combination: Combination, case: Scenario) -> dict:
            await lock.extend(lease_s, replace_ttl=True)
            routes = config.pipeline.model_dump()
            for stage, model_id in {
                **asdict(combination),
                "judge": config.pipeline.stages.judge.model,
            }.items():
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
            if failure := row.get("rate_limit"):
                stage = "planner" if failure["stage"] == "repair" else failure["stage"]
                if failure["hint"] in DAILY_QUOTA_HINTS:
                    progress(
                        f"{case.id} {stage} {failure['model']} hit its daily quota "
                        f"({failure['provider_status'] or 'local admission'}, "
                        f"{failure['provider_error_class'] or failure['hint']}). "
                        f"Resume this run after {failure['reset_at_utc'] or 'the provider reset'}."
                    )
                elif row.get("error") == "rate_limited":
                    transient_routes.add((stage, failure["model"]))
                    progress(
                        f"{case.id} {stage} {failure['model']} is rate limited "
                        f"({failure['hint'] or 'rolling window'}). Trying available routes."
                    )
            if error := row.get("error"):
                attempt = next(
                    (item for item in reversed(row["attempts"]) if item["error_type"] == error),
                    None,
                )
                route = f" {attempt['stage']} {attempt['model_id']}" if attempt else ""
                progress(f"{case.id}{route}: {error}")
            else:
                progress(f"{case.id}: completed, {row['cache_hits']} gateway cache hits")
            return row

        def checkpoint(trial: Trial, row: dict) -> None:
            trial_id = {"phase": trial.phase, "stage": trial.stage, **asdict(trial.combination)}
            append_checkpoint(case_file, {"trial": trial_id, "case": row})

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
                "completed_cases": sum("error" not in row for row in trial.rows),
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
            if (
                saved
                and all(row["id"] in saved for row in trial.rows)
                and trial.status == "completed"
            ):
                return
            with trial_file.open("a", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=TRIAL_COLUMNS)
                if stream.tell() == 0:
                    writer.writeheader()
                writer.writerow(summary)

        interrupted = False
        try:
            result = (
                await search(
                    cases,
                    references[0],
                    config.candidates,
                    run_case,
                    budgets.status,
                    record,
                    case_cap=config.max_case_cost_usd,
                    min_quality=args.min_quality,
                    cases_per_category=search_plan.cases_per_category,
                    additional_finalists=search_plan.additional_finalists,
                    prior_cases=prior_cases,
                    alternate_references=tuple(references[1:]),
                    unavailable_reason=unavailable_reason,
                    checkpoint=checkpoint,
                    progress=progress,
                )
                if references
                else None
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
            comparison = next(
                summary
                for summary in summaries
                if summary["phase"] == result.phase
                and all(summary[stage] == getattr(result.combination, stage) for stage in STAGES)
            )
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
        status = "interrupted" if interrupted else "selected" if result else "infeasible"
        if status == "infeasible" and any(
            row["status"] == "quota_deferred" or row["trial_error"] == "rate_limited"
            for row in summaries
        ):
            status = "quota_deferred"
        baseline = next(
            (
                row
                for row in summaries
                if row["phase"] == "reference" and row["status"] == "completed"
            ),
            None,
        )
        if end is None or any(row["status"] == "accounting_unavailable" for row in summaries):
            notice = "Redis accounting was unavailable. Restore it and rerun with the same run ID."
        elif not references:
            notice = (
                "No reference can fit the configured quota ceilings. Check available model "
                "credentials, stage output caps and quota groups for a complete 22-case reference."
            )
        elif status == "quota_deferred":
            notice = "Some routes are temporarily limited. Rerun with the same run ID after reset."
        elif result is None and any(row["status"] == "insufficient_budget" for row in summaries):
            notice = "The remaining search budget cannot cover the unfinished evaluations."
        elif baseline is None:
            notice = "No complete reference. Inspect trial_error and per_trial_cases.jsonl."
        elif result is None:
            notice = "No fully evaluated configuration passed all quality gates."
        else:
            notice = None
        report = {
            **metadata,
            "index_fingerprint": manifest.fingerprint,
            "status": status,
            "selected": asdict(result.combination) if result is not None else None,
            "before": baseline,
            "after": comparison,
            "trials": summaries,
            "notice": notice,
            "search_cost_this_execution_usd": None
            if end is None
            else str(end.confirmed + end.uncertain - start.confirmed - start.uncertain),
            "ledger": None if end is None else {**asdict(end), "remaining": end.remaining},
        }
        report = json.loads(json.dumps(report, default=str, allow_nan=False))
        if not trial_file.exists():
            atomic_text(trial_file, ",".join(TRIAL_COLUMNS) + "\n")
        atomic_text(args.output / "before_after.json", json.dumps(report, indent=2) + "\n")
        if end is not None:
            progress(
                f"Search {status}. Cumulative spend ${end.confirmed + end.uncertain:.6f} "
                f"of ${end.budget:.2f}; ${end.reserved:.6f} reserved."
            )
        else:
            progress(f"Search {status}. Budget ledger unavailable.")
        if report["notice"]:
            progress(report["notice"])
        if result is not None:
            routes = ", ".join(
                f"{stage}={model}" for stage, model in asdict(result.combination).items()
            )
            progress(
                f"Qualifying configuration ({routes}), quality {result.report['quality']:.4f}."
            )
        publish_selection(
            selected_path,
            result,
            mode="deterministic_mock" if args.mock else None,
            config=config,
            min_quality=args.min_quality,
        )
        return report
