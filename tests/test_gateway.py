import asyncio
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from time import monotonic

import httpx
import pytest
from pydantic import ValidationError

from planner.config import ModelLimits, ModelRegistry, TokenPrice, load_model_registry
from planner.gateway import LLMRequest, Message, ModelGateway, RequestContext
from planner.gateway.accounting import (
    InMemoryBudgetStore,
    InMemoryRateLimiter,
    RequestBudget,
    reserve_cost,
    token_cost,
)
from planner.gateway.adapters import response_error, retry_after
from planner.gateway.contracts import BudgetExceeded, GatewayError
from planner.gateway.probe import verify_live_catalog
from planner.gateway.provider_fixture import GEMINI_BASE, PROBE_OUTPUT_CAP, fixture_messages
from planner.gateway.routing import PipelineConfig, load_pipeline, resolve_registry
from planner.gateway.service import (
    OPENROUTER_BASE,
    SMOKE_OUTPUT_CAP,
    SMOKE_PROMPT,
    SmokeResult,
    validate_json,
)

ENV = {"MODEL_KEY_ARBITRARY": "mock-secret-auth-token", "EXTRA_HEADER_KEY": "mock-header-token"}


def model(model_id="main", *, api="openai", price="1", **changes):
    entry = {
        "id": model_id,
        "api": api,
        "base_url": "https://test.invalid/v1",
        "api_key_env": "MODEL_KEY_ARBITRARY",
        "model": model_id + "-provider",
        "price_per_million_tokens": {"input": price, "output": price},
        "limits": {"requests_per_minute": 10, "tokens_per_minute": 10000},
        "context_window": 8192,
    }
    return {**entry, **changes}


def registry(*entries, environ=ENV):
    return resolve_registry(ModelRegistry.model_validate({"models": entries}), environ)


def request(model_id="main", *, cap=64, budget="1", deadline=None, stage="planner"):
    return LLMRequest(
        model_id=model_id,
        stage=stage,
        temperature=0.4,
        max_output_tokens=cap,
        deadline=monotonic() + 10 if deadline is None else deadline,
        messages=(
            Message(role="system", content="Instruction"),
            Message(role="user", content="Hello"),
        ),
        context=RequestContext(RequestBudget(Decimal(budget))),
    )


def success(text='{"status":"ok","value":42}', *, usage=None):
    data = {
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "model": "returned-model",
    }
    data["usage"] = {"prompt_tokens": 21, "completion_tokens": 8} if usage is None else usage
    return httpx.Response(200, json=data)


@pytest.mark.asyncio
async def test_operator_approved_model_accepts_configured_endpoint_with_bounded_retry():
    calls = []

    def reply(wire):
        calls.append(wire)
        return httpx.Response(503) if len(calls) == 1 else success()

    async with ModelGateway(
        registry(model()),
        InMemoryBudgetStore(Decimal(1)),
        InMemoryRateLimiter(),
        configured_live_models=frozenset({"main"}),
    ) as client:
        await client._client.aclose()
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        result = await client.generate_json(request(), SmokeResult)
        assert result.value == 42 and len(calls) == 2


@pytest.mark.asyncio
async def test_configured_connect_timeout_is_used_for_provider_dispatch():
    observed = []

    def reply(wire):
        observed.append(wire.extensions["timeout"]["connect"])
        return success()

    async with ModelGateway(
        registry(model()),
        InMemoryBudgetStore(Decimal(1)),
        InMemoryRateLimiter(),
        transport=httpx.MockTransport(reply),
        connect_timeout_s=15,
    ) as client:
        await client.generate_json(request(deadline=monotonic() + 30), SmokeResult)
    assert observed == [15]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("configured", "remaining", "expected"), [(True, 200, 120), (True, 8, 8), (False, 200, 20)]
)
async def test_model_timeout_extends_serving_only_and_respects_request_deadline(
    configured, remaining, expected
):
    observed = []
    now = monotonic()

    def reply(wire):
        observed.append(wire.extensions["timeout"]["read"])
        return success()

    async with ModelGateway(
        registry(model(attempt_timeout_s=120)),
        InMemoryBudgetStore(Decimal(1)),
        InMemoryRateLimiter(),
        transport=httpx.MockTransport(reply),
        configured_live_models=frozenset({"main"}) if configured else frozenset(),
        clock=lambda: now,
    ) as client:
        await client.generate_json(request(deadline=now + remaining), SmokeResult)
    assert observed == [expected]


def test_runtime_requires_explicit_processing_and_billing_approval(monkeypatch):
    from planner.config import Settings
    from planner.runtime import approved_live_registry

    monkeypatch.setenv("MODEL_KEY_ARBITRARY", ENV["MODEL_KEY_ARBITRARY"])
    configured = ModelRegistry.model_validate({"models": [model()]})
    with pytest.raises(ValueError, match="Set LIVE_PROCESSING_APPROVED=true"):
        approved_live_registry(Settings(), configured)
    with pytest.raises(ValueError, match="billing approval"):
        approved_live_registry(Settings(live_processing_approved=True), configured)
    assert (
        "main"
        in approved_live_registry(
            Settings(live_processing_approved=True, live_billing_approved=True), configured
        ).models
    )


def test_startup_lists_missing_credential_names(monkeypatch, tmp_path):
    from planner.config import Settings
    from planner.runtime import approved_live_registry, build_live_runtime

    key_names = ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GROQ_API_KEY")
    for name in key_names:
        monkeypatch.delenv(name, raising=False)
    settings = Settings(
        live_processing_approved=True,
        model_registry_path=Path("config/models.yaml"),
        model_pipeline_path=Path("config/pipeline.yaml"),
    )
    models = load_model_registry(settings.model_registry_path)
    with pytest.raises(ValueError, match=r"Set these environment variables: (.+)\.") as error:
        approved_live_registry(settings, models)
    assert str(error.value).endswith(", ".join(sorted(key_names)) + ".")

    secret = "fixture-credential-must-not-appear"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    settings = settings.model_copy(update={"model_selected_path": tmp_path / "no-selection.yaml"})
    with pytest.raises(ValueError, match="unavailable for judge") as error:
        build_live_runtime(settings, None, InMemoryBudgetStore(Decimal(1)), InMemoryRateLimiter())
    assert str(error.value).endswith("Set these environment variables: GROQ_API_KEY.")
    assert secret not in str(error.value)


def test_evaluation_permission_error_names_the_setting():
    from planner.config import Settings
    from planner.runtime import require_judge_permission

    pipeline = PipelineConfig.model_validate(
        {
            "stages": dict.fromkeys(
                ("analyzer", "planner", "verifier", "judge"),
                {"model": "main", "max_output_tokens": 64},
            )
        }
    )
    with pytest.raises(ValueError, match="Set LIVE_EVALUATION_APPROVED=true"):
        require_judge_permission(Settings(), registry(model()), pipeline)


@pytest.mark.parametrize(
    ("text", "finish", "expected_error"),
    [
        (" ", "stop", "empty_response"),
        (None, "length", "output_exhausted"),
        ('{"status":', "length", "output_exhausted"),
    ],
)
@pytest.mark.asyncio
async def test_empty_and_exhausted_output_get_one_bounded_retry(text, finish, expected_error):
    seen = []

    def handler(wire):
        seen.append(json.loads(wire.content)["max_tokens"])
        if len(seen) == 1:
            payload = success(text).json()
            payload["choices"][0]["finish_reason"] = finish
            return httpx.Response(200, json=payload)
        return success()

    attempt = request(cap=256)
    async with gateway(handler) as client:
        result = await client.generate_json(attempt, SmokeResult)
    assert result.value == 42 and seen == [256, 256]
    assert [
        (row.outcome, row.error_type, row.input_tokens) for row in attempt.context.attempts
    ] == [
        ("invalid_output", expected_error, 21),
        ("success", None, 21),
    ]


@pytest.mark.asyncio
async def test_empty_output_falls_back_with_each_models_output_limit():
    seen = []

    def handler(wire):
        body = json.loads(wire.content)
        seen.append((body["model"], body["max_tokens"]))
        return success(None) if body["model"] == "main-provider" else success()

    attempt = request(cap=384)
    async with gateway(
        handler,
        model("main", max_output_tokens=64),
        model("fallback", max_output_tokens=384),
    ) as client:
        _, response = await client.generate_json_with_response(
            attempt, SmokeResult, fallback=("fallback",)
        )
    assert seen == [("main-provider", 64), ("main-provider", 64), ("fallback-provider", 384)]
    assert response.model_id == "fallback"


def gateway(handler, *entries, **kwargs):
    return ModelGateway(
        registry(*(entries or (model(),))),
        kwargs.pop("budgets", InMemoryBudgetStore(Decimal("1"))),
        kwargs.pop("limiter", InMemoryRateLimiter()),
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_queue_wait_above_configured_limit_rejects_before_dispatch_and_reservation():
    class BusyLimiter(InMemoryRateLimiter):
        async def acquire(self, group, limits, tokens):
            raise GatewayError("rate_limited", retry_after=48)

    def unexpected(_request):
        pytest.fail("A quota-rejected request reached the provider")

    budgets = InMemoryBudgetStore(Decimal(1))
    attempt = request()
    async with gateway(
        unexpected, budgets=budgets, limiter=BusyLimiter(), max_rate_queue_wait_s=10
    ) as client:
        with pytest.raises(GatewayError) as rejected:
            await client.generate(attempt)
    assert rejected.value.code == "rate_limited" and rejected.value.retry_after == 48
    assert rejected.value.provider_hint == "queue_wait_limit"
    assert not attempt.context.attempts
    assert (await budgets.snapshot()).used == 0
    assert (await budgets.snapshot(attempt.context.budget)).used == 0


@pytest.mark.parametrize(
    "fields",
    [
        {"price_per_million_tokens": {"input": "Infinity", "output": "1"}},
        {"price_per_million_tokens": {"input": "-1", "output": "1"}},
        {"limits": {"requests_per_minute": 0, "tokens_per_minute": 10}},
        {"extra_body": {"model": "injected"}},
        {"extra_body": {"max_completion_tokens": 999}},
        {"extra_body": {"options": {"invalid": float("nan")}}},
        {"extra_headers": {"Authorization": "${EXTRA_HEADER_KEY}"}},
        {"extra_headers": {"X-Custom": "literal-secret"}},
        {"base_url": "https://${HOST}/v1"},
        {"base_url": "https://user:password@test.invalid/v1"},
        {"base_url": "https://test.invalid/v1?secret=private"},
        {"api": "anthropic", "max_tokens_param": "max_completion_tokens"},
    ],
)
def test_invalid_model_configuration(fields) -> None:
    with pytest.raises(ValidationError):
        ModelRegistry.model_validate({"models": [model(**fields)]})


def test_environment_references_and_lowest_shared_limits(caplog) -> None:
    snapshot = registry(
        model(
            "first",
            base_url="https://test.invalid/accounts/${ACCOUNT_NAME}/ai/v1",
            shared_quota_group="private-group",
            extra_headers={"X-Workspace": "${EXTRA_HEADER_KEY}"},
        ),
        model(
            "second",
            api_key_env="ALIAS_KEY",
            limits={"requests_per_minute": 2, "tokens_per_minute": 500, "requests_per_day": 4},
        ),
        model("missing", api_key_env="UNSET_TEST_KEY"),
        environ={**ENV, "ACCOUNT_NAME": "account-one", "ALIAS_KEY": ENV["MODEL_KEY_ARBITRARY"]},
    )
    assert snapshot.models["first"].base_url == "https://test.invalid/accounts/account-one/ai/v1"
    first, second = snapshot.models["first"], snapshot.models["second"]
    assert first.quota_group == second.quota_group
    assert first.limits.tokens_per_minute == 500 and first.limits.requests_per_day == 4
    assert snapshot.availability["missing"] == "missing_or_invalid_environment"
    assert all(value not in caplog.text + repr(first) for value in ENV.values())


def test_model_quota_preserves_independent_limits_on_one_credential():
    lite = model(
        "lite",
        model="provider-lite",
        quota_scope="model",
        limits={
            "requests_per_minute": 1,
            "tokens_per_minute": 20_000,
            "requests_per_day": 50,
        },
    )
    flash = model(
        "flash",
        model="provider-flash",
        quota_scope="model",
        limits={
            "requests_per_minute": 5,
            "tokens_per_minute": 250_000,
            "requests_per_day": 20,
        },
    )
    snapshot = registry(lite, flash, lite | {"id": "another-lite-route"}).models
    assert snapshot["lite"].quota_group != snapshot["flash"].quota_group
    assert snapshot["lite"].quota_group == snapshot["another-lite-route"].quota_group
    assert snapshot["lite"].limits.requests_per_day == 50
    assert snapshot["flash"].limits.requests_per_minute == 5


@pytest.mark.asyncio
async def test_adapters_and_configuration_switching() -> None:
    def provider(wire):
        body = json.loads(wire.content)
        if wire.url.path.endswith("/chat/completions"):
            assert wire.headers["Authorization"] == "Bearer " + ENV["MODEL_KEY_ARBITRARY"]
            assert wire.headers["X-Workspace"] == ENV["EXTRA_HEADER_KEY"]
            assert body["messages"][0] == {"role": "system", "content": "Instruction"}
            assert body["max_completion_tokens"] == 20
            assert body["reasoning"] == {"enabled": False}
            assert "temperature" not in body
            return success()
        assert wire.url.path == "/v1/messages"
        assert wire.headers["x-api-key"] == ENV["MODEL_KEY_ARBITRARY"]
        assert wire.headers["anthropic-version"] == "2023-06-01"
        assert body["system"] == "Instruction"
        assert body["messages"] == [{"role": "user", "content": "Hello"}]
        assert body["max_tokens"] == 64 and body["temperature"] == 0.4
        return httpx.Response(
            200,
            json={
                "model": "example-claude",
                "stop_reason": "end_turn",
                "content": [
                    {"type": "thinking", "thinking": "ignore"},
                    {"type": "text", "text": "hello"},
                    {"type": "text", "text": "world"},
                ],
                "usage": {"input_tokens": 12, "output_tokens": 5, "cache_read_input_tokens": 3},
            },
        )

    async with gateway(
        provider,
        model(
            max_tokens_param="max_completion_tokens",
            max_output_tokens=20,
            supports_temperature=False,
            extra_headers={"X-Workspace": "${EXTRA_HEADER_KEY}"},
            extra_body={"reasoning": {"enabled": False}},
        ),
        model("claude", api="anthropic"),
    ) as client:
        first = await client.generate(request(), optimization=True)
        other = await client.generate(request("claude"), optimization=True)
    assert first.requested_model_id == first.model_id == "main"
    assert first.input_tokens == 21 and first.output_tokens == 8
    assert (other.text, other.input_tokens, other.output_tokens) == ("hello\nworld", 15, 5)
    assert other.actual_provider_model == "example-claude"


def test_bounded_strict_json() -> None:
    assert validate_json('```json\n{"status":"ok","value":42}\n```', SmokeResult).value == 42
    for raw in (
        'prefix {"status":"ok","value":42}',
        '{"value":42,"value":7}',
        '{"value":NaN}',
        "x" * 65537,
    ):
        with pytest.raises(GatewayError) as exc:
            validate_json(raw, SmokeResult)
        assert exc.value.code == "invalid_json"
    with pytest.raises(GatewayError) as exc:
        validate_json('{"status":"ok","value":"42"}', SmokeResult)
    assert exc.value.code == "schema_validation"


@pytest.mark.asyncio
async def test_one_schema_reask_and_accounting() -> None:
    calls = []

    def handler(wire):
        body = json.loads(wire.content)
        calls.append(body)
        return success(
            '{"status":"ok","value":"wrong"}'
            if len(calls) == 1
            else '```json\n{"status":"ok","value":42}\n```'
        )

    attempt = request()
    async with gateway(handler, model(notional_pricing=True)) as client:
        result = await client.generate_json(attempt, SmokeResult)
    assert result.value == 42 and len(calls) == 2
    assert calls[1]["messages"][-1]["role"] == "user"
    assert [row.error_type for row in attempt.context.attempts] == ["schema_validation", None]
    usage = attempt.context.usage()
    assert (usage.known_input_tokens, usage.known_output_tokens) == (42, 16)
    assert usage.confirmed_cost == usage.confirmed_notional_cost == Decimal("0.000058")
    assert usage.actual_charge_usd is None


@pytest.mark.asyncio
async def test_persistent_schema_failure_falls_back_without_a_second_reask() -> None:
    calls = []

    def handler(wire):
        calls.append(json.loads(wire.content)["model"])
        return success("invalid")

    attempt = request()
    async with gateway(handler, model(), model("backup"), retries_per_model=0) as client:
        with pytest.raises(GatewayError, match="JSON"):
            await client.generate_json(attempt, SmokeResult, fallback=("backup",))
    assert calls == ["main-provider", "main-provider", "backup-provider"]
    assert len(attempt.context.attempts) == 3


def test_cost_and_reservation_arithmetic() -> None:
    prices = TokenPrice(input=Decimal("0.15"), output=Decimal("0.60"))
    assert token_cost(prices, 1000, 250) == Decimal("0.0003")
    assert token_cost(prices, 1, 1) == Decimal("0.00000075")
    assert reserve_cost(prices, 1, 1) == Decimal("0.000001")


@pytest.mark.asyncio
async def test_missing_usage_spends_the_reservation_as_uncertain() -> None:
    budgets = InMemoryBudgetStore(Decimal(1))
    attempt = request()
    async with gateway(lambda _: success(usage={}), budgets=budgets) as client:
        response = await client.generate(attempt)
    row = attempt.context.attempts[0]
    assert response.input_tokens is None and response.usage_status == "unknown"
    assert row.uncertain_cost == row.reserved_cost > 0
    assert (await budgets.snapshot()).reserved == 0
    assert (await budgets.snapshot()).uncertain == row.reserved_cost


@pytest.mark.asyncio
async def test_reported_estimate_violation_fails_closed() -> None:
    attempt = request(cap=10)
    async with gateway(
        lambda _: success(usage={"prompt_tokens": 10, "completion_tokens": 11})
    ) as client:
        with pytest.raises(GatewayError) as exc:
            await client.generate(attempt)
        assert exc.value.code == "estimation_violation"
        with pytest.raises(GatewayError) as disabled:
            await client.generate(request())
        assert disabled.value.code == "missing_model"
    row = attempt.context.attempts[0]
    assert row.usage_status == "estimation_violation" and row.output_tokens == 11
    assert row.confirmed_cost == Decimal("0.000021")


@pytest.mark.asyncio
async def test_budget_rejection_releases_undispatched_quota() -> None:
    calls = 0

    def handler(_):
        nonlocal calls
        calls += 1
        return success()

    small = request(budget="0")
    entry = model(limits={"requests_per_minute": 1, "tokens_per_minute": 10000})
    async with gateway(handler, entry) as client:
        with pytest.raises(BudgetExceeded):
            await client.generate(small)
        assert calls == 0 and not small.context.attempts
        await client.generate(request())
        with pytest.raises(GatewayError) as err:
            await client.generate(request())
        assert err.value.code == "rate_limited"
    assert calls == 1


@pytest.mark.asyncio
async def test_atomic_in_process_budget_reservations() -> None:
    store = InMemoryBudgetStore(Decimal("0.10"))
    budgets = [RequestBudget(Decimal(1)) for _ in range(12)]
    attempts = await asyncio.gather(
        *(store.reserve(budget, Decimal("0.03")) for budget in budgets),
        return_exceptions=True,
    )
    accepted = [row for row in attempts if not isinstance(row, BaseException)]
    assert len(accepted) == 3 and (await store.snapshot()).reserved == Decimal("0.09")
    await store.reconcile(accepted[0], confirmed=Decimal("0.02"), uncertain=Decimal("0.01"))
    await store.reconcile(accepted[0], confirmed=Decimal("0.02"), uncertain=Decimal("0.01"))
    totals = await store.snapshot()
    assert (totals.confirmed, totals.uncertain, totals.reserved) == tuple(
        map(Decimal, ("0.02", "0.01", "0.06"))
    )


@pytest.mark.asyncio
async def test_rolling_quota_admission_and_reconciliation() -> None:
    now = 100.0
    limiter = InMemoryRateLimiter(clock=lambda: now)
    limits = ModelLimits(requests_per_minute=2, tokens_per_minute=100, requests_per_day=3)
    first = await limiter.acquire("shared", limits, 80)
    with pytest.raises(GatewayError):
        await limiter.acquire("shared", limits, 30)
    await limiter.reconcile(first, dispatched=True, tokens=30)
    await limiter.acquire("shared", limits, 30)
    with pytest.raises(GatewayError):
        await limiter.acquire("shared", limits, 1)
    now += 60
    await limiter.acquire("shared", limits, 30)
    with pytest.raises(GatewayError):
        await limiter.acquire("shared", limits, 1)
    now += 86400
    assert await limiter.acquire("shared", limits, 100)


@pytest.mark.parametrize("outcome", ["timeout", "cancelled", "connection_error"])
@pytest.mark.asyncio
async def test_ambiguous_attempts_reconcile_once(outcome) -> None:
    entered = asyncio.Event()
    budgets = InMemoryBudgetStore(Decimal(1))

    async def handler(wire):
        entered.set()
        if outcome == "connection_error":
            raise httpx.ConnectError("potential secret in transport error", request=wire)
        await asyncio.Event().wait()

    attempt = request()
    async with gateway(
        handler, budgets=budgets, retries_per_model=0, attempt_timeout_s=0.02
    ) as client:
        if outcome == "cancelled":
            task = asyncio.create_task(client.generate(attempt))
            await entered.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            with pytest.raises(GatewayError) as err:
                await client.generate(attempt)
            assert err.value.code == outcome
    (row,) = attempt.context.attempts
    assert row.uncertain_cost == row.reserved_cost > 0
    assert (await budgets.snapshot()).reserved == 0
    assert (await budgets.snapshot()).uncertain == row.uncertain_cost


@pytest.mark.asyncio
async def test_cancellation_during_successful_reconciliation_preserves_usage() -> None:
    entered = asyncio.Event()
    proceed = asyncio.Event()

    class SlowBudget(InMemoryBudgetStore):
        async def reconcile(self, reservation, *, confirmed, uncertain):
            entered.set()
            await proceed.wait()
            await super().reconcile(reservation, confirmed=confirmed, uncertain=uncertain)

    budgets = SlowBudget(Decimal(1))
    attempt = request()
    async with gateway(lambda _: success(), budgets=budgets) as client:
        task = asyncio.create_task(client.generate(attempt))
        await entered.wait()
        task.cancel()
        proceed.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    (row,) = attempt.context.attempts
    assert row.confirmed_cost == Decimal("0.000029")
    assert (await budgets.snapshot()).reserved == 0


@pytest.mark.asyncio
async def test_retry_after_and_explicit_retry_bound() -> None:
    calls = []
    sleeps = []
    now = monotonic()

    def current_time():
        return now

    async def sleep(seconds):
        nonlocal now
        now += seconds
        sleeps.append(seconds)

    def handler(wire):
        calls.append(wire)
        return [
            httpx.Response(
                429, headers={"Retry-After": "2.5"}, json={"error": {"message": "quota"}}
            ),
            httpx.Response(503, json={"error": {"message": "temporary"}}),
            success(),
        ][len(calls) - 1]

    attempt = request(deadline=now + 10)
    async with gateway(
        handler, retries_per_model=2, sleep=sleep, clock=current_time, jitter=lambda _a, _b: 0
    ) as client:
        response = await client.generate(attempt)
    assert response.model_id == "main"
    assert sleeps == [2.5, 0.2]
    assert [row.error_type for row in attempt.context.attempts] == [
        "rate_limited",
        "provider_error",
        None,
    ]
    assert attempt.context.attempts[0].uncertain_cost == 0
    assert attempt.context.attempts[1].uncertain_cost > 0
    date = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
    assert retry_after("Thu, 10 Dec 2026 14:00:05 GMT", date) == 5
    assert retry_after("NaN") is None


@pytest.mark.asyncio
async def test_serving_planner_retries_before_fallback_and_preserves_controlled_evaluation():
    calls, delays = [], []
    now = monotonic()

    async def sleep(seconds):
        nonlocal now
        delays.append(seconds)
        now += seconds

    def handler(wire):
        name = json.loads(wire.content)["model"]
        calls.append(name)
        if name != "main-provider":
            return success()
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"})
        return httpx.Response(503)

    async with gateway(
        handler,
        model(quota_scope="model", planner_retries=2),
        model("backup", quota_scope="model"),
        configured_live_models=frozenset({"main", "backup"}),
        retries_per_model=0,
        clock=lambda: now,
        sleep=sleep,
        jitter=lambda _a, _b: 0,
    ) as client:
        result = await client.generate(request(deadline=now + 15), fallback=("backup",))
        assert result.model_id == "backup"
        assert calls == ["main-provider"] * 3 + ["backup-provider"]
        assert delays == [1.5, 2]
        calls.clear()
        with pytest.raises(GatewayError, match="quota"):
            await client.generate(
                request(deadline=now + 15), optimization=True, fallback=("backup",)
            )
        assert calls == ["main-provider"]


@pytest.mark.asyncio
async def test_fallback_cost_order_and_optimization_disables_fallback() -> None:
    calls = []

    def handler(wire):
        called = json.loads(wire.content)["model"]
        calls.append(called)
        return success() if called == "expensive-provider" else httpx.Response(503)

    entries = (
        model(),
        model("cheap", price=".5"),
        model("near", price="1.1"),
        model("expensive", price="3"),
    )
    async with gateway(handler, *entries, retries_per_model=0) as client:
        attempt = request()
        response = await client.generate(attempt)
        assert response.requested_model_id == "main" and response.model_id == "expensive"
        assert calls == ["main-provider", "near-provider", "expensive-provider"]
        assert attempt.context.usage().uncertain_cost > 0
        calls.clear()
        with pytest.raises(GatewayError) as error:
            await client.generate(request(), optimization=True, fallback=("expensive",))
        assert error.value.code == "provider_error"
        assert calls == ["main-provider"]


@pytest.mark.asyncio
async def test_definitive_global_exhaustion_never_dispatches_or_falls_back() -> None:
    calls = []

    def handler(wire):
        calls.append(wire)
        return success()

    budgets = InMemoryBudgetStore(Decimal(0))
    async with gateway(handler, model(), model("free", price="0"), budgets=budgets) as client:
        with pytest.raises(BudgetExceeded) as blocked:
            await client.generate(request(), fallback=("free",))
    assert blocked.value.global_exhausted and not calls


@pytest.mark.asyncio
async def test_retry_after_beyond_deadline_skips_another_call() -> None:
    calls = []

    def handler(wire):
        calls.append(wire)
        return httpx.Response(429, headers={"Retry-After": "120"})

    async with gateway(handler, model(), model("backup")) as client:
        with pytest.raises(GatewayError) as error:
            await client.generate(request(), fallback=("backup",))
        assert error.value.code == "rate_limited"
        assert len(calls) == 1
        with pytest.raises(GatewayError) as expired:
            await client.generate(request(deadline=monotonic() - 1))
        assert expired.value.code == "deadline_exceeded" and len(calls) == 1


@pytest.mark.parametrize(
    ("status", "kind", "message"),
    [
        (401, "authentication", "denied"),
        (403, "authentication", "permissions"),
        (404, "missing_model", "not found"),
        (400, "context_length", "maximum context length reached"),
    ],
)
@pytest.mark.asyncio
async def test_sanitized_errors_and_auth_disable(status, kind, message, caplog) -> None:
    calls = 0

    def handler(_):
        nonlocal calls
        calls += 1
        return httpx.Response(
            status, json={"error": {"message": message + ENV["MODEL_KEY_ARBITRARY"]}}
        )

    async with gateway(handler) as client:
        with caplog.at_level(logging.WARNING), pytest.raises(GatewayError) as error:
            await client.generate(request())
        assert error.value.code == kind
        assert error.value.provider_status == status
        assert ENV["MODEL_KEY_ARBITRARY"] not in caplog.text + str(error.value) + repr(
            error.value.as_api_error()
        )
        if kind == "authentication":
            with pytest.raises(GatewayError) as disabled:
                await client.generate(request())
            assert disabled.value.code == "missing_model" and calls == 1


@pytest.mark.asyncio
async def test_context_and_live_data_gate_reject_before_dispatch() -> None:
    calls = []
    async with gateway(
        lambda wire: calls.append(wire) or success(), model(context_window=100)
    ) as client:
        with pytest.raises(GatewayError) as error:
            await client.generate(request())
        assert error.value.code == "context_length" and not calls
    async with ModelGateway(
        registry(model()), InMemoryBudgetStore(Decimal(1)), InMemoryRateLimiter()
    ) as client:
        with pytest.raises(GatewayError) as error:
            await client.generate(request())
        assert error.value.code == "invalid_request"


@pytest.mark.asyncio
async def test_probe_verifies_free_account_and_catalog_before_authorizing() -> None:
    safe_route = model(
        model="x/y:free",
        base_url=OPENROUTER_BASE,
        extra_body={
            "provider": {
                "allow_fallbacks": False,
                "max_price": {"prompt": 0, "completion": 0, "request": 0},
            }
        },
    )
    resolved = registry(safe_route).models["main"]
    paths = []

    def handler(wire):
        paths.append((wire.method, wire.url.path))
        if wire.url.path.endswith("/key"):
            return httpx.Response(200, json={"data": {"is_free_tier": True}})
        return httpx.Response(
            200, json={"data": [{"id": "x/y:free", "pricing": {"prompt": "0", "completion": "0"}}]}
        )

    allowed, rejected = await verify_live_catalog(
        [resolved], transport=httpx.MockTransport(handler)
    )
    assert allowed == {"main"} and not rejected
    assert paths == [("GET", "/api/v1/key"), ("GET", "/api/v1/models")]
    allowed, rejected = await verify_live_catalog(
        [resolved],
        transport=httpx.MockTransport(lambda _: httpx.Response(401)),
    )
    assert not allowed and rejected["main"]["http_status"] == 401
    async with ModelGateway(
        registry(safe_route),
        InMemoryBudgetStore(Decimal(1)),
        InMemoryRateLimiter(),
        verified_live_models=frozenset({"main"}),
    ) as client:
        for content, cap in (
            (SMOKE_PROMPT + "private", SMOKE_OUTPUT_CAP),
            (SMOKE_PROMPT, SMOKE_OUTPUT_CAP + 1),
        ):
            attempted = request(cap=cap).model_copy(
                update={
                    "messages": (Message(role="user", content=content),),
                }
            )
            with pytest.raises(GatewayError) as blocked:
                await client.generate_json(attempted, SmokeResult)
            assert blocked.value.code == "invalid_request" and not attempted.context.attempts


@pytest.mark.asyncio
async def test_scoped_live_planner_requires_privacy_and_dispatches_only_approved_input():
    provider = {
        "allow_fallbacks": False,
        "max_price": {"prompt": 0, "completion": 0, "request": 0},
        "only": ["example"],
        "zdr": True,
        "data_collection": "deny",
    }
    approved = request(stage="planner")
    for privacy in (False, True):
        routing = provider if privacy else {k: v for k, v in provider.items() if k != "zdr"}
        entry = model(model="x/y:free", base_url=OPENROUTER_BASE, extra_body={"provider": routing})
        async with ModelGateway(
            registry(entry),
            InMemoryBudgetStore(Decimal(1)),
            InMemoryRateLimiter(),
            verified_live_models=frozenset({"main"}),
            live_smoke_scope=lambda req: req is approved,
        ) as gateway_client:
            calls = []

            def handler(wire):
                calls.append(json.loads(wire.content)["provider"])
                return success()

            await gateway_client._client.aclose()
            gateway_client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            calls_to_make = [approved.model_copy()]
            if not privacy:
                calls_to_make.append(approved)
            for call in calls_to_make:
                with pytest.raises(GatewayError) as denied:
                    await gateway_client.generate_json(call, SmokeResult)
                assert denied.value.code == "invalid_request"
            if privacy:
                assert (await gateway_client.generate_json(approved, SmokeResult)).value == 42
                assert calls == [provider]
            else:
                assert not calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("endpoint", "provider_model", "requires_explicit_fixture"),
    [
        (GEMINI_BASE, "gemma-4-26b-a4b-it", False),
        ("https://api.groq.com/openai/v1", "qwen/qwen3.8-27b", True),
        (
            f"https://api.cloudflare.com/client/v4/accounts/{'a' * 32}/ai/v1",
            "@cf/meta/llama-3.1-8b-instruct-fp8-fast",
            True,
        ),
    ],
)
async def test_direct_zero_price_probe_only_accepts_fixed_analyzer_fixture(
    endpoint, provider_model, requires_explicit_fixture
):
    from planner.analyzer import ScenarioAnalysis

    approved = request(stage="analyzer", cap=PROBE_OUTPUT_CAP).model_copy(
        update={"messages": fixture_messages()}
    )
    calls = []

    def handler(wire):
        calls.append(str(wire.url))
        return success(
            '{"elements":[{"id":"e1","concern":"Kit returns","queries":["kit returns"]}]}'
        )

    entry = model(base_url=endpoint, model=provider_model, price="0")
    async with ModelGateway(
        registry(entry),
        InMemoryBudgetStore(Decimal(0)),
        InMemoryRateLimiter(),
        verified_live_models=frozenset({"main"}),
        verified_direct_fixtures=frozenset({"main"}) if requires_explicit_fixture else frozenset(),
    ) as client:
        await client._client.aclose()
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        for variant in (
            {"messages": (Message(role="user", content="other data"),)},
            {"max_output_tokens": PROBE_OUTPUT_CAP + 1},
        ):
            with pytest.raises(GatewayError) as blocked:
                await client.generate_json(approved.model_copy(update=variant), ScenarioAnalysis)
            assert blocked.value.code == "invalid_request"
        assert not calls
        assert (await client.generate_json(approved, ScenarioAnalysis)).elements[0].id == "e1"
        if requires_explicit_fixture:
            client._verified_direct_fixtures = frozenset()
            with pytest.raises(GatewayError) as blocked:
                await client.generate_json(approved, ScenarioAnalysis)
            assert blocked.value.code == "invalid_request"
    assert calls == [f"{endpoint}/chat/completions"]


@pytest.mark.parametrize(
    ("model_id", "host", "path"),
    [
        ("groq-qwen38", "api.groq.com", "/openai/v1/chat/completions"),
        ("mistral-small-2603", "api.mistral.ai", "/v1/chat/completions"),
        (
            "cloudflare-llama31-8b",
            "api.cloudflare.com",
            "/client/v4/accounts/mock-account/ai/v1/chat/completions",
        ),
    ],
)
@pytest.mark.asyncio
async def test_pending_provider_registry_entries_with_mock_transport(model_id, host, path):
    from pathlib import Path

    from planner.analyzer import ScenarioAnalysis
    from planner.config import load_model_registry

    config = load_model_registry(Path("config/provider-probes.yaml"))
    entry = next(item for item in config.models if item.id == model_id)
    assert not entry.enabled
    runtime = resolve_registry(
        ModelRegistry(models=[entry.model_copy(update={"enabled": True})]),
        {entry.api_key_env: "mock-only-key", "CLOUDFLARE_ACCOUNT_ID": "mock-account"},
    )

    def handler(wire):
        assert wire.url.host == host and wire.url.path == path
        assert json.loads(wire.content)["model"] == entry.model
        return success(
            '{"elements":[{"id":"e1","concern":"Kit returns","queries":["kit returns"]}]}'
        )

    async with ModelGateway(
        runtime,
        InMemoryBudgetStore(Decimal(1)),
        InMemoryRateLimiter(),
        transport=httpx.MockTransport(handler),
    ) as client:
        probe = request(model_id, stage="analyzer", cap=100).model_copy(
            update={"messages": fixture_messages()}
        )
        result = await client.generate_json(probe, ScenarioAnalysis)
        assert result.elements[0].id == "e1"


def test_pipeline_switch_selection_and_skip(tmp_path) -> None:
    path = tmp_path / "pipeline.yaml"
    selected = tmp_path / "selected.yaml"
    path.write_text(
        "stages:\n"
        "  analyzer: {model: main, max_output_tokens: 400}\n"
        "  planner: {model: main, max_output_tokens: 1800, fallback: [backup]}\n"
        "  verifier: {model: backup, max_output_tokens: 600}\n"
        "  judge: {model: judge, max_output_tokens: 600}\n",
        encoding="utf-8",
    )
    selected.write_text("stages: {planner: backup, analyzer: null}\n", encoding="utf-8")
    definitions = ModelRegistry.model_validate(
        {"models": [model(), model("backup"), model("judge")]}
    )
    pipeline = load_pipeline(path, definitions, selected_path=selected)
    assert pipeline.route("analyzer").skip
    assert pipeline.route("planner").model == pipeline.route("repair").model == "backup"
    assert pipeline.route("planner").fallback == ()
    assert pipeline.route("judge").model == "judge"
    selected.write_text("stages: {planner: missing}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid or disabled"):
        load_pipeline(path, definitions, selected_path=selected)
    selected.write_text("stages: {judge: backup}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="fixed judge"):
        load_pipeline(path, definitions, selected_path=selected)


def test_serving_selection_has_explicit_alternates_and_preserves_the_fixed_judge():
    config = Path("config")
    pipeline = load_pipeline(
        config / "pipeline.yaml",
        load_model_registry(config / "models.yaml"),
        selected_path=config / "selected.yaml",
    )
    assert pipeline.route("planner").model == "gemini-rag-planner"
    assert pipeline.route("planner").fallback == ("gemini-rag-lite",)
    assert (
        pipeline.route("analyzer").fallback
        == pipeline.route("verifier").fallback
        == ("gemini-rag-planner",)
    )
    assert pipeline.route("judge").model == "groq-rag-judge"
    assert pipeline.route("judge").fallback == ()


def test_provider_error_metadata_uses_only_sanitized_class_and_retry_info():
    error = response_error(
        httpx.Response(
            429,
            json=[
                {
                    "error": {
                        "status": "RESOURCE_EXHAUSTED",
                        "message": "Per day quota exceeded for sensitive-project-id",
                        "details": [
                            {
                                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                                "retryDelay": "12.5s",
                            }
                        ],
                    }
                }
            ],
        )
    )
    assert error.code == "rate_limited"
    assert error.provider_status == 429
    assert error.provider_error_class == "resource_exhausted"
    assert error.provider_hint == "provider_daily_quota"
    assert error.retry_after == 12.5 and not error.retryable
    error.stage = "planner"
    detail = error.as_api_error()["error"]
    assert detail["stage"] == "planner" and detail["cause"] == "quota"
    assert "sensitive-project-id" not in str(detail)
    assert (
        response_error(httpx.Response(503, json={"error": {"type": "secret"}})).provider_error_class
        == "other_json_error"
    )


@pytest.mark.asyncio
async def test_repair_keeps_the_successful_planner_fallback() -> None:
    calls = []

    def handler(wire):
        model_id = json.loads(wire.content)["model"]
        calls.append(model_id)
        return httpx.Response(503) if model_id == "main-provider" else success()

    pipeline = PipelineConfig.model_validate(
        {
            "stages": {
                "analyzer": {"model": "main", "max_output_tokens": 400},
                "planner": {"model": "main", "max_output_tokens": 1800, "fallback": ["backup"]},
                "verifier": {"model": "main", "max_output_tokens": 600},
                "judge": {"model": "backup", "max_output_tokens": 600},
            }
        }
    )
    attempt = request()
    async with gateway(
        handler, model(), model("backup"), pipeline=pipeline, retries_per_model=0
    ) as client:
        assert (await client.generate(attempt)).model_id == "backup"
        repair = client.request_for(
            "repair",
            attempt.messages,
            attempt.context,
            deadline=attempt.deadline,
        )
        assert repair is not None and repair.model_id == "backup"
        await client.generate(repair)
        with pytest.raises(GatewayError):
            await client.generate(repair.model_copy(update={"model_id": "main"}))
    assert calls == ["main-provider", "backup-provider", "backup-provider"]


@pytest.mark.asyncio
async def test_accounting_failure_blocks_later_calls() -> None:
    calls = []

    class UnavailableBudget(InMemoryBudgetStore):
        async def reconcile(self, reservation, *, confirmed, uncertain):
            raise OSError("accounting service details")

    attempt = request()
    budgets = UnavailableBudget(Decimal(1))
    async with gateway(lambda wire: calls.append(wire) or success(), budgets=budgets) as client:
        for execution in (attempt, request()):
            with pytest.raises(GatewayError) as error:
                await client.generate(execution)
            assert error.value.code == "accounting_unavailable"
            assert "accounting service details" not in str(error.value)
    assert len(calls) == 1
    assert attempt.context.attempts[0].error_type == "accounting_unavailable"
    assert (await budgets.snapshot()).reserved > 0
