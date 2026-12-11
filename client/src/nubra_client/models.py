"""Wire models for the Nubra REST API."""

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

Stage = Literal["analyzer", "planner", "verifier", "judge", "repair"]
Money = Annotated[float, Field(ge=0, allow_inf_nan=False)]


def _json_number(value: object) -> object:
    if type(value) not in (int, float):
        raise ValueError("max_cost_usd must be a JSON number")
    return value


RequestBudget = Annotated[Money, BeforeValidator(_json_number)]


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    scenario: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    max_cost_usd: RequestBudget | None = None


class ResponseModel(BaseModel):
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)


class Citation(ResponseModel):
    document: str
    page: int
    quote: str


class PlanItem(ResponseModel):
    step: str
    why: str
    citations: tuple[Citation, ...]


class NotAllowedItem(ResponseModel):
    what: str
    alternative: str
    citations: tuple[Citation, ...]


class OpenQuestion(ResponseModel):
    question: str
    why_unclear: str


class ModelUsage(ResponseModel):
    step: Stage
    model: str


class PlanUsage(ResponseModel):
    cost_usd: Money
    input_tokens: int
    output_tokens: int
    latency_ms: float
    models: tuple[ModelUsage, ...]


class PlanResponse(ResponseModel):
    plan: tuple[PlanItem, ...]
    not_allowed: tuple[NotAllowedItem, ...]
    open_questions: tuple[OpenQuestion, ...]
    usage: PlanUsage


class LedgerUsage(ResponseModel):
    budget_usd: Money
    confirmed_usd: Money
    reserved_usd: Money
    uncertain_usd: Money
    remaining_usd: Money
    known_input_tokens: int
    known_output_tokens: int


class HealthStatus(ResponseModel):
    status: Literal["ok"]


class ReadinessStatus(ResponseModel):
    status: Literal["ready"]


class ErrorDetail(ResponseModel):
    type: str
    message: str
    retryable: bool | None = None


class ErrorResponse(ResponseModel):
    error: ErrorDetail
