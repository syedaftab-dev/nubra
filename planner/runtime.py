"""Worker-local graph, gateway, and index retrieval dependencies."""

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver
from planner.config import ENV_REFERENCE, ModelConfig, ModelRegistry, Settings, load_model_registry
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


def approved_live_registry(settings: Settings, models: ModelRegistry) -> RuntimeRegistry:
    if not settings.live_processing_approved:
        raise ValueError(
            "Live inference requires processing permission. Set LIVE_PROCESSING_APPROVED=true."
        )
    registry = resolve_registry(models)
    if not registry.models:
        raise ValueError(
            "No configured model has a valid credential. "
            + _credential_setup_hint(models.models, registry)
        )
    if not settings.live_billing_approved and any(
        model.config.price_per_million_tokens.input or model.config.price_per_million_tokens.output
        for model in registry.models.values()
    ):
        raise ValueError("Nonzero-price model requires explicit billing approval.")
    return registry


def _credential_setup_hint(models: list[ModelConfig], registry: RuntimeRegistry) -> str:
    names = {
        name
        for model in models
        if registry.availability.get(model.id) == "missing_or_invalid_environment"
        for name in (
            model.api_key_env,
            *ENV_REFERENCE.findall(model.base_url),
            *(ref[2:-1] for ref in model.extra_headers.values()),
        )
    }
    if not names:
        return "Enable the required models in the model registry."
    missing = {name for name in names if not os.environ.get(name, "").strip()}
    if missing:
        return "Set these environment variables: " + ", ".join(sorted(missing)) + "."
    return "Check the values of these environment variables: " + ", ".join(sorted(names)) + "."


def build_live_runtime(
    settings: Settings,
    qdrant: AsyncQdrantClient,
    budgets: BudgetStore,
    limiter: RateLimiter,
    *,
    registry_override: ModelRegistry | None = None,
) -> PlanRuntime:
    models = registry_override or load_model_registry(settings.model_registry_path)
    registry = approved_live_registry(settings, models)
    selection = read_selection(settings.model_selected_path)
    if selection is not None and selection.mode == "deterministic_mock":
        selection = None
    pipeline = load_pipeline(settings.model_pipeline_path, models, selection=selection)
    unavailable = {
        stage: pipeline.route(stage).model
        for stage in ("analyzer", "planner", "verifier", "judge")
        if pipeline.route(stage).model not in registry.models
    }
    if unavailable:
        stages = ", ".join(unavailable)
        required = [model for model in models.models if model.id in unavailable.values()]
        raise ValueError(
            f"Configured models are unavailable for {stages}. "
            + _credential_setup_hint(required, registry)
        )
    gateway_type = ModelGateway
    gateway_options = {}
    if settings.planner_mode == "full_context":
        from planner.full_context import FullContextGateway

        gateway_type = FullContextGateway
        gateway_options = {
            "cache": settings.full_context_cache,
            "spacing_redis": getattr(budgets, "_client", None),
            "attempt_timeout_s": 600,
            "connect_timeout_s": 30,
            "retries_per_model": 0,
        }
    gateway = gateway_type(
        registry,
        budgets,
        limiter,
        pipeline=pipeline,
        configured_live_models=frozenset(registry.models),
        max_rate_queue_wait_s=settings.max_rate_queue_wait_s,
        **gateway_options,
    )
    retriever = Retriever(qdrant, LocalEmbeddings(settings.embedding_cache))
    return PlanRuntime(
        compile_workflow(settings, gateway, retriever, AmendmentResolver.load()),
        gateway,
        asyncio.Semaphore(settings.max_inflight),
        retriever,
    )


def require_judge_permission(
    settings: Settings, registry: RuntimeRegistry, pipeline: PipelineConfig
) -> None:
    judge = registry.models.get(pipeline.route("judge").model)
    if judge is None:
        raise ValueError("Fixed judge is unavailable.")
    if (
        urlsplit(judge.base_url).hostname not in {"localhost", "127.0.0.1", "::1"}
        and not settings.live_evaluation_approved
    ):
        raise ValueError(
            "External evaluation sends scoring material to the fixed judge. "
            "Set LIVE_EVALUATION_APPROVED=true."
        )


def build_mock_runtime(
    settings: Settings,
    qdrant: AsyncQdrantClient,
    budgets: BudgetStore,
    limiter: RateLimiter,
    *,
    handler: Callable[[httpx.Request], httpx.Response] = mock_completion,
) -> PlanRuntime:
    resolver = AmendmentResolver.load()
    retriever = Retriever(qdrant, LocalEmbeddings(settings.embedding_cache))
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
