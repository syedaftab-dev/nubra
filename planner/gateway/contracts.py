"""Provider-independent gateway requests, accounting records, and errors."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

if TYPE_CHECKING:
    from planner.gateway.accounting import RequestBudget

Stage = Literal["analyzer", "planner", "verifier", "judge", "repair"]
Outcome = Literal["success", "rejected", "uncertain", "invalid_output", "cancelled"]
UsageStatus = Literal["reported", "unknown", "estimation_violation"]
ErrorType = Literal[
    "authentication",
    "rate_limited",
    "provider_error",
    "connection_error",
    "timeout",
    "deadline_exceeded",
    "context_length",
    "invalid_json",
    "schema_validation",
    "missing_model",
    "budget_exceeded",
    "invalid_request",
    "malformed_response",
    "empty_response",
    "output_exhausted",
    "estimation_violation",
    "accounting_unavailable",
]
ERRORS: dict[ErrorType, tuple[int, str]] = {
    "authentication": (502, "The provider rejected the configured credentials or permissions."),
    "rate_limited": (429, "The provider or local quota rejected this attempt."),
    "provider_error": (502, "The provider could not complete the request."),
    "connection_error": (502, "The provider connection failed."),
    "timeout": (504, "The provider attempt timed out."),
    "deadline_exceeded": (504, "The request deadline has expired."),
    "context_length": (422, "The request exceeds the configured or provider context limit."),
    "invalid_json": (502, "The model did not return valid bounded JSON."),
    "schema_validation": (502, "The model response did not match the requested schema."),
    "missing_model": (503, "The requested model is unavailable."),
    "budget_exceeded": (402, "The budget cannot cover the model attempt."),
    "invalid_request": (422, "The provider or model does not support the request."),
    "malformed_response": (502, "The provider returned an unsupported response."),
    "empty_response": (502, "The provider returned no generated text."),
    "output_exhausted": (502, "The provider exhausted the configured output token limit."),
    "estimation_violation": (502, "Reported token usage exceeded the reservation bounds."),
    "accounting_unavailable": (503, "Model accounting is unavailable."),
}


class GatewayError(Exception):
    def __init__(
        self,
        code: ErrorType,
        *,
        retryable: bool = False,
        provider_status: int | None = None,
        retry_after: float | None = None,
        definitive_rejection: bool = False,
        provider_hint: str | None = None,
        provider_error_class: str | None = None,
    ) -> None:
        self.code = code
        self.status_code, message = ERRORS[code]
        self.retryable = retryable
        self.provider_status = provider_status
        self.retry_after = retry_after
        self.definitive_rejection = definitive_rejection
        self.provider_hint = provider_hint
        self.provider_error_class = provider_error_class
        self.stage: Stage | None = None
        super().__init__(message)

    def as_api_error(self) -> dict[str, dict[str, str | bool]]:
        detail: dict[str, str | bool] = {
            "type": self.code,
            "message": str(self),
            "retryable": self.retryable,
        }
        if self.stage is not None:
            detail["stage"] = self.stage
            detail["cause"] = (
                "quota"
                if self.provider_hint
                in {"requests_per_day", "provider_daily_quota", "provider_quota"}
                else self.code
            )
            detail["message"] = f"{self.stage.capitalize()} failed. {self}"
        return {"error": detail}


class BudgetExceeded(GatewayError):
    def __init__(self, *, global_exhausted: bool = False) -> None:
        super().__init__("budget_exceeded")
        self.global_exhausted = global_exhausted


class Message(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, repr=False)


class AttemptUsage(BaseModel):
    model_config = ConfigDict(frozen=True)
    stage: Stage
    model_id: str
    actual_provider_model: str | None = None
    attempt_number: PositiveInt
    input_tokens: int | None
    output_tokens: int | None
    reserved_input_tokens: PositiveInt
    reserved_output_tokens: PositiveInt
    reserved_cost: Decimal
    confirmed_cost: Decimal
    uncertain_cost: Decimal
    notional_pricing: bool
    actual_charge_usd: Decimal | None = None
    latency_ms: float
    outcome: Outcome
    usage_status: UsageStatus
    error_type: ErrorType | None = None
    provider_status: int | None = None
    provider_error_class: str | None = None
    provider_hint: str | None = None


class UsageSummary(BaseModel):
    known_input_tokens: int
    known_output_tokens: int
    attempts_with_unknown_usage: int
    confirmed_cost: Decimal
    uncertain_cost: Decimal
    confirmed_notional_cost: Decimal
    uncertain_notional_cost: Decimal
    actual_charge_usd: Decimal | None = None


class RequestContext:
    """Request-local usage ledger. Share across stages on the same event loop."""

    def __init__(
        self,
        budget: RequestBudget,
        *,
        request_id: str | None = None,
        on_attempt: Callable[[AttemptUsage], None] | None = None,
    ) -> None:
        self.budget = budget
        self.request_id = request_id or uuid4().hex
        self._attempts: list[AttemptUsage] = []
        self._counter = 0
        self._on_attempt = on_attempt
        self._repair_claimed = False

    def claim_repair(self) -> bool:
        """Claim the one corrective pass allowed for this pipeline request."""
        if self._repair_claimed:
            return False
        self._repair_claimed = True
        return True

    def next_attempt(self) -> int:
        self._counter += 1
        return self._counter

    def record(self, attempt: AttemptUsage) -> None:
        self._attempts.append(attempt)
        if self._on_attempt is not None:
            self._on_attempt(attempt)

    @property
    def attempts(self) -> tuple[AttemptUsage, ...]:
        return tuple(sorted(self._attempts, key=lambda attempt: attempt.attempt_number))

    def usage(self) -> UsageSummary:
        return UsageSummary(
            known_input_tokens=sum(row.input_tokens or 0 for row in self._attempts),
            known_output_tokens=sum(row.output_tokens or 0 for row in self._attempts),
            attempts_with_unknown_usage=sum(
                row.input_tokens is None or row.output_tokens is None for row in self._attempts
            ),
            confirmed_cost=sum((row.confirmed_cost for row in self._attempts), Decimal(0)),
            uncertain_cost=sum((row.uncertain_cost for row in self._attempts), Decimal(0)),
            confirmed_notional_cost=sum(
                (row.confirmed_cost for row in self._attempts if row.notional_pricing), Decimal(0)
            ),
            uncertain_notional_cost=sum(
                (row.uncertain_cost for row in self._attempts if row.notional_pricing), Decimal(0)
            ),
        )


class LLMRequest(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True, hide_input_in_errors=True)
    messages: tuple[Message, ...] = Field(min_length=1, repr=False)
    model_id: str = Field(min_length=1)
    stage: Stage
    max_output_tokens: PositiveInt
    temperature: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    deadline: float = Field(gt=0, allow_inf_nan=False)
    context: RequestContext = Field(repr=False)
    single_attempt: bool = False
    response_format: dict[str, object] | None = None


class LLMResponse(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)
    text: str = Field(repr=False)
    requested_model_id: str
    model_id: str
    actual_provider_model: str | None = None
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str | None = None
    latency_ms: float
    accounted_cost: Decimal
    notional_pricing: bool
    usage_status: UsageStatus
    provider_status: int
    actual_charge_usd: Decimal | None = None
