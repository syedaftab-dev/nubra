"""Shared rolling admission windows driven by Redis server time."""

import asyncio
from datetime import datetime, time, timedelta
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from redis.asyncio import Redis
from redis.exceptions import RedisError

from planner.config import ModelLimits
from planner.gateway.accounting import RateAdmission
from planner.gateway.contracts import GatewayError
from planner.gateway.redis_budget import NAMESPACE

WINDOW_MS = 60_000
MAX_TOKENS = 2**50

WINDOW_SCRIPT = """
local window, tokens, closed, caps, daily = unpack(KEYS)
local op, id = ARGV[1], ARGV[2]
local time = redis.call('TIME')
local now = tonumber(time[1]) * 1000000 + tonumber(time[2])
local boundary = string.format('%.0f', now - 60000000)
local score = string.format('%.0f', now)
local function day_window(start_arg, end_arg)
    local start = tonumber(start_arg) or 0
    local finish = tonumber(end_arg) or 0
    if start == 0 then return string.format('%.0f', now - 86400000000), 86401000 end
    if now < start or now >= finish then return nil, nil end
    return string.format('%.0f', start - 1), math.ceil((finish - now) / 1000) + 1000
end
if op == 'daily_remaining' then
    local day_boundary = day_window(ARGV[4], ARGV[5])
    if not day_boundary then return {'day_changed'} end
    local used = redis.call('ZCOUNT', daily, '(' .. day_boundary, '+inf')
    return {'remaining', math.max(0, tonumber(ARGV[3]) - used)}
end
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
    local stored = redis.call('GET', caps) or ''
    local day_cap = tonumber(string.match(stored, '^%d+:%d+:(%d+)$')) or 0
    if day_cap > 0 then
        local day_boundary, ttl = day_window(ARGV[3], ARGV[4])
        if not day_boundary then return {'day_changed'} end
        redis.call('ZREMRANGEBYSCORE', daily, '-inf', day_boundary)
        if not redis.call('ZSCORE', daily, id) and redis.call('ZCARD', daily) >= day_cap then
            return {'daily_limit', ttl}
        end
        redis.call('ZADD', daily, 'NX', score, id)
        redis.call('PEXPIRE', daily, ttl)
    end
    redis.call('ZADD', window, 'XX', score, id)
    for _, key in ipairs({window, tokens, caps}) do redis.call('PEXPIRE', key, 61000) end
    return {'ok'}
end
local rpm, tpm, requested = tonumber(ARGV[3]), tonumber(ARGV[4]), tonumber(ARGV[5])
local rows = redis.call('ZRANGE', window, 0, -1, 'WITHSCORES')
local count = #rows / 2
local previous = redis.call('GET', caps)
local day_cap = tonumber(ARGV[6])
local limits = ARGV[3] .. ':' .. ARGV[4]
if day_cap > 0 then
    limits = limits .. ':' .. ARGV[6]
    local day_boundary, ttl = day_window(ARGV[7], ARGV[8])
    if not day_boundary then return {'day_changed'} end
    redis.call('ZREMRANGEBYSCORE', daily, '-inf', day_boundary)
    if redis.call('ZCARD', daily) >= day_cap then return {'daily_limit', ttl} end
end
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


def daily_bounds(zone: str | None) -> tuple[int, int]:
    if zone is None:
        return 0, 0
    try:
        tz = ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise GatewayError("accounting_unavailable") from None
    day = datetime.now(tz).date()
    start = datetime.combine(day, time.min, tzinfo=tz)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return int(start.timestamp()) * 1_000_000, int(end.timestamp()) * 1_000_000


class RedisRateLimiter:
    def __init__(self, client: Redis, *, namespace: str = "runtime") -> None:
        if not NAMESPACE.fullmatch(namespace):
            raise ValueError("Invalid rate limit namespace")
        self.client = client
        self.namespace = namespace

    def keys(self, group: str) -> tuple[str, ...]:
        digest = sha256(group.encode()).hexdigest()
        prefix = f"nubra:rate:{{{self.namespace}:{digest}}}"
        return tuple(f"{prefix}:{part}" for part in ("window", "tokens", "closed", "caps", "daily"))

    async def _run(self, group: str, *args: str | int) -> tuple[str, int | None]:
        keys = self.keys(group)
        try:
            async with asyncio.timeout(3):
                result = await self.client.eval(WINDOW_SCRIPT, len(keys), *keys, *args)
            if isinstance(result, list) and result:
                tag = result[0].decode("ascii") if isinstance(result[0], bytes) else result[0]
                if tag in ("ok", "day_changed") and len(result) == 1:
                    return tag, None
                if (
                    tag in ("wait", "admitted", "daily_limit", "remaining")
                    and len(result) == 2
                    and type(result[1]) is int
                ):
                    return tag, result[1]
        except (RedisError, TimeoutError, OSError, UnicodeError):
            pass
        raise GatewayError("accounting_unavailable")

    async def remaining_daily_requests(self, group: str, limits: ModelLimits) -> int | None:
        """Read the local admission count. Other activity can reduce provider quota."""
        if limits.requests_per_day is None:
            return None
        for _ in range(2):
            tag, value = await self._run(
                group,
                "daily_remaining",
                "",
                limits.requests_per_day,
                *daily_bounds(limits.daily_quota_timezone),
            )
            if tag == "remaining" and value is not None and value >= 0:
                return value
            if tag != "day_changed":
                break
        raise GatewayError("accounting_unavailable")

    async def acquire(self, group: str, limits: ModelLimits, tokens: int) -> RateAdmission:
        rpm, tpm = limits.requests_per_minute, limits.tokens_per_minute
        if not 0 < tokens <= MAX_TOKENS or max(rpm, tpm) > MAX_TOKENS:
            raise GatewayError("accounting_unavailable")
        if tokens > tpm:
            raise GatewayError("rate_limited", provider_hint="reservation_exceeds_tpm")
        id_ = uuid4().hex
        zone = limits.daily_quota_timezone
        for _ in range(2):
            tag, value = await self._run(
                group,
                "acquire",
                id_,
                rpm,
                tpm,
                tokens,
                limits.requests_per_day or 0,
                *daily_bounds(zone),
            )
            if tag != "day_changed":
                break
        if tag == "admitted" and value is not None:
            return RateAdmission(group, id_, value, zone)
        if tag == "wait" and value is not None and 0 < value <= WINDOW_MS:
            raise GatewayError("rate_limited", retry_after=value / 1000)
        if tag == "daily_limit" and value is not None and value > 0:
            raise GatewayError(
                "rate_limited", retry_after=value / 1000, provider_hint="requests_per_day"
            )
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
        for _ in range(2):
            tag, value = await self._run(
                admission.group,
                "dispatch",
                admission.id,
                *daily_bounds(admission.daily_quota_timezone),
            )
            if tag != "day_changed":
                break
        if tag == "daily_limit" and value is not None and value > 0:
            raise GatewayError(
                "rate_limited", retry_after=value / 1000, provider_hint="requests_per_day"
            )
        if tag != "ok":
            raise GatewayError("accounting_unavailable")
