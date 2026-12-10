"""Worker-local graph, gateway, and index retrieval dependencies."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

import httpx
from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver
from planner.config import ModelRegistry, Settings
from planner.embeddings import LocalEmbeddings
from planner.gateway import ModelGateway
from planner.gateway.accounting import InMemoryBudgetStore, InMemoryRateLimiter
from planner.gateway.routing import PipelineConfig, resolve_registry
from planner.mock_models import DEMO_MODEL, mock_completion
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


def build_mock_runtime(settings: Settings, qdrant: AsyncQdrantClient) -> PlanRuntime:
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
                    "price_per_million_tokens": {"input": 0, "output": 0},
                    "limits": {"requests_per_minute": 600, "tokens_per_minute": 4_000_000},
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
    gateway = ModelGateway(
        resolve_registry(registry, {"MOCK_TOKEN": "local-mock-transport"}),
        InMemoryBudgetStore(settings.total_budget_usd),
        InMemoryRateLimiter(),
        pipeline=pipeline,
        transport=httpx.MockTransport(mock_completion),
    )
    return PlanRuntime(
        compile_workflow(settings, gateway, retriever, resolver),
        gateway,
        asyncio.Semaphore(settings.max_inflight),
        retriever,
    )
