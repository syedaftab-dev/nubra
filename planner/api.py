"""FastAPI entry point for liveness and infrastructure readiness."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from http import HTTPStatus
from time import perf_counter
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from qdrant_client import AsyncQdrantClient
from redis.asyncio import Redis
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response

from planner.config import Settings
from planner.infrastructure import Infrastructure, create_qdrant_client, create_redis_client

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
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings if settings is not None else Settings.from_env()
        async with AsyncExitStack() as stack:
            redis = redis_factory(config)
            stack.push_async_callback(redis.aclose)
            qdrant = qdrant_factory(config)
            stack.push_async_callback(qdrant.close)
            infrastructure = Infrastructure(redis, qdrant)
            app.state.infrastructure = infrastructure
            status = await infrastructure.readiness()
            log.info(
                "startup_probe",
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
            return error_response(
                503, "knowledge_index_unavailable", "The required knowledge index is unavailable."
            )
        return JSONResponse({"status": "ready"})

    return app


app = create_app()
