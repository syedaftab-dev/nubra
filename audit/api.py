"""Audit-only API entry point using the production graph and a loopback HTTP provider."""

import asyncio
import os
from contextvars import ContextVar
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel
from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver
from planner.api import create_app
from planner.config import ModelRegistry, Settings
from planner.embeddings import LocalEmbeddings
from planner.gateway.accounting import BudgetStore, RateLimiter
from planner.gateway.contracts import LLMRequest, LLMResponse
from planner.gateway.routing import PipelineConfig, RuntimeRegistry, resolve_registry
from planner.gateway.service import ModelGateway, _Prepared
from planner.retrieval import Retriever
from planner.runtime import PlanRuntime
from planner.workflow import compile_workflow

T = TypeVar("T", bound=BaseModel)
current_call: ContextVar[LLMRequest] = ContextVar("current_call")


class AuditGateway(ModelGateway):
    def __init__(
        self,
        registry: RuntimeRegistry,
        budgets: BudgetStore,
        limiter: RateLimiter,
        *,
        pipeline: PipelineConfig,
    ) -> None:
        port = int(os.environ["AUDIT_PROVIDER_PORT"])
        self.provider = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            limits=httpx.Limits(max_connections=128),
        )
        super().__init__(
            registry,
            budgets,
            limiter,
            pipeline=pipeline,
            transport=httpx.MockTransport(self.forward),
            attempt_timeout_s=float(os.environ["AUDIT_ATTEMPT_TIMEOUT"]),
        )

    async def forward(self, request: httpx.Request) -> httpx.Response:
        call = current_call.get()
        return await self.provider.post(
            "/v1/chat/completions",
            content=request.content,
            headers={
                "content-type": "application/json",
                "x-audit-request": call.context.request_id,
                "x-audit-stage": call.stage,
                "x-audit-worker": str(os.getpid()),
            },
            timeout=httpx.Timeout(**request.extensions["timeout"]),
        )

    async def _attempt(
        self, request: LLMRequest, prepared: _Prepared, schema: type[T] | None
    ) -> tuple[LLMResponse, T | None]:
        token = current_call.set(request)
        try:
            return await super()._attempt(request, prepared, schema)
        finally:
            current_call.reset(token)

    async def aclose(self) -> None:
        try:
            await super().aclose()
        finally:
            await self.provider.aclose()


def build_runtime(
    settings: Settings,
    qdrant: AsyncQdrantClient,
    budgets: BudgetStore,
    limiter: RateLimiter,
) -> PlanRuntime:
    primary = {
        "id": "audit-primary",
        "model": "audit-primary",
        "api": "openai",
        "base_url": "http://audit.invalid/v1",
        "api_key_env": "AUDIT_TOKEN",
        "context_window": 262144,
        "price_per_million_tokens": {
            "input": os.environ["AUDIT_INPUT_PRICE"],
            "output": os.environ["AUDIT_OUTPUT_PRICE"],
        },
        "notional_pricing": True,
        "limits": {
            "requests_per_minute": settings.mock_rpm,
            "tokens_per_minute": settings.mock_tpm,
        },
    }
    registry = ModelRegistry.model_validate(
        {"models": [primary, {**primary, "id": "audit-backup", "model": "audit-backup"}]}
    )
    route = {"model": "audit-primary", "max_output_tokens": 512, "fallback": ["audit-backup"]}
    pipeline = PipelineConfig.model_validate(
        {
            "stages": {
                **dict.fromkeys(("analyzer", "planner", "verifier"), route),
                "judge": {**route, "fallback": []},
            }
        }
    )
    gateway = AuditGateway(
        resolve_registry(registry, {"AUDIT_TOKEN": "synthetic-audit-credential"}),
        budgets,
        limiter,
        pipeline=pipeline,
    )
    retriever = Retriever(qdrant, LocalEmbeddings(Path("data/processed/models")))
    graph = compile_workflow(settings, gateway, retriever, AmendmentResolver.load())
    return PlanRuntime(graph, gateway, asyncio.Semaphore(settings.max_inflight), retriever)


if Settings.from_env().plan_mode != "mock":
    raise RuntimeError("The audit API requires PLAN_MODE=mock")

app = create_app(mock_runtime_factory=build_runtime)
