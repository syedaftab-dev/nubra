"""Offline registry checks and explicitly bounded zero-price synthetic probes."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import monotonic

import httpx

from planner.config import Settings, load_model_registry
from planner.gateway.accounting import InMemoryBudgetStore, InMemoryRateLimiter, RequestBudget
from planner.gateway.contracts import GatewayError, LLMRequest, Message, RequestContext
from planner.gateway.routing import ResolvedModel, load_pipeline, resolve_registry
from planner.gateway.service import (
    OPENROUTER_BASE,
    SMOKE_DEFAULT_OUTPUT_TOKENS,
    SMOKE_OUTPUT_CAP,
    SMOKE_PROMPT,
    ModelGateway,
    SmokeResult,
    is_free_probe_route,
)

MAX_LIVE_MODELS = 5


def _zero_price(raw: object) -> bool:
    try:
        return Decimal(str(raw)) == 0
    except (InvalidOperation, ValueError):
        return False


def _catalog_free(model: ResolvedModel, entries: dict) -> bool:
    row = entries.get(model.config.model, {})
    pricing = row.get("pricing")
    if not isinstance(pricing, dict):
        return False
    return (
        _zero_price(pricing.get("prompt"))
        and _zero_price(pricing.get("completion"))
        and all(_zero_price(pricing.get(key, 0)) for key in ("request", "internal_reasoning"))
    )


async def verify_live_catalog(
    models: list[ResolvedModel],
    *,
    transport: httpx.MockTransport | None = None,
) -> tuple[set[str], dict[str, dict]]:
    by_credential: dict[str, list[ResolvedModel]] = defaultdict(list)
    rows = {}
    allowed: set[str] = set()
    for model in models:
        if is_free_probe_route(model):
            by_credential[model.credential.get_secret_value()].append(model)
        else:
            rows[model.config.id] = {"availability": "free_route_unverified"}
    async with httpx.AsyncClient(
        timeout=8,
        trust_env=False,
        follow_redirects=False,
        transport=transport,
    ) as client:
        for credential, entries in by_credential.items():
            headers = {"Authorization": f"Bearer {credential}"}
            status = None
            try:
                key_response = await client.get(OPENROUTER_BASE + "/key", headers=headers)
                status = key_response.status_code
                details = key_response.json() if status == 200 else {}
                free = details.get("data", {}).get("is_free_tier") is True
                if not free:
                    for model in entries:
                        rows[model.config.id] = {
                            "availability": "free_account_unverified",
                            "http_status": status,
                        }
                    continue
                catalog = await client.get(OPENROUTER_BASE + "/models", headers=headers)
                status = catalog.status_code
                payload = catalog.json() if status == 200 else {}
                records = {
                    item.get("id"): item
                    for item in payload.get("data", [])
                    if isinstance(item, dict) and isinstance(item.get("id"), str)
                }
                for model in entries:
                    if _catalog_free(model, records):
                        allowed.add(model.config.id)
                    else:
                        rows[model.config.id] = {
                            "availability": "zero_price_catalog_entry_unverified",
                            "http_status": status,
                        }
            except (ValueError, AttributeError, TypeError, httpx.HTTPError):
                for model in entries:
                    rows[model.config.id] = {
                        "availability": "catalog_verification_failed",
                        "http_status": status,
                    }
    return allowed, rows


async def check_models(
    registry_path: Path,
    pipeline_path: Path,
    selected_path: Path,
    *,
    live: bool,
    model_ids: list[str] | None = None,
    output_tokens: int = SMOKE_DEFAULT_OUTPUT_TOKENS,
) -> dict:
    if not 1 <= output_tokens <= SMOKE_OUTPUT_CAP:
        raise ValueError(f"Synthetic probe output must be between 1 and {SMOKE_OUTPUT_CAP} tokens")
    registry = load_model_registry(registry_path)
    snapshot = resolve_registry(registry)
    pipeline = load_pipeline(pipeline_path, registry, selected_path=selected_path)
    models = {
        entry.id: {
            "provider_model": entry.model,
            "protocol": entry.protocol,
            "configuration": snapshot.availability[entry.id],
        }
        for entry in registry.models
    }
    report = {
        "mode": "synthetic_live" if live else "configuration_only",
        "stages": pipeline.model_dump(mode="json")["stages"],
        "models": models,
    }
    if not live:
        return report
    selected = list(
        dict.fromkeys(
            model_ids
            or [
                model_id
                for model_id, model in snapshot.models.items()
                if is_free_probe_route(model)
            ]
        )
    )
    if len(selected) > MAX_LIVE_MODELS or any(model_id not in models for model_id in selected):
        raise ValueError("select no more than five configured model IDs")
    candidates = [snapshot.models[model_id] for model_id in selected if model_id in snapshot.models]
    allowed, catalog_status = await verify_live_catalog(candidates)
    for model_id, status in catalog_status.items():
        models[model_id].update(status)
    for model_id in selected:
        if model_id not in snapshot.models:
            models[model_id]["availability"] = "configuration_unavailable"
    settings = Settings.from_env()
    budgets = InMemoryBudgetStore(min(settings.total_budget_usd, Decimal("0.05")))
    limiter = InMemoryRateLimiter()
    async with ModelGateway(
        snapshot,
        budgets,
        limiter,
        verified_live_models=frozenset(allowed),
        attempt_timeout_s=12,
    ) as gateway:
        for model_id in selected:
            if model_id not in allowed:
                continue
            context = RequestContext(
                RequestBudget(min(settings.max_cost_per_request_usd, Decimal("0.01")))
            )
            request = LLMRequest(
                model_id=model_id,
                stage="judge",
                max_output_tokens=output_tokens,
                messages=(Message(role="user", content=SMOKE_PROMPT),),
                deadline=monotonic() + min(15, settings.request_deadline_s),
                context=context,
            )
            result = models[model_id]
            try:
                _, response = await gateway.generate_json_with_response(
                    request,
                    SmokeResult,
                    optimization=True,
                )
            except GatewayError as error:
                result.update(
                    availability="probe_failed",
                    error_type=error.code,
                    schema_valid=False,
                    provider_hint=error.provider_hint,
                    retry_after_s=error.retry_after,
                )
            else:
                result.update(
                    availability="verified",
                    schema_valid=True,
                    actual_provider_model=response.actual_provider_model,
                )
            if context.attempts:
                attempt = context.attempts[-1]
                result.update(
                    http_status=attempt.provider_status,
                    input_tokens=attempt.input_tokens,
                    output_tokens=attempt.output_tokens,
                    latency_ms=attempt.latency_ms,
                    usage_status=attempt.usage_status,
                    priced_route="zero_price_catalog",
                    accounted_notional_usd=(
                        str(attempt.confirmed_cost + attempt.uncertain_cost)
                        if attempt.notional_pricing
                        else None
                    ),
                    uncertain_cost_usd=str(attempt.uncertain_cost),
                    billed_cost_usd=attempt.actual_charge_usd,
                )
    report["attempt_count"] = sum("priced_route" in row for row in models.values())
    report["max_output_tokens"] = output_tokens
    return report
