"""Replaceable budget and quota interfaces with in-process development stores."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal
from time import monotonic
from typing import Protocol, runtime_checkable
from uuid import uuid4

from planner.config import ModelLimits, TokenPrice
from planner.gateway.contracts import BudgetExceeded, GatewayError

MICRO_USD = Decimal("0.000001")


def token_cost(price: TokenPrice, input_tokens: int, output_tokens: int) -> Decimal:
    return (price.input * input_tokens + price.output * output_tokens) / 1_000_000


def reserve_cost(price: TokenPrice, input_tokens: int, output_tokens: int) -> Decimal:
    return token_cost(price, input_tokens, output_tokens).quantize(
        MICRO_USD, rounding=ROUND_CEILING
    )


@dataclass
class Spend:
    confirmed: Decimal = Decimal(0)
    uncertain: Decimal = Decimal(0)
    reserved: Decimal = Decimal(0)

    @property
    def used(self) -> Decimal:
        return self.confirmed + self.uncertain + self.reserved


@dataclass(frozen=True, eq=False)
class RequestBudget:
    limit: Decimal
    id: str = field(default_factory=lambda: uuid4().hex)
    _spend: Spend = field(default_factory=Spend, init=False, repr=False)
    _redis_reservations: set[str] = field(default_factory=set, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.limit.is_finite() or self.limit < 0:
            raise ValueError("Request budget must be finite and nonnegative")


@dataclass(frozen=True)
class BudgetReservation:
    id: str
    request: RequestBudget
    amount: Decimal
    expires_at_ms: int | None = None


class BudgetStore(Protocol):
    """Atomic reserve and idempotent reconciliation keyed by reservation ID."""

    async def reserve(self, request: RequestBudget, amount: Decimal) -> BudgetReservation: ...

    async def reconcile(
        self, reservation: BudgetReservation, *, confirmed: Decimal, uncertain: Decimal
    ) -> None: ...


@runtime_checkable
class UsageBudgetStore(BudgetStore, Protocol):
    async def reconcile_usage(
        self,
        reservation: BudgetReservation,
        *,
        confirmed: Decimal,
        uncertain: Decimal,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> None: ...


class InMemoryBudgetStore:
    def __init__(self, total: Decimal) -> None:
        if not total.is_finite() or total < 0:
            raise ValueError("Global budget must be finite and nonnegative")
        self.total = total
        self._spend = Spend()
        self._active: dict[str, BudgetReservation] = {}
        self._lock = asyncio.Lock()

    async def reserve(self, request: RequestBudget, amount: Decimal) -> BudgetReservation:
        if not amount.is_finite() or amount < 0:
            raise GatewayError("accounting_unavailable")
        async with self._lock:
            remaining = self.total - self._spend.used
            if amount > remaining:
                raise BudgetExceeded(global_exhausted=remaining <= 0)
            if request._spend.used + amount > request.limit:
                raise BudgetExceeded()
            token = BudgetReservation(uuid4().hex, request, amount)
            self._active[token.id] = token
            request._spend.reserved += amount
            self._spend.reserved += amount
            return token

    async def reconcile(
        self, reservation: BudgetReservation, *, confirmed: Decimal, uncertain: Decimal
    ) -> None:
        if any(not amount.is_finite() or amount < 0 for amount in (confirmed, uncertain)):
            raise GatewayError("accounting_unavailable")
        async with self._lock:
            if self._active.get(reservation.id) != reservation:
                return
            del self._active[reservation.id]
            for spend in (self._spend, reservation.request._spend):
                spend.reserved -= reservation.amount
                spend.confirmed += confirmed
                spend.uncertain += uncertain

    async def snapshot(self, request: RequestBudget | None = None) -> Spend:
        async with self._lock:
            spend = request._spend if request else self._spend
            return Spend(spend.confirmed, spend.uncertain, spend.reserved)


@dataclass(frozen=True)
class RateAdmission:
    group: str
    id: str
    admitted_at_ms: int | None = None
    daily_quota_timezone: str | None = None


class RateLimiter(Protocol):
    async def acquire(self, group: str, limits: ModelLimits, tokens: int) -> RateAdmission: ...

    async def reconcile(
        self, admission: RateAdmission, *, dispatched: bool, tokens: int | None
    ) -> None: ...


@runtime_checkable
class DispatchRateLimiter(RateLimiter, Protocol):
    async def mark_dispatched(self, admission: RateAdmission) -> None: ...


@dataclass
class _QuotaEvent:
    at: float
    tokens: int


class InMemoryRateLimiter:
    def __init__(self, *, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._events: dict[str, dict[str, _QuotaEvent]] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, group: str, limits: ModelLimits, tokens: int) -> RateAdmission:
        if tokens < 1:
            raise GatewayError("accounting_unavailable")
        async with self._lock:
            now = self._clock()
            events = self._events.setdefault(group, {})
            horizon = 86400 if limits.requests_per_day or limits.tokens_per_day else 60
            for key, event in tuple(events.items()):
                if now - event.at >= horizon:
                    del events[key]
            minute = [event for event in events.values() if now - event.at < 60]
            if (
                len(minute) >= limits.requests_per_minute
                or sum(event.tokens for event in minute) + tokens > limits.tokens_per_minute
                or (limits.requests_per_day is not None and len(events) >= limits.requests_per_day)
                or (
                    limits.tokens_per_day is not None
                    and sum(event.tokens for event in events.values()) + tokens
                    > limits.tokens_per_day
                )
            ):
                raise GatewayError("rate_limited")
            entry = RateAdmission(group, uuid4().hex)
            events[entry.id] = _QuotaEvent(now, tokens)
            return entry

    async def reconcile(
        self, admission: RateAdmission, *, dispatched: bool, tokens: int | None
    ) -> None:
        if tokens is not None and tokens < 0:
            raise GatewayError("accounting_unavailable")
        async with self._lock:
            events = self._events.get(admission.group, {})
            if not dispatched:
                events.pop(admission.id, None)
            elif tokens is not None and admission.id in events:
                events[admission.id].tokens = tokens
