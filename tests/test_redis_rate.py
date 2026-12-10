import asyncio
from unittest.mock import Mock

import pytest
import test_redis_budget
from redis.asyncio import Redis
from test_gateway import gateway, model, request, success

from planner.config import ModelLimits
from planner.gateway.contracts import GatewayError
from planner.gateway.redis_rate import RedisRateLimiter

ledger = test_redis_budget.ledger
pytestmark = test_redis_budget.pytestmark


@pytest.mark.asyncio
@pytest.mark.parametrize(("rpm", "tpm", "expected"), [(5, 1000, 5), (50, 35, 3)])
async def test_concurrent_shared_window(ledger, rpm, tpm, expected):
    first, second, namespace = ledger
    stores = [RedisRateLimiter(client, namespace=namespace) for client in (first, second)]
    limits = ModelLimits(requests_per_minute=rpm, tokens_per_minute=tpm)
    keys = stores[0].keys("account")
    try:
        results = await asyncio.gather(
            *(stores[i % 2].acquire("account", limits, 10) for i in range(24)),
            return_exceptions=True,
        )
        accepted = [item for item in results if not isinstance(item, BaseException)]
        assert len({item.id for item in accepted}) == expected
        for item in results:
            if isinstance(item, BaseException):
                assert isinstance(item, GatewayError) and item.code == "rate_limited"
                assert 0 < item.retry_after <= 60
        assert await first.zcard(keys[0]) == expected
        print(f"24 competing admissions, RPM={rpm}, TPM={tpm}: {expected} accepted")
    finally:
        await first.delete(*keys)


@pytest.mark.asyncio
async def test_rolling_expiry_and_duplicate_reconciliation(ledger):
    first, _, namespace = ledger
    limiter = RedisRateLimiter(first, namespace=namespace)
    limits = ModelLimits(requests_per_minute=2, tokens_per_minute=30)
    keys = limiter.keys("g")
    try:
        attempt = await limiter.acquire("g", limits, 20)
        await limiter.mark_dispatched(attempt)
        await limiter.reconcile(attempt, dispatched=True, tokens=None)
        await limiter.reconcile(attempt, dispatched=False, tokens=None)
        assert await first.hget(keys[1], attempt.id) == b"20"
        with pytest.raises(GatewayError) as denied:
            await limiter.acquire("g", limits, 15)
        assert denied.value.retry_after > 0
        # Age the fixture using Redis server time to exercise expiry without a minute-long sleep.
        seconds, micros = await first.time()
        now = seconds * 1_000_000 + micros
        await first.zadd(keys[0], {attempt.id: now - 60_000_001})
        other = await limiter.acquire("g", limits, 15)
        assert await first.hget(keys[1], attempt.id) is None
        await limiter.reconcile(other, dispatched=False, tokens=None)
        await limiter.reconcile(other, dispatched=False, tokens=None)
        assert await first.zcard(keys[0]) == 0
        with pytest.raises(GatewayError) as impossible:
            await limiter.acquire("g", limits, 31)
        assert impossible.value.retry_after is None
    finally:
        await first.delete(*keys)


@pytest.mark.asyncio
async def test_gateway_shared_group_deadline_and_token_violation(ledger):
    first, _, namespace = ledger
    limits = {"requests_per_minute": 1, "tokens_per_minute": 10000}
    limiter = RedisRateLimiter(first, namespace=namespace)
    transport = Mock(return_value=success(usage={"prompt_tokens": 3333, "completion_tokens": 11}))
    async with gateway(
        transport,
        model("first", limits=limits),
        model("second", limits=limits),
        limiter=limiter,
    ) as gw:
        group = gw.registry.models["first"].quota_group
        assert gw.registry.models["second"].quota_group == group
        keys = limiter.keys(group)
        try:
            with pytest.raises(GatewayError) as violated:
                await gw.generate(request("first", cap=10))
            assert violated.value.code == "estimation_violation"
            assert list((await first.hgetall(keys[1])).values()) == [b"3344"]
            with pytest.raises(GatewayError) as blocked:
                await gw.generate(request("second"))
            assert blocked.value.code == "deadline_exceeded"
            transport.assert_called_once()
        finally:
            await first.delete(*keys)


@pytest.mark.asyncio
async def test_unavailable_redis_stops_dispatch(ledger):
    _, _, namespace = ledger
    transport = Mock()
    async with Redis.from_url(
        test_redis_budget.REDIS_URL,
        username="nonexistent-task006b-user",
        password="invalid",
        socket_timeout=1,
        socket_connect_timeout=1,
    ) as inaccessible:
        async with gateway(
            transport, limiter=RedisRateLimiter(inaccessible, namespace=namespace)
        ) as gw:
            with pytest.raises(GatewayError) as blocked:
                await gw.generate(request())
    assert blocked.value.code == "accounting_unavailable"
    transport.assert_not_called()


@pytest.mark.asyncio
async def test_gateway_waits_outside_redis_then_admits(ledger):
    first, _, namespace = ledger
    limiter = RedisRateLimiter(first, namespace=namespace)
    limits = {"requests_per_minute": 1, "tokens_per_minute": 10000}
    waits = []

    async def sleep(delay):
        waits.append(delay)
        await asyncio.sleep(delay)

    async with gateway(
        lambda _: success(),
        model(limits=limits),
        limiter=limiter,
        sleep=sleep,
    ) as gw:
        group = gw.registry.models["main"].quota_group
        keys = limiter.keys(group)
        try:
            pending = await limiter.acquire(group, ModelLimits.model_validate(limits), 20)
            seconds, micros = await first.time()
            now = seconds * 1_000_000 + micros
            await first.zadd(keys[0], {pending.id: now - 59_500_000})
            await gw.generate(request())
            assert len(waits) == 1 and 0 < waits[0] <= 0.61
            assert await first.zcard(keys[0]) == 1
        finally:
            await first.delete(*keys)
