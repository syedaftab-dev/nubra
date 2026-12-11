"""Assignment request and response schemas and trusted response assembly."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from planner.completion import VerifiedPlan
from planner.config import Money
from planner.gateway import RequestContext
from planner.gateway.contracts import Stage


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    scenario: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    max_cost_usd: Money | None = None

    @field_validator("max_cost_usd", mode="before", json_schema_input_type=float | None)
    @classmethod
    def json_number(cls, value: object) -> object:
        if value is not None and type(value) not in (int, float):
            raise ValueError("max_cost_usd must be a JSON number")
        return value


class ApiCitation(BaseModel):
    document: str
    page: int
    quote: str


class ApiPlanItem(BaseModel):
    step: str
    why: str
    citations: tuple[ApiCitation, ...]


class ApiProhibition(BaseModel):
    what: str
    alternative: str
    citations: tuple[ApiCitation, ...]


class ApiOpenQuestion(BaseModel):
    question: str
    why_unclear: str


class ApiModelUsage(BaseModel):
    step: Stage
    model: str


class ApiUsage(BaseModel):
    cost_usd: float
    input_tokens: int
    output_tokens: int
    latency_ms: float
    models: tuple[ApiModelUsage, ...]


class LedgerUsage(BaseModel):
    budget_usd: float
    confirmed_usd: float
    reserved_usd: float
    uncertain_usd: float
    remaining_usd: float
    known_input_tokens: int
    known_output_tokens: int


class PlanResponse(BaseModel):
    plan: tuple[ApiPlanItem, ...]
    not_allowed: tuple[ApiProhibition, ...]
    open_questions: tuple[ApiOpenQuestion, ...]
    usage: ApiUsage


def assemble_response(
    result: VerifiedPlan, context: RequestContext, *, latency_ms: float
) -> PlanResponse:
    usage = context.usage()
    models: dict[Stage, str] = {}
    for attempt in context.attempts:
        model = attempt.actual_provider_model or attempt.model_id
        if attempt.stage not in models or attempt.outcome == "success":
            models[attempt.stage] = model
    return PlanResponse(
        plan=tuple(
            ApiPlanItem(
                step=item.step,
                why=item.why,
                citations=tuple(
                    ApiCitation(document=cite.document, page=cite.page, quote=cite.quote)
                    for cite in item.citations
                ),
            )
            for item in result.plan
        ),
        not_allowed=tuple(
            ApiProhibition(
                what=item.what,
                alternative=item.alternative,
                citations=tuple(
                    ApiCitation(document=cite.document, page=cite.page, quote=cite.quote)
                    for cite in item.citations
                ),
            )
            for item in result.not_allowed
        ),
        open_questions=tuple(
            ApiOpenQuestion(question=item.question, why_unclear=item.why_unclear)
            for item in result.open_questions
        ),
        usage=ApiUsage(
            cost_usd=float(usage.confirmed_cost + usage.uncertain_cost),
            input_tokens=usage.known_input_tokens,
            output_tokens=usage.known_output_tokens,
            latency_ms=latency_ms,
            models=tuple(ApiModelUsage(step=stage, model=model) for stage, model in models.items()),
        ),
    )
