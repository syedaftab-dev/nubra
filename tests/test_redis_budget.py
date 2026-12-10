"""Integration checks against Redis, opt in with TEST_REDIS_URL."""

import asyncio
import os
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
import test_api
from fastapi.testclient import TestClient
from redis.asyncio import Redis
from test_gateway import gateway, request, success

from planner.api import create_app
from planner.config import Settings
from planner.gateway.accounting import RequestBudget
from planner.gateway.contracts import BudgetExceeded, GatewayError
from planner.gateway.redis_budget import RedisBudgetStore
from planner.infrastructure import create_redis_client

REDIS_URL = os.getenv("TEST_REDIS_URL")
pytestmark = pytest.mark.skipif(not REDIS_URL, reason="Set TEST_REDIS_URL for real Redis checks")
ZERO = Decimal(0)
clients = test_api.clients


@pytest_asyncio.fixture
async def ledger():
    assert REDIS_URL
    first = Redis.from_url(REDIS_URL, socket_timeout=1, socket_connect_timeout=1)
    second = Redis.from_url(REDIS_URL, socket_timeout=1, socket_connect_timeout=1)
    namespace = f"test:{uuid4().hex}"
    try:
        await first.ping()
        yield first, second, namespace
    finally:
        prefix = f"nubra:budget:{{{namespace}}}"
        quota_keys = [key async for key in first.scan_iter(match=f"nubra:rate:{{{namespace}:*}}:*")]
        if quota_keys:
            await first.delete(*quota_keys)
        await first.delete(
            *(f"{prefix}:{suffix}" for suffix in ("totals", "active", "expiry", "expired"))
        )
        await first.aclose()
        await second.aclose()


@pytest.mark.asyncio
async def test_concurrent_workers_share_one_atomic_cap(ledger):
    first, second, namespace = ledger
    stores = [
        RedisBudgetStore(client, Decimal(1), namespace=namespace) for client in (first, second)
    ]
    results = await asyncio.gather(
        *(stores[i % 2].reserve(RequestBudget(Decimal(1)), Decimal("0.03")) for i in range(40)),
        return_exceptions=True,
    )
    rejections = [row for row in results if isinstance(row, BudgetExceeded)]
    assert len(rejections) == 7
    accepted = [row for row in results if not isinstance(row, BaseException)]
    assert len({row.id for row in accepted}) == 33
    status = await stores[0].status()
    assert (status.confirmed, status.reserved, status.uncertain, status.remaining) == (
        ZERO,
        Decimal("0.99"),
        ZERO,
        Decimal("0.01"),
    )
    print(
        "40 concurrent submissions across two Redis clients: 33 accepted, 7 rejected, $0.99 reserved"
    )


@pytest.mark.asyncio
async def test_request_limit_stays_local_and_decimal_reconciliation_is_idempotent(ledger):
    first, second, namespace = ledger
    a, b = [RedisBudgetStore(client, Decimal(1), namespace=namespace) for client in (first, second)]
    one = RequestBudget(Decimal("0.20"))
    hold = await a.reserve(one, Decimal("0.123456"))
    with pytest.raises(BudgetExceeded) as rejected:
        await b.reserve(one, Decimal("0.08"))
    assert not rejected.value.global_exhausted
    await b.reconcile_usage(
        hold,
        confirmed=Decimal("0.021234"),
        uncertain=ZERO,
        input_tokens=127,
        output_tokens=11,
    )
    await a.reconcile_usage(
        hold,
        confirmed=Decimal("0.12"),
        uncertain=ZERO,
        input_tokens=900,
        output_tokens=900,
    )
    status = await a.status()
    assert (status.confirmed, status.reserved, status.uncertain, status.remaining) == (
        Decimal("0.021234"),
        ZERO,
        ZERO,
        Decimal("0.978766"),
    )
    assert (status.known_input_tokens, status.known_output_tokens) == (127, 11)
    assert one._spend.used == Decimal("0.021234")
    print(
        "Reconciled $0.123456 reserved to $0.021234 confirmed; duplicate added no spend or tokens"
    )


@pytest.mark.asyncio
async def test_redis_time_expiry_never_refunds_and_late_settlement_is_idempotent(ledger):
    first, _, namespace = ledger
    store = RedisBudgetStore(first, Decimal("0.10"), namespace=namespace, reservation_ttl_ms=35)
    seconds, micros = await first.time()
    token = await store.reserve(RequestBudget(Decimal(1)), Decimal("0.10"))
    assert token.expires_at_ms >= seconds * 1000 + micros // 1000 + 35
    async with asyncio.timeout(3):
        while (expired := await store.status()).reserved:
            await asyncio.sleep(0.01)
    assert (expired.uncertain, expired.remaining) == (Decimal("0.10"), ZERO)
    with pytest.raises(BudgetExceeded):
        await store.reserve(RequestBudget(Decimal(1)), Decimal("0.000001"))
    await store.reconcile_usage(
        token,
        confirmed=Decimal("0.03"),
        uncertain=ZERO,
        input_tokens=13,
        output_tokens=None,
    )
    await store.reconcile(token, confirmed=ZERO, uncertain=ZERO)
    status = await store.status()
    assert (status.confirmed, status.uncertain, status.remaining, status.known_input_tokens) == (
        Decimal("0.03"),
        Decimal("0.07"),
        ZERO,
        13,
    )
    print("Expiry: $0.10 uncertain, $0.00 refunded; late usage reclassified $0.03 as confirmed")


@pytest.mark.asyncio
async def test_namespaces_and_cap_mismatch(ledger):
    first, _, namespace = ledger
    other = f"{namespace}:optimizer"
    store = RedisBudgetStore(first, Decimal(1), namespace=namespace)
    try:
        await store.reserve(RequestBudget(Decimal(1)), Decimal(1))
        isolated = RedisBudgetStore(first, Decimal(3), namespace=other)
        assert (await isolated.status()).remaining == Decimal(3)
        with pytest.raises(GatewayError, match="accounting"):
            await RedisBudgetStore(first, Decimal(2), namespace=namespace).status()
        assert (await store.status()).remaining == ZERO
    finally:
        await first.delete(f"nubra:budget:{{{other}}}:totals")


@pytest.mark.asyncio
async def test_budget_rejection_precedes_http_and_redis_refusal_fails_closed(ledger):
    first, _, namespace = ledger
    store = RedisBudgetStore(first, ZERO, namespace=namespace)

    def transport(_: httpx.Request):
        pytest.fail("Provider must not be dispatched")

    async with gateway(transport, budgets=store) as model_gateway:
        with pytest.raises(BudgetExceeded):
            await model_gateway.generate(request())
    assert REDIS_URL
    async with Redis.from_url(
        REDIS_URL,
        username="nonexistent-task006a-user",
        password=uuid4().hex,
        socket_timeout=1,
        socket_connect_timeout=1,
    ) as inaccessible:
        store = RedisBudgetStore(inaccessible, ZERO, namespace=namespace)
        async with gateway(transport, budgets=store) as model_gateway:
            with pytest.raises(GatewayError) as error:
                await model_gateway.generate(request())
        assert error.value.code == "accounting_unavailable"


@pytest.mark.asyncio
async def test_cancellation_and_estimation_violation_preserve_exposure_and_tokens(ledger):
    first, _, namespace = ledger
    store = RedisBudgetStore(first, Decimal(1), namespace=namespace)
    dispatched = asyncio.Event()

    async def blocking(_: httpx.Request):
        dispatched.set()
        await asyncio.Event().wait()

    attempt = request(cap=10)
    async with gateway(blocking, budgets=store) as model_gateway:
        task = asyncio.create_task(model_gateway.generate(attempt))
        await asyncio.wait_for(dispatched.wait(), 3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    uncertain = attempt.context.attempts[0].reserved_cost
    async with gateway(
        lambda _: success(usage={"prompt_tokens": 1000, "completion_tokens": 11}), budgets=store
    ) as model_gateway:
        with pytest.raises(GatewayError) as error:
            await model_gateway.generate(request(cap=10))
        assert error.value.code == "estimation_violation"
        with pytest.raises(GatewayError) as disabled:
            await model_gateway.generate(request())
        assert disabled.value.code == "missing_model"
    status = await store.status()
    assert (status.confirmed, status.reserved, status.uncertain) == (
        Decimal("0.001011"),
        ZERO,
        uncertain,
    )
    assert (status.known_input_tokens, status.known_output_tokens) == (1000, 11)


@pytest.mark.asyncio
async def test_api_gateway_and_usage_share_redis_ledger(ledger, clients, monkeypatch):
    first, _, namespace = ledger
    _, qdrant = clients
    store = RedisBudgetStore(first, Decimal(1), namespace=namespace)
    hold = await store.reserve(RequestBudget(Decimal(1)), Decimal("0.09"))
    await store.reconcile_usage(
        hold,
        confirmed=Decimal("0.02"),
        uncertain=Decimal("0.01"),
        input_tokens=140,
        output_tokens=20,
    )
    embeddings = AsyncMock()
    embeddings.query.return_value = ([1.0], None)
    monkeypatch.setattr("planner.runtime.LocalEmbeddings", lambda _path: embeddings)
    qdrant.query_points.return_value = SimpleNamespace(points=[])
    config = Settings(
        redis_url=REDIS_URL,
        total_budget_usd=Decimal(1),
        budget_ledger_namespace=namespace,
        rate_limit_namespace=namespace,
        plan_mode="mock",
        workers=1,
    )
    app = create_app(config, qdrant_factory=lambda _: qdrant, redis_factory=create_redis_client)
    with TestClient(app) as client:
        plan = client.post("/v1/plan", json={"scenario": "Check retail API controls."})
        assert plan.status_code == 200, plan.text
        response = client.get("/v1/usage")
    assert response.status_code == 200
    assert response.json() == {
        "budget_usd": 1.0,
        "confirmed_usd": 0.02,
        "reserved_usd": 0.0,
        "uncertain_usd": 0.01,
        "remaining_usd": 0.97,
        "known_input_tokens": 740,
        "known_output_tokens": 380,
    }
