"""Redis ledger with atomic micro-USD accounting and conservative expiry."""

import asyncio
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError

from planner.gateway.accounting import MICRO_USD, BudgetReservation, RequestBudget
from planner.gateway.contracts import BudgetExceeded, GatewayError

# Stay within Lua's exact-integer range even when adding several ledger fields.
MAX_UNITS = 2**50
NAMESPACE = re.compile(r"[A-Za-z0-9_:-]{1,80}")

LEDGER_SCRIPT = """
local ledger, active, expiry, expired = unpack(KEYS)
local op, cap, id = ARGV[1], ARGV[2], ARGV[3]
local max = 1125899906842624
local function units(n)
    return n and n >= 0 and n <= max and n == math.floor(n)
end
local function decimal(n)
    return string.format('%.0f', n)
end
local totals = redis.call('HMGET', ledger, 'cap', 'confirmed', 'reserved', 'uncertain',
    'inputs', 'outputs')
if not totals[1] then
    if redis.call('EXISTS', ledger, active, expiry, expired) ~= 0 then return {'invalid'} end
    redis.call('HSET', ledger, 'cap', cap, 'confirmed', 0, 'reserved', 0,
        'uncertain', 0, 'inputs', 0, 'outputs', 0)
    totals = {cap, 0, 0, 0, 0, 0}
end
if totals[1] ~= cap then return {'invalid'} end
local confirmed, reserved, uncertain = tonumber(totals[2]), tonumber(totals[3]), tonumber(totals[4])
local inputs, outputs = tonumber(totals[5]), tonumber(totals[6])
if not (units(confirmed) and units(reserved) and units(uncertain) and units(inputs)
    and units(outputs)) then return {'invalid'} end
local time = redis.call('TIME')
local now = tonumber(time[1]) * 1000 + math.floor(tonumber(time[2]) / 1000)
local due = redis.call('ZRANGEBYSCORE', expiry, '-inf', now, 'LIMIT', 0, 128)
if op == 'reconcile' then
    local at = tonumber(redis.call('ZSCORE', expiry, id))
    if at and at <= now then
        local found = false
        for _, key in ipairs(due) do if key == id then found = true end end
        if not found then table.insert(due, id) end
    end
end
local amounts, expired_sum = {}, 0
for _, key in ipairs(due) do
    local amount = tonumber(redis.call('HGET', active, key))
    if not units(amount) then return {'invalid'} end
    amounts[key] = amount
    expired_sum = expired_sum + amount
end
if expired_sum > reserved or not units(uncertain + expired_sum) then return {'invalid'} end
if #due > 0 then
    reserved, uncertain = reserved - expired_sum, uncertain + expired_sum
    for _, key in ipairs(due) do
        redis.call('HSET', expired, key, decimal(amounts[key]))
        redis.call('HDEL', active, key)
        redis.call('ZREM', expiry, key)
    end
    redis.call('HSET', ledger, 'reserved', decimal(reserved), 'uncertain', decimal(uncertain))
end
if op == 'status' then
    local more = redis.call('ZCOUNT', expiry, '-inf', now)
    return {'status', confirmed, reserved, uncertain, inputs, outputs, more}
end
if op == 'reserve' then
    local amount = tonumber(ARGV[4])
    if not units(amount) or redis.call('HEXISTS', active, id) == 1
        or redis.call('HEXISTS', expired, id) == 1 then return {'invalid'} end
    local remaining = tonumber(cap) - confirmed - reserved - uncertain
    if amount > remaining then return {'budget', remaining <= 0 and 1 or 0} end
    local at = now + tonumber(ARGV[5])
    redis.call('HSET', active, id, decimal(amount))
    redis.call('ZADD', expiry, at, id)
    redis.call('HSET', ledger, 'reserved', decimal(reserved + amount))
    return {'reserved', at}
end
local live = tonumber(redis.call('HGET', active, id))
local late = tonumber(redis.call('HGET', expired, id))
if not live and not late then return {'noop'} end
local post_confirmed, post_uncertain = tonumber(ARGV[4]), tonumber(ARGV[5])
local add_input, add_output = tonumber(ARGV[6]), tonumber(ARGV[7])
if late then
    -- Late usage may explain or exceed the original hold, but never refunds it.
    post_uncertain = math.max(post_uncertain, late - post_confirmed)
    uncertain = uncertain - late
else
    reserved = reserved - live
end
confirmed, uncertain = confirmed + post_confirmed, uncertain + post_uncertain
inputs, outputs = inputs + add_input, outputs + add_output
if not (units(reserved) and units(confirmed) and units(uncertain)
    and units(inputs) and units(outputs)) then return {'invalid'} end
redis.call('HSET', ledger, 'reserved', decimal(reserved), 'confirmed', decimal(confirmed),
    'uncertain', decimal(uncertain), 'inputs', decimal(inputs), 'outputs', decimal(outputs))
redis.call('HDEL', active, id)
redis.call('ZREM', expiry, id)
redis.call('HDEL', expired, id)
return {'reconciled', post_confirmed, post_uncertain}
"""


def _units(amount: Decimal, *, round_up: bool = True) -> int:
    if not amount.is_finite() or not 0 <= amount <= MAX_UNITS * MICRO_USD:
        raise GatewayError("accounting_unavailable")
    rounding = ROUND_CEILING if round_up else ROUND_FLOOR
    return int((amount / MICRO_USD).to_integral_value(rounding=rounding))


@dataclass(frozen=True)
class LedgerStatus:
    budget: Decimal
    confirmed: Decimal
    reserved: Decimal
    uncertain: Decimal
    known_input_tokens: int
    known_output_tokens: int

    @property
    def remaining(self) -> Decimal:
        return max(Decimal(0), self.budget - self.confirmed - self.reserved - self.uncertain)


class RedisBudgetStore:
    def __init__(
        self,
        client: Redis,
        total: Decimal,
        *,
        namespace: str = "runtime",
        reservation_ttl_ms: int = 180_000,
    ) -> None:
        if not NAMESPACE.fullmatch(namespace) or not 1 <= reservation_ttl_ms <= 86_400_000:
            raise ValueError("Invalid budget namespace or reservation lifetime")
        self._client = client
        self._cap = _units(total, round_up=False)
        self._ttl = reservation_ttl_ms
        prefix = f"nubra:budget:{{{namespace}}}"
        self._keys = tuple(f"{prefix}:{part}" for part in ("totals", "active", "expiry", "expired"))

    async def _run(self, op: str, id_: str = "", *args: int) -> list:
        try:
            async with asyncio.timeout(3):
                result = await self._client.eval(
                    LEDGER_SCRIPT, len(self._keys), *self._keys, op, self._cap, id_, *args
                )
            if not isinstance(result, list) or not result:
                raise GatewayError("accounting_unavailable")
            if isinstance(result[0], bytes):
                result[0] = result[0].decode("ascii")
            sizes = {"status": 7, "reserved": 2, "budget": 2, "reconciled": 3, "noop": 1}
            if (
                not isinstance(result[0], str)
                or sizes.get(result[0]) != len(result)
                or any(type(value) is not int or value < 0 for value in result[1:])
            ):
                raise GatewayError("accounting_unavailable")
            return result
        except (RedisError, TimeoutError, OSError, UnicodeError):
            raise GatewayError("accounting_unavailable") from None

    async def reserve(self, request: RequestBudget, amount: Decimal) -> BudgetReservation:
        units = _units(amount)
        booked = units * MICRO_USD
        # Synchronous request-local updates are atomic on the worker event loop.
        if request._spend.used + booked > request.limit:
            raise BudgetExceeded()
        request._spend.reserved += booked
        id_ = uuid4().hex
        try:
            result = await self._run("reserve", id_, units, self._ttl)
            if result[0] == "budget":
                raise BudgetExceeded(global_exhausted=bool(result[1]))
            if result[0] != "reserved":
                raise GatewayError("accounting_unavailable")
        except BudgetExceeded:
            request._spend.reserved -= booked
            raise
        except (GatewayError, asyncio.CancelledError):
            # The script might have committed before the reply was lost.
            request._spend.reserved -= booked
            request._spend.uncertain += booked
            raise
        request._redis_reservations.add(id_)
        return BudgetReservation(id_, request, booked, result[1])

    async def reconcile(
        self, reservation: BudgetReservation, *, confirmed: Decimal, uncertain: Decimal
    ) -> None:
        await self.reconcile_usage(
            reservation,
            confirmed=confirmed,
            uncertain=uncertain,
            input_tokens=None,
            output_tokens=None,
        )

    async def reconcile_usage(
        self,
        reservation: BudgetReservation,
        *,
        confirmed: Decimal,
        uncertain: Decimal,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> None:
        if not all(
            value is None or 0 <= value <= MAX_UNITS for value in (input_tokens, output_tokens)
        ):
            raise GatewayError("accounting_unavailable")
        confirmed_units = _units(confirmed)
        _units(uncertain)
        uncertain_units = _units(confirmed + uncertain) - confirmed_units
        result = await self._run(
            "reconcile",
            reservation.id,
            confirmed_units,
            uncertain_units,
            input_tokens or 0,
            output_tokens or 0,
        )
        if result[0] == "noop":
            return
        if result[0] != "reconciled":
            raise GatewayError("accounting_unavailable")
        request = reservation.request
        if reservation.id in request._redis_reservations:
            request._redis_reservations.remove(reservation.id)
            request._spend.reserved -= reservation.amount
            request._spend.confirmed += result[1] * MICRO_USD
            request._spend.uncertain += result[2] * MICRO_USD

    async def status(self) -> LedgerStatus:
        try:
            async with asyncio.timeout(3):
                while True:
                    result = await self._run("status")
                    if result[0] != "status":
                        raise GatewayError("accounting_unavailable")
                    if result[6] == 0:
                        return LedgerStatus(
                            self._cap * MICRO_USD,
                            result[1] * MICRO_USD,
                            result[2] * MICRO_USD,
                            result[3] * MICRO_USD,
                            result[4],
                            result[5],
                        )
        except TimeoutError:
            raise GatewayError("accounting_unavailable") from None
