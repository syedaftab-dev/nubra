"""Run the fixed analyzer fixture on explicitly verified free-tier routes."""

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
    direct_fixture_provider,
    fixture_messages,
    fixture_response_format,
)
from planner.gateway.routing import resolve_registry


async def check(
    registry_path: Path,
    provider: str = "gemini",
    model_id: str | None = None,
    *,
    strict_fixture: bool = False,
) -> dict:
    config = load_model_registry(registry_path)
    if strict_fixture:
        if provider != "groq" or model_id is None:
            raise ValueError("Strict fixture mode requires one Groq registry model")
        config = config.model_copy(
            update={
                "models": [
                    model.model_copy(
                        update={
                            "extra_body": {
                                **model.extra_body,
                                "response_format": fixture_response_format(),
                            }
                        }
                    )
                    if model.id == model_id
                    else model
                    for model in config.models
                ]
            }
        )
    registry = resolve_registry(config)
    selected = [
        model
        for model in registry.models.values()
        if (model_id is None or model.config.id == model_id)
        and (
            model.base_url == GEMINI_BASE and model.config.model in FREE_GEMMA_IDS
            if provider == "gemini"
            else direct_fixture_provider(model.base_url) == provider
        )
    ][:2]
    rows = []
    async with (
        httpx.AsyncClient(timeout=10, trust_env=False, follow_redirects=False) as metadata,
        ModelGateway(
            registry,
            InMemoryBudgetStore(Decimal(0)),
            InMemoryRateLimiter(),
            verified_live_models=frozenset(model.config.id for model in selected),
            verified_direct_fixtures=frozenset(model.config.id for model in selected),
            attempt_timeout_s=60,
        ) as gateway,
    ):
        for model in selected:
            config = model.config
            row = {"model_id": config.model, "registry_id": config.id}
            rows.append(row)
            try:
                if provider == "gemini":
                    available = await metadata.get(
                        f"{GEMINI_BASE.removesuffix('/openai')}/models/{config.model}",
                        headers={"x-goog-api-key": model.credential.get_secret_value()},
                    )
                else:
                    headers = {"Authorization": f"Bearer {model.credential.get_secret_value()}"}
                    available = (
                        await metadata.get(f"{model.base_url}/models", headers=headers)
                        if provider == "groq"
                        else await metadata.get(
                            f"{model.base_url.removesuffix('/v1')}/models/search",
                            headers=headers,
                            params={"search": config.model},
                        )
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
                if provider != "gemini":
                    entries = public.get("data" if provider == "groq" else "result", [])
                    public = next(
                        (
                            item
                            for item in entries
                            if item.get("id" if provider == "groq" else "name") == config.model
                        ),
                        {},
                    )
                    if not public:
                        row["failure"] = "model_not_in_account_catalog"
                        continue
                row["context"] = {
                    "input_tokens": public.get("inputTokenLimit")
                    or public.get("context_window")
                    or config.context_window,
                    "output_tokens": public.get("outputTokenLimit") or config.output_limit,
                }
                row["configured_limits"] = model.limits.model_dump()
            except (httpx.HTTPError, ValueError, AttributeError, TypeError):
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
        "provider": provider,
        "provider_structured_format": strict_fixture,
        "output_cap": PROBE_OUTPUT_CAP,
        "zero_price_basis": {
            "gemini": "Google lists the Gemma 4 Developer API family as free-only",
            "groq": "User-confirmed Free plan and model listed in Groq's Free plan rate table",
            "cloudflare": "User-confirmed Workers Free plan with hard free-neuron allowance",
        }[provider],
        "availability": dict(registry.availability),
        "models": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=Path("config/provider-probes.yaml"))
    parser.add_argument("--provider", choices=("gemini", "groq", "cloudflare"), default="gemini")
    parser.add_argument("--model-id", help="Probe only this registry entry")
    parser.add_argument(
        "--strict-fixture", action="store_true", help="Use Groq's strict JSON Schema mode"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(
        check(args.registry, args.provider, args.model_id, strict_fixture=args.strict_fixture)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
