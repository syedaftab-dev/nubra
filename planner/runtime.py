"""Worker-local graph, gateway, and index retrieval dependencies."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver
from planner.config import ENV_REFERENCE, ModelRegistry, Settings, load_model_registry
from planner.embeddings import LocalEmbeddings
from planner.gateway import ModelGateway
from planner.gateway.accounting import BudgetStore, RateLimiter
from planner.gateway.routing import (
    PipelineConfig,
    RuntimeRegistry,
    load_pipeline,
    read_selection,
    resolve_registry,
)
from planner.mock_models import DEMO_MODEL, mock_completion, mock_wire
from planner.retrieval import Retriever
from planner.workflow import PlanGraph, compile_workflow


@dataclass
class PlanRuntime:
    graph: PlanGraph
    gateway: ModelGateway
    capacity: asyncio.Semaphore
    retriever: Retriever
    embeddings_ready: bool = False

    async def warm_embeddings(self) -> None:
        await self.retriever.embeddings.query("Local embedding readiness probe", "hybrid")
        self.embeddings_ready = True


def resolve_mock_registry(registry: ModelRegistry) -> RuntimeRegistry:
    # MockTransport intercepts every request. Provider credentials are unnecessary.
    environ = {
        name: f"local-fixture-{name}"
        for model in registry.models
        for name in (model.api_key_env, *ENV_REFERENCE.findall(model.base_url))
    }
    for model in registry.models:
        environ.update(
            {ref[2:-1]: f"local-fixture-{ref[2:-1]}" for ref in model.extra_headers.values()}
        )
    return resolve_registry(registry, environ)


def build_mock_runtime(
    settings: Settings,
    qdrant: AsyncQdrantClient,
    budgets: BudgetStore,
    limiter: RateLimiter,
    *,
    handler: Callable[[httpx.Request], httpx.Response] = mock_completion,
) -> PlanRuntime:
    resolver = AmendmentResolver.load()
    retriever = Retriever(qdrant, LocalEmbeddings(Path("data/processed/models")))
    registry = ModelRegistry.model_validate(
        {
            "models": [
                {
                    "id": DEMO_MODEL,
                    "api": "openai",
                    "base_url": "https://nubra-mock.invalid/v1",
                    "api_key_env": "MOCK_TOKEN",
                    "model": DEMO_MODEL,
                    "context_window": 262144,
                    "price_per_million_tokens": {
                        "input": settings.mock_token_price,
                        "output": settings.mock_token_price,
                    },
                    "notional_pricing": bool(settings.mock_token_price),
                    "limits": {
                        "requests_per_minute": settings.mock_rpm,
                        "tokens_per_minute": settings.mock_tpm,
                    },
                }
            ]
        }
    )
    pipeline = PipelineConfig.model_validate(
        {
            "stages": dict.fromkeys(
                ("analyzer", "planner", "verifier", "judge"),
                {"model": DEMO_MODEL, "max_output_tokens": 1800, "fallback": []},
            )
        }
    )
    selection = read_selection(settings.model_selected_path)
    if selection is not None and selection.mode == "deterministic_mock":
        registry = load_model_registry(settings.model_registry_path)
        pipeline = load_pipeline(settings.model_pipeline_path, registry, selection=selection)
        transport = httpx.MockTransport(lambda request: mock_wire(request, handler))
    else:
        transport = httpx.MockTransport(handler)
    gateway = ModelGateway(
        resolve_mock_registry(registry),
        budgets,
        limiter,
        pipeline=pipeline,
        transport=transport,
    )
    return PlanRuntime(
        compile_workflow(settings, gateway, retriever, resolver),
        gateway,
        asyncio.Semaphore(settings.max_inflight),
        retriever,
    )
