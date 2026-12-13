"""FastAPI entry point for health probes and verified compliance plans."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from http import HTTPStatus
from math import ceil
from os import getpid
from time import monotonic, perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from redis.asyncio import Redis
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response

from planner.config import Settings
from planner.gateway import RequestContext
from planner.gateway.accounting import BudgetStore, RateLimiter, RequestBudget
from planner.gateway.contracts import AttemptUsage, GatewayError, Stage
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.infrastructure import Infrastructure, create_qdrant_client, create_redis_client
from planner.plan_api import LedgerUsage, PlanRequest, PlanResponse, assemble_response
from planner.runtime import PlanRuntime, build_live_runtime, build_mock_runtime

log = structlog.wrap_logger(
    structlog.PrintLogger(),
    processors=[
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ],
)


def error_response(
    status: int, error_type: str, message: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"type": error_type, "message": message}},
        status_code=status,
        headers=headers,
    )


def create_app(
    settings: Settings | None = None,
    *,
    redis_factory: Callable[[Settings], Redis] = create_redis_client,
    qdrant_factory: Callable[[Settings], AsyncQdrantClient] = create_qdrant_client,
    mock_runtime_factory: Callable[
        [Settings, AsyncQdrantClient, BudgetStore, RateLimiter], PlanRuntime
    ] = (build_mock_runtime),
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings if settings is not None else Settings.from_env()
        if config.plan_mode == "live" and not config.live_processing_approved:
            raise RuntimeError(
                "External regulatory inference requires confirmed processing permission."
            )
        async with AsyncExitStack() as stack:
            redis = redis_factory(config)
            stack.push_async_callback(redis.aclose)
            budgets = RedisBudgetStore(
                redis, config.total_budget_usd, namespace=config.budget_ledger_namespace
            )
            qdrant = qdrant_factory(config)
            stack.push_async_callback(qdrant.close)
            infrastructure = Infrastructure(redis, qdrant)
            app.state.infrastructure = infrastructure
            app.state.settings = config
            app.state.budget_store = budgets
            status = await infrastructure.readiness()
            runtime = None
            if config.plan_mode in {"mock", "live"}:
                limiter = RedisRateLimiter(redis, namespace=config.rate_limit_namespace)
                factory = mock_runtime_factory if config.plan_mode == "mock" else build_live_runtime
                runtime = factory(config, qdrant, budgets, limiter)
                if config.workers > 1 and not (
                    isinstance(runtime.gateway.budgets, RedisBudgetStore)
                    and isinstance(runtime.gateway.limiter, RedisRateLimiter)
                ):
                    await runtime.gateway.aclose()
                    raise RuntimeError("Multiple workers require Redis budget and rate accounting.")
                await stack.enter_async_context(runtime.gateway)

                async def warm() -> None:
                    try:
                        async with asyncio.timeout(30):
                            await runtime.warm_embeddings()
                    except (TimeoutError, RuntimeError, ValueError, OSError) as exc:
                        log.error("embeddings_unavailable", exception_type=type(exc).__name__)

                if status.knowledge_index:
                    await warm()
                else:

                    async def await_index() -> None:
                        log.info("knowledge_index_building")
                        while not (await infrastructure.readiness()).knowledge_index:
                            await asyncio.sleep(2)
                        await warm()
                        log.info(
                            "knowledge_index_published", embeddings_ready=runtime.embeddings_ready
                        )

                    task = asyncio.create_task(await_index())

                    async def stop_warmup() -> None:
                        task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task

                    stack.push_async_callback(stop_warmup)
            app.state.plan_runtime = runtime
            log.info(
                "startup_probe",
                mode=config.plan_mode,
                redis=status.redis,
                qdrant=status.qdrant,
                knowledge_index=status.knowledge_index,
            )
            yield

    app = FastAPI(title="Nubra Compliance Planner", lifespan=lifespan)

    @app.middleware("http")
    async def log_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid4().hex
        request.state.request_id = request_id
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            log.error("request_failed", request_id=request_id, exception_type=type(exc).__name__)
            response = error_response(500, "internal_error", "An internal error occurred.")
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Nubra-Mode"] = request.app.state.settings.plan_mode
        log.info(
            "request",
            request_id=request_id,
            method=request.method,
            status_code=response.status_code,
            latency_ms=round((perf_counter() - started) * 1000, 3),
        )
        return response

    @app.exception_handler(HTTPException)
    async def handle_http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        try:
            status = HTTPStatus(exc.status_code)
        except ValueError:
            return error_response(exc.status_code, "http_error", "HTTP error.", exc.headers)
        return error_response(exc.status_code, status.name.lower(), status.phrase, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_invalid_request(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(422, "invalid_request", "The request failed validation.")

    @app.exception_handler(GatewayError)
    async def handle_gateway_error(_request: Request, exc: GatewayError) -> JSONResponse:
        headers = (
            {
                "Retry-After": str(
                    max(1, ceil(exc.retry_after if exc.retry_after is not None else 60))
                )
            }
            if exc.code == "rate_limited"
            else None
        )
        return JSONResponse(exc.as_api_error(), status_code=exc.status_code, headers=headers)

    @app.exception_handler(ResponseHandlingException)
    @app.exception_handler(UnexpectedResponse)
    async def handle_qdrant_error(_request: Request, _exc: Exception) -> JSONResponse:
        return error_response(503, "qdrant_unavailable", "Qdrant could not complete retrieval.")

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", responses={503: {"description": "Required dependency unavailable"}})
    async def readiness(request: Request) -> Response:
        infrastructure: Infrastructure = request.app.state.infrastructure
        status = await infrastructure.readiness()
        if not status.redis:
            return error_response(503, "redis_unavailable", "Redis is unavailable.")
        if not status.qdrant:
            return error_response(503, "qdrant_unavailable", "Qdrant is unavailable.")
        if not status.knowledge_index:
            if request.app.state.settings.plan_mode == "disabled":
                return error_response(
                    503,
                    "knowledge_index_unavailable",
                    "The required knowledge index is unavailable.",
                )
            return error_response(
                503, "index_building", "The knowledge index is building or awaiting publication."
            )
        runtime: PlanRuntime | None = request.app.state.plan_runtime
        budgets: RedisBudgetStore = request.app.state.budget_store
        await budgets.status()
        if runtime is not None and not runtime.embeddings_ready:
            return error_response(
                503, "embeddings_unavailable", "Local embeddings are unavailable."
            )
        if runtime is not None and not runtime.gateway.accounting_available:
            return error_response(503, "accounting_unavailable", "Model accounting is unavailable.")
        return JSONResponse({"status": "ready"})

    @app.get("/v1/usage", response_model=LedgerUsage)
    async def ledger_usage(request: Request) -> LedgerUsage:
        budgets: RedisBudgetStore = request.app.state.budget_store
        status = await budgets.status()
        return LedgerUsage(
            budget_usd=float(status.budget),
            confirmed_usd=float(status.confirmed),
            reserved_usd=float(status.reserved),
            uncertain_usd=float(status.uncertain),
            remaining_usd=float(status.remaining),
            known_input_tokens=status.known_input_tokens,
            known_output_tokens=status.known_output_tokens,
        )

    @app.post("/v1/plan", response_model=PlanResponse)
    async def plan(
        body: PlanRequest, request: Request, response: Response
    ) -> PlanResponse | JSONResponse:
        runtime: PlanRuntime | None = request.app.state.plan_runtime
        config: Settings = request.app.state.settings
        if runtime is None:
            return error_response(503, "planning_disabled", "Planning is disabled in this mode.")
        if not runtime.embeddings_ready:
            if not (await request.app.state.infrastructure.readiness()).knowledge_index:
                return error_response(
                    503,
                    "index_building",
                    "The knowledge index is building or awaiting publication.",
                )
            return error_response(
                503, "embeddings_unavailable", "Local embeddings are unavailable."
            )
        started = monotonic()
        cap = config.max_cost_per_request_usd
        if body.max_cost_usd is not None:
            cap = min(cap, body.max_cost_usd)
        stage_attempts: Counter[Stage] = Counter()
        request_id = request.state.request_id

        def log_attempt(attempt: AttemptUsage) -> None:
            stage_attempts[attempt.stage] += 1
            log.info(
                "model_attempt",
                request_id=request_id,
                mode=config.plan_mode,
                worker_pid=getpid(),
                stage=attempt.stage,
                model_id=attempt.model_id,
                attempt=attempt.attempt_number,
                stage_attempt=stage_attempts[attempt.stage],
                outcome=attempt.outcome,
                error_type=attempt.error_type,
                error_class=attempt.provider_error_class
                or attempt.error_type
                or ("CancelledError" if attempt.outcome == "cancelled" else None),
                provider_status=attempt.provider_status,
                provider_error_class=attempt.provider_error_class,
                provider_hint=attempt.provider_hint,
                input_tokens=attempt.input_tokens,
                output_tokens=attempt.output_tokens,
                confirmed_cost_usd=str(attempt.confirmed_cost),
                uncertain_cost_usd=str(attempt.uncertain_cost),
                latency_ms=attempt.latency_ms,
            )

        context = RequestContext(RequestBudget(cap), request_id=request_id, on_attempt=log_attempt)
        deadline = started + config.request_deadline_s
        timer = asyncio.timeout(config.request_deadline_s)
        try:
            async with timer, runtime.capacity:
                final = await runtime.graph.ainvoke(
                    {"scenario": body.scenario, "context": context, "deadline": deadline},
                    config={"recursion_limit": 8},
                )
        except TimeoutError as exc:
            if timer.expired():
                raise GatewayError("deadline_exceeded") from exc
            raise
        verified = final["result"]
        if verified.repair_skipped:
            response.headers["X-Nubra-Repair"] = "skipped"
        return assemble_response(
            verified, context, latency_ms=round((monotonic() - started) * 1000, 3)
        )

    return app


app = create_app()
