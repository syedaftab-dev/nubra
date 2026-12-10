"""Shared rolling admission windows driven by Redis server time."""

import asyncio
from hashlib import sha256
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from planner.config import ModelLimits
from planner.gateway.accounting import RateAdmission
from planner.gateway.contracts import GatewayError
from planner.gateway.redis_budget import NAMESPACE

WINDOW_MS = 60_000
MAX_TOKENS = 2**50

WINDOW_SCRIPT = """
local window, tokens, closed, caps = unpack(KEYS)
local op, id = ARGV[1], ARGV[2]
local time = redis.call('TIME')
local now = tonumber(time[1]) * 1000000 + tonumber(time[2])
local boundary = string.format('%.0f', now - 60000000)
local score = string.format('%.0f', now)
local expired = redis.call('ZRANGEBYSCORE', window, '-inf', boundary)
for _, key in ipairs(expired) do
    redis.call('HDEL', tokens, key)
    redis.call('SREM', closed, key)
    redis.call('ZREM', window, key)
end
if op == 'finish' then
    if not redis.call('ZSCORE', window, id) or redis.call('SISMEMBER', closed, id) == 1 then
        return {'ok'}
    end
    if ARGV[3] == '0' then
        redis.call('HDEL', tokens, id)
        redis.call('ZREM', window, id)
    else
        if ARGV[4] ~= '' then redis.call('HSET', tokens, id, ARGV[4]) end
        redis.call('SADD', closed, id)
        redis.call('PEXPIRE', closed, 61000)
    end
    return {'ok'}
end
if op == 'dispatch' then
    if not redis.call('ZSCORE', window, id) or redis.call('SISMEMBER', closed, id) == 1 then
        return {'invalid'}
    end
    redis.call('ZADD', window, 'XX', score, id)
    for _, key in ipairs({window, tokens, caps}) do redis.call('PEXPIRE', key, 61000) end
    return {'ok'}
end
local rpm, tpm, requested = tonumber(ARGV[3]), tonumber(ARGV[4]), tonumber(ARGV[5])
local rows = redis.call('ZRANGE', window, 0, -1, 'WITHSCORES')
local count = #rows / 2
local previous = redis.call('GET', caps)
local limits = ARGV[3] .. ':' .. ARGV[4]
if count > 0 and previous ~= limits then return {'invalid'} end
local used, amounts = 0, {}
for i = 1, #rows, 2 do
    local amount = tonumber(redis.call('HGET', tokens, rows[i]))
    if not amount then return {'invalid'} end
    used = used + amount
    if used > 2^52 then return {'invalid'} end
    amounts[i] = amount
end
if count >= rpm or used + requested > tpm then
    for i = 1, #rows, 2 do
        count, used = count - 1, used - amounts[i]
        if count < rpm and used + requested <= tpm then
            return {'wait', math.ceil((tonumber(rows[i+1]) + 60000000 - now) / 1000)}
        end
    end
    return {'invalid'}
end
if redis.call('ZSCORE', window, id) then return {'invalid'} end
redis.call('ZADD', window, score, id)
redis.call('HSET', tokens, id, ARGV[5])
redis.call('SET', caps, limits, 'PX', 61000)
redis.call('PEXPIRE', window, 61000)
redis.call('PEXPIRE', tokens, 61000)
return {'admitted', math.floor(now / 1000)}
"""


class RedisRateLimiter:
    def __init__(self, client: Redis, *, namespace: str = "runtime") -> None:
        if not NAMESPACE.fullmatch(namespace):
            raise ValueError("Invalid rate limit namespace")
        self.client = client
        self.namespace = namespace

    def keys(self, group: str) -> tuple[str, ...]:
        digest = sha256(group.encode()).hexdigest()
        prefix = f"nubra:rate:{{{self.namespace}:{digest}}}"
        return tuple(f"{prefix}:{part}" for part in ("window", "tokens", "closed", "caps"))

    async def _run(self, group: str, *args: str | int) -> tuple[str, int | None]:
        keys = self.keys(group)
        try:
            async with asyncio.timeout(3):
                result = await self.client.eval(WINDOW_SCRIPT, len(keys), *keys, *args)
            if isinstance(result, list) and result:
                tag = result[0].decode("ascii") if isinstance(result[0], bytes) else result[0]
                if tag == "ok" and len(result) == 1:
                    return tag, None
                if tag in ("wait", "admitted") and len(result) == 2 and type(result[1]) is int:
                    return tag, result[1]
        except (RedisError, TimeoutError, OSError, UnicodeError):
            pass
        raise GatewayError("accounting_unavailable")

    async def acquire(self, group: str, limits: ModelLimits, tokens: int) -> RateAdmission:
        rpm, tpm = limits.requests_per_minute, limits.tokens_per_minute
        if not 0 < tokens <= MAX_TOKENS or max(rpm, tpm) > MAX_TOKENS:
            raise GatewayError("accounting_unavailable")
        if tokens > tpm:
            raise GatewayError("rate_limited", provider_hint="reservation_exceeds_tpm")
        id_ = uuid4().hex
        tag, value = await self._run(group, "acquire", id_, rpm, tpm, tokens)
        if tag == "admitted" and value is not None:
            return RateAdmission(group, id_, value)
        if tag == "wait" and value is not None and 0 < value <= WINDOW_MS:
            raise GatewayError("rate_limited", retry_after=value / 1000)
        raise GatewayError("accounting_unavailable")

    async def reconcile(
        self, admission: RateAdmission, *, dispatched: bool, tokens: int | None
    ) -> None:
        if tokens is not None and not 0 <= tokens <= MAX_TOKENS:
            raise GatewayError("accounting_unavailable")
        tag, _ = await self._run(
            admission.group,
            "finish",
            admission.id,
            int(dispatched),
            "" if tokens is None else tokens,
        )
        if tag != "ok":
            raise GatewayError("accounting_unavailable")

    async def mark_dispatched(self, admission: RateAdmission) -> None:
        tag, _ = await self._run(admission.group, "dispatch", admission.id)
        if tag != "ok":
            raise GatewayError("accounting_unavailable")
