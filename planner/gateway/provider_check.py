"""Run the direct Gemini zero-price analyzer fixture without touching serving routes."""

import argparse
import asyncio
import json
from decimal import Decimal
from pathlib import Path
from time import monotonic

import httpx

from planner.analyzer import ScenarioAnalysis
from planner.config import load_model_registry
from planner.gateway import LLMRequest, ModelGateway, RequestContext
from planner.gateway.accounting import InMemoryBudgetStore, InMemoryRateLimiter, RequestBudget
from planner.gateway.contracts import GatewayError
from planner.gateway.provider_fixture import (
    FREE_GEMMA_IDS,
    GEMINI_BASE,
    PROBE_OUTPUT_CAP,
    fixture_messages,
)
from planner.gateway.routing import resolve_registry


async def check(registry_path: Path) -> dict:
    registry = resolve_registry(load_model_registry(registry_path))
    rows = []
    async with (
        httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as metadata,
        ModelGateway(
            registry,
            InMemoryBudgetStore(Decimal(0)),
            InMemoryRateLimiter(),
            verified_live_models=frozenset(registry.models),
            attempt_timeout_s=60,
        ) as gateway,
    ):
        for model in registry.models.values():
            config = model.config
            if model.base_url != GEMINI_BASE or config.model not in FREE_GEMMA_IDS:
                continue
            row = {"model_id": config.model, "registry_id": config.id}
            rows.append(row)
            try:
                endpoint = f"{GEMINI_BASE.removesuffix('/openai')}/models/{config.model}"
                available = await metadata.get(
                    endpoint, headers={"x-goog-api-key": model.credential.get_secret_value()}
                )
                row["metadata_http_status"] = available.status_code
                if not available.is_success:
                    row["failure"] = (
                        "authentication"
                        if available.status_code in {401, 403}
                        else "metadata_unavailable"
                    )
                    continue
                public = available.json()
                row["context"] = {
                    "input_tokens": public.get("inputTokenLimit"),
                    "output_tokens": public.get("outputTokenLimit"),
                }
            except (httpx.HTTPError, ValueError, AttributeError):
                row["failure"] = "metadata_unavailable"
                continue
            started = monotonic()
            context = RequestContext(RequestBudget(Decimal(0)))
            request = LLMRequest(
                model_id=config.id,
                stage="analyzer",
                max_output_tokens=PROBE_OUTPUT_CAP,
                messages=fixture_messages(),
                deadline=started + 65,
                context=context,
            )
            try:
                data, response = await gateway.generate_json_with_response(
                    request,
                    ScenarioAnalysis,
                    optimization=True,
                )
                row["response"] = data.model_dump(mode="json")
                row["provider_model"] = response.actual_provider_model
                row["finish_reason"] = response.finish_reason
            except GatewayError as error:
                row["failure"] = error.code
                row["provider_hint"] = error.provider_hint
                row["retry_after_s"] = error.retry_after
            row["wall_latency_ms"] = round((monotonic() - started) * 1000, 3)
            row["attempts"] = [attempt.model_dump(mode="json") for attempt in context.attempts]
    return {
        "mode": "synthetic_analyzer_fixture",
        "output_cap": PROBE_OUTPUT_CAP,
        "zero_price_basis": "Google lists the Gemma 4 Developer API family as free-only",
        "models": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path("config/provider-probes.yaml"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(check(args.registry))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
