"""Async gateway entry point with bounded attempts and cancellation-safe accounting."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from random import uniform
from time import monotonic
from typing import Literal, Self, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from planner.gateway.accounting import (
    BudgetReservation,
    BudgetStore,
    DispatchRateLimiter,
    RateAdmission,
    RateLimiter,
    UsageBudgetStore,
    reserve_cost,
    token_cost,
)
from planner.gateway.adapters import (
    Adapter,
    AnthropicAdapter,
    OpenAIAdapter,
    ProviderRequest,
    response_error,
)
from planner.gateway.contracts import (
    AttemptUsage,
    BudgetExceeded,
    GatewayError,
    LLMRequest,
    LLMResponse,
    Message,
    Outcome,
    RequestContext,
    Stage,
    UsageStatus,
)
from planner.gateway.provider_fixture import (
    FREE_GEMMA_IDS,
    GEMINI_BASE,
    MINIMAL_GEMMA_THINKING,
    PROBE_OUTPUT_CAP,
    direct_fixture_provider,
    fixture_messages,
    fixture_response_format,
)
from planner.gateway.routing import PipelineConfig, ResolvedModel, RuntimeRegistry

OPENROUTER_BASE = "https://openrouter.ai/api/v1"
SMOKE_PROMPT = 'Return a JSON object containing status equal to "ok" and value equal to integer 42.'
SMOKE_DEFAULT_OUTPUT_TOKENS = 128
SMOKE_OUTPUT_CAP = 512
JSON_LIMIT = 65536
MAX_FORM_RESPONSE = 1024 * 1024
DEFAULT_CONTEXT = 2048
FENCE = re.compile(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```[ \t]*\s*", re.S | re.I)
PROVIDER_LABEL = re.compile(r"^[A-Za-z0-9_./:@+\-]{1,200}$")
T = TypeVar("T", bound=BaseModel)


class SmokeResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["ok"]
    value: int = Field(strict=True, ge=42, le=42)


def is_free_probe_route(model: ResolvedModel) -> bool:
    extras = model.config.extra_body
    routing = extras.get("provider")
    if (
        model.base_url != OPENROUTER_BASE
        or model.config.protocol != "openai"
        or not re.fullmatch(r"[^:/]+/[^:/]+:free", model.config.model)
        or model.extra_headers
        or set(extras) - {"provider", "reasoning", "include_reasoning"}
        or not isinstance(routing, dict)
        or routing.get("allow_fallbacks") is not False
        or set(routing) - {"allow_fallbacks", "max_price", "only", "data_collection", "zdr"}
    ):
        return False
    prices = routing.get("max_price")
    return (
        isinstance(prices, dict)
        and set(prices) == {"prompt", "completion", "request"}
        and all(type(price) is int and price == 0 for price in prices.values())
    )


def _no_constant(_name: str) -> None:
    raise ValueError("non-finite JSON number")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON property")
        result[key] = value
    return result


def validate_json(text: str, schema: type[T]) -> T:
    if len(text) > JSON_LIMIT:
        raise GatewayError("invalid_json")
    if fenced := FENCE.fullmatch(text):
        text = fenced.group(1)
    try:
        json.loads(text, parse_constant=_no_constant, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        raise GatewayError("invalid_json") from None
    try:
        return schema.model_validate_json(text, strict=True)
    except ValidationError:
        raise GatewayError("schema_validation") from None


async def _finish(cleanup: Coroutine[None, None, None]) -> None:
    task = asyncio.create_task(cleanup)
    interrupted = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            interrupted = True
    task.result()
    if interrupted:
        raise asyncio.CancelledError


@dataclass(frozen=True)
class _Prepared:
    model: ResolvedModel
    wire: ProviderRequest
    adapter: Adapter
    input_tokens: int
    output_tokens: int
    amount: Decimal


class ModelGateway:
    """One gateway and one HTTP pool per development process or test runtime."""

    def __init__(
        self,
        registry: RuntimeRegistry,
        budgets: BudgetStore,
        limiter: RateLimiter,
        *,
        pipeline: PipelineConfig | None = None,
        transport: httpx.MockTransport | None = None,
        verified_live_models: frozenset[str] = frozenset(),
        verified_direct_fixtures: frozenset[str] = frozenset(),
        configured_live_models: frozenset[str] = frozenset(),
        live_smoke_scope: Callable[[LLMRequest], bool] | None = None,
        retries_per_model: int = 1,
        attempt_timeout_s: float = 20.0,
        connect_timeout_s: float = 5.0,
        max_rate_queue_wait_s: float = 60.0,
        clock: Callable[[], float] = monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[float, float], float] = uniform,
    ) -> None:
        if (
            not 0 <= retries_per_model <= 3
            or not 0 < attempt_timeout_s <= 1200
            or not 0 < connect_timeout_s <= 60
            or not 0 <= max_rate_queue_wait_s < float("inf")
        ):
            raise ValueError("invalid attempt bounds")
        if transport is not None and not isinstance(transport, httpx.MockTransport):
            raise ValueError("injected transport must be a MockTransport")
        self.registry = registry
        self.pipeline = pipeline
        self.budgets = budgets
        self.limiter = limiter
        self._live = transport is None
        self._verified_live = verified_live_models
        self._configured_live = configured_live_models
        self._verified_direct_fixtures = verified_direct_fixtures
        self._live_smoke_scope = live_smoke_scope
        self._retries = 0 if self._live and not configured_live_models else retries_per_model
        self._timeout = attempt_timeout_s
        self._connect_timeout = connect_timeout_s
        self._max_rate_queue_wait_s = max_rate_queue_wait_s
        self._clock = clock
        self._sleep = sleep
        self._jitter = jitter
        self._disabled: set[str] = set()
        self._accounting_failed = False
        self._adapters: dict[str, Adapter] = {
            "openai": OpenAIAdapter(),
            "anthropic": AnthropicAdapter(),
        }
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(
                attempt_timeout_s, connect=min(connect_timeout_s, attempt_timeout_s)
            ),
            limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
            follow_redirects=False,
            trust_env=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    @property
    def accounting_available(self) -> bool:
        return not self._accounting_failed

    def request_for(
        self,
        stage: Stage,
        messages: tuple[Message, ...],
        context: RequestContext,
        *,
        deadline: float,
        temperature: float | None = None,
        planner_model_id: str | None = None,
    ) -> LLMRequest | None:
        if self.pipeline is None:
            raise ValueError("stage routing requires a pipeline configuration")
        route = self.pipeline.route(stage)
        if route.skip:
            return None
        model_id = self._planner_choice(context) if stage == "repair" else route.model
        if planner_model_id is not None and (stage != "repair" or planner_model_id != model_id):
            raise GatewayError("invalid_request")
        assert model_id is not None
        return LLMRequest(
            messages=messages,
            stage=stage,
            context=context,
            deadline=deadline,
            model_id=model_id,
            max_output_tokens=route.max_output_tokens,
            temperature=temperature,
        )

    def _planner_choice(self, context: RequestContext) -> str | None:
        return next(
            (
                attempt.model_id
                for attempt in reversed(context.attempts)
                if attempt.stage == "planner" and attempt.outcome == "success"
            ),
            self.pipeline.route("planner").model if self.pipeline is not None else None,
        )

    async def generate(
        self,
        request: LLMRequest,
        *,
        optimization: bool = False,
        fallback: tuple[str, ...] | None = None,
    ) -> LLMResponse:
        response, _ = await self._execute(
            request, None, optimization=optimization, fallback=fallback
        )
        return response

    async def generate_json(
        self,
        request: LLMRequest,
        schema: type[T],
        *,
        optimization: bool = False,
        fallback: tuple[str, ...] | None = None,
    ) -> T:
        result, _ = await self.generate_json_with_response(
            request, schema, optimization=optimization, fallback=fallback
        )
        return result

    async def generate_json_with_response(
        self,
        request: LLMRequest,
        schema: type[T],
        *,
        optimization: bool = False,
        fallback: tuple[str, ...] | None = None,
    ) -> tuple[T, LLMResponse]:
        model = self.registry.models.get(request.model_id)
        if (
            request.response_format is None
            and request.stage in {"planner", "repair", "verifier"}
            and model is not None
            and model.base_url == GEMINI_BASE
            and model.config.model in {"gemini-3.8-flash", "gemini-3.5-flash-lite"}
        ):
            from planner.full_context import _gemini_output_schema
            from planner.planning import _gemini_planner_schema

            legacy_repair = (
                request.stage == "repair"
                and self.pipeline is not None
                and self.pipeline.planner_prompt_version == "v1"
            )
            shape = (
                _gemini_planner_schema()
                if request.stage == "planner" or legacy_repair
                else _gemini_output_schema(schema)
            )
            request = request.model_copy(
                update={
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {"name": f"rag_{request.stage}", "schema": shape},
                    }
                }
            )
        response, result = await self._execute(
            request, schema, optimization=optimization, fallback=fallback
        )
        assert result is not None
        return result, response

    def _remaining(self, deadline: float) -> float:
        if self._accounting_failed:
            raise GatewayError("accounting_unavailable")
        remaining = deadline - self._clock()
        if remaining <= 0:
            raise GatewayError("deadline_exceeded")
        return remaining

    def _prepare(self, request: LLMRequest, model_id: str) -> _Prepared:
        model = self.registry.models.get(model_id)
        if model is None or model_id in self._disabled:
            raise GatewayError("missing_model")
        cap = request.max_output_tokens
        if self.pipeline is not None:
            cap = min(cap, self.pipeline.route(request.stage).max_output_tokens)
        if model.config.output_limit is not None:
            cap = min(cap, model.config.output_limit)
        adapter = self._adapters[model.config.protocol]
        wire = adapter.build(model, request, cap)
        characters = len(json.dumps(wire.body, ensure_ascii=False, separators=(",", ":")).encode())
        estimation = model.config.token_estimation
        estimated = (
            int(
                (characters * estimation.tokens_per_utf8_byte).to_integral_value(
                    rounding=ROUND_CEILING
                )
            )
            + estimation.overhead_tokens
        )
        if estimated + cap > (model.config.context_window or DEFAULT_CONTEXT):
            raise GatewayError("context_length")
        return _Prepared(
            model,
            wire,
            adapter,
            estimated,
            cap,
            reserve_cost(model.config.price_per_million_tokens, estimated, cap),
        )

    def _candidates(
        self, request: LLMRequest, *, optimization: bool, fallback: tuple[str, ...] | None
    ) -> tuple[str, ...]:
        primary = request.model_id
        if (
            (self._live and not self._configured_live)
            or optimization
            or request.stage in {"judge", "repair"}
        ):
            return (primary,)
        if fallback is None and self.pipeline is not None:
            fallback = self.pipeline.route(request.stage).fallback
        if fallback is not None:
            return tuple(dict.fromkeys((primary, *fallback)))
        prepared: dict[str, Decimal] = {}
        for model_id in self.registry.models:
            try:
                quote = self._prepare(request, model_id)
            except GatewayError:
                continue
            prepared[model_id] = quote.amount
        comparison = prepared.pop(primary, Decimal(0))
        return (
            primary,
            *sorted(
                prepared,
                key=lambda key: (prepared[key] < comparison, abs(prepared[key] - comparison), key),
            ),
        )

    async def _wait(self, seconds: float, deadline: float) -> bool:
        if seconds >= self._remaining(deadline):
            return False
        if seconds > 0:
            await self._sleep(seconds)
        return True

    async def _execute(
        self,
        request: LLMRequest,
        schema: type[T] | None,
        *,
        optimization: bool,
        fallback: tuple[str, ...] | None,
    ) -> tuple[LLMResponse, T | None]:
        self._remaining(request.deadline)
        started = self._clock()
        if self.pipeline is not None:
            route = self.pipeline.route(request.stage)
            if (
                route.skip
                or (request.stage == "judge" and request.model_id != route.model)
                or (
                    request.stage == "repair"
                    and request.model_id != self._planner_choice(request.context)
                )
            ):
                raise GatewayError("invalid_request")
        if self._live and request.model_id not in self._configured_live:
            model = self.registry.models.get(request.model_id)
            from planner.analyzer import ScenarioAnalysis

            direct_fixture = (
                model is not None
                and model.config.protocol == "openai"
                and (
                    (
                        model.base_url == GEMINI_BASE
                        and model.config.model in FREE_GEMMA_IDS
                        and model.config.extra_body in ({}, MINIMAL_GEMMA_THINKING)
                    )
                    or (
                        direct_fixture_provider(model.base_url) is not None
                        and request.model_id in self._verified_direct_fixtures
                        and (
                            not model.config.extra_body
                            or (
                                direct_fixture_provider(model.base_url) == "groq"
                                and model.config.extra_body
                                in (
                                    {"reasoning_effort": "none"},
                                    {"reasoning_effort": "low"},
                                    {
                                        "reasoning_effort": "low",
                                        "response_format": fixture_response_format(),
                                    },
                                )
                            )
                        )
                    )
                )
                and not model.extra_headers
                and model.config.price_per_million_tokens.input == 0
                and model.config.price_per_million_tokens.output == 0
                and schema is ScenarioAnalysis
                and request.stage == "analyzer"
                and request.max_output_tokens <= PROBE_OUTPUT_CAP
                and request.messages == fixture_messages()
            )
            synthetic = (
                schema is SmokeResult
                and request.messages == (Message(role="user", content=SMOKE_PROMPT),)
                and request.max_output_tokens <= SMOKE_OUTPUT_CAP
            )
            routing = model.config.extra_body.get("provider") if model is not None else None
            scoped = (
                self._live_smoke_scope is not None
                and schema is not None
                and request.stage in {"analyzer", "planner", "verifier", "repair"}
                and isinstance(routing, dict)
                and isinstance(routing.get("only"), list)
                and len(routing["only"]) == 1
                and (
                    request.stage == "analyzer"
                    or (routing.get("zdr") is True and routing.get("data_collection") == "deny")
                )
                and self._live_smoke_scope(request)
            )
            if (
                model is None
                or request.model_id not in self._verified_live
                or not (direct_fixture or (is_free_probe_route(model) and (synthetic or scoped)))
            ):
                raise GatewayError("invalid_request")
        if schema is not None:
            schema_text = json.dumps(
                schema.model_json_schema(), ensure_ascii=False, allow_nan=False
            )
            if len(schema_text) > JSON_LIMIT:
                raise GatewayError("invalid_request")
            messages = (
                Message(
                    role="system",
                    content=(
                        "Return one JSON value matching this JSON Schema. Return JSON only.\n"
                        + schema_text
                    ),
                ),
                *request.messages,
            )
            request = request.model_copy(update={"messages": messages})
        corrected = False
        cooldown: dict[str, float] = {}
        last_error = GatewayError("missing_model")
        candidates = self._candidates(request, optimization=optimization, fallback=fallback)
        for index, model_id in enumerate(candidates):
            current = request
            retries = 0
            model = self.registry.models.get(model_id)
            planner_retries = (
                model.config.planner_retries
                if model
                and model_id in self._configured_live
                and request.stage == "planner"
                and not optimization
                else None
            )
            retry_limit = self._retries if planner_retries is None else planner_retries
            backoff = 0.1 if planner_retries is None else 1.0
            while True:
                self._remaining(request.deadline)
                prepared = None
                try:
                    prepared = self._prepare(current, model_id)
                    group = prepared.model.quota_group
                    if not await self._wait(
                        cooldown.get(group, 0) - self._clock(), request.deadline
                    ):
                        break
                    response, result = await self._attempt(current, prepared, schema)
                    self._remaining(request.deadline)
                    return response.model_copy(
                        update={"latency_ms": round((self._clock() - started) * 1000, 3)}
                    ), result
                except GatewayError as error:
                    error.stage = request.stage
                    if error.code != "missing_model" or last_error.code == "missing_model":
                        last_error = error
                    if request.single_attempt:
                        raise
                    if error.code in {
                        "accounting_unavailable",
                        "estimation_violation",
                        "deadline_exceeded",
                    }:
                        raise
                    if isinstance(error, BudgetExceeded) and error.global_exhausted:
                        raise
                    if error.code == "authentication":
                        self._disabled.add(model_id)
                        if error.provider_status == 401 and prepared is not None:
                            origin = urlsplit(prepared.model.base_url).netloc
                            self._disabled.update(
                                candidate.config.id
                                for candidate in self.registry.models.values()
                                if urlsplit(candidate.base_url).netloc == origin
                                and candidate.credential == prepared.model.credential
                            )
                    if error.retry_after is not None and prepared is not None:
                        cooldown[prepared.model.quota_group] = self._clock() + error.retry_after
                    if (
                        error.code == "rate_limited"
                        and prepared is not None
                        and not (
                            planner_retries is not None
                            and error.provider_status is not None
                            and error.retryable
                            and (error.retry_after or 0) <= self._max_rate_queue_wait_s
                        )
                        and any(
                            candidate.quota_group != prepared.model.quota_group
                            for alternate in candidates[index + 1 :]
                            if (candidate := self.registry.models.get(alternate)) is not None
                            and alternate not in self._disabled
                        )
                    ):
                        break
                    if (
                        schema is not None
                        and not corrected
                        and (not self._live or bool(self._configured_live))
                        and request.stage != "repair"
                        and error.code in {"invalid_json", "schema_validation"}
                    ):
                        corrected = True
                        current = current.model_copy(
                            update={
                                "messages": (
                                    *current.messages,
                                    Message(
                                        role="user",
                                        content="Return only a valid JSON value matching the requested schema.",
                                    ),
                                )
                            }
                        )
                        continue
                    if request.stage == "repair" or not error.retryable or retries >= retry_limit:
                        break
                    delay = max(
                        backoff * (2**retries) + self._jitter(0, 0.1), error.retry_after or 0
                    )
                    retries += 1
                    if not await self._wait(delay, request.deadline):
                        break
        self._remaining(request.deadline)
        last_error.stage = request.stage
        raise last_error

    async def _attempt(
        self,
        request: LLMRequest,
        prepared: _Prepared,
        schema: type[T] | None,
    ) -> tuple[LLMResponse, T | None]:
        self._remaining(request.deadline)
        queue_deadline = self._clock() + self._max_rate_queue_wait_s
        while True:
            self._remaining(request.deadline)
            try:
                admission = await self.limiter.acquire(
                    prepared.model.quota_group,
                    prepared.model.limits,
                    prepared.input_tokens + prepared.output_tokens,
                )
                break
            except GatewayError as error:
                if (
                    error.code != "rate_limited"
                    or error.retry_after is None
                    or error.provider_hint == "requests_per_day"
                ):
                    raise
                delay = error.retry_after
                queue_left = queue_deadline - self._clock()
                if delay > queue_left:
                    raise GatewayError(
                        "rate_limited", retry_after=delay, provider_hint="queue_wait_limit"
                    ) from None
                jitter = min(
                    0.1, max(0.0, min(queue_left, self._remaining(request.deadline)) - delay) / 2
                )
                if not await self._wait(delay + self._jitter(0, jitter), request.deadline):
                    raise error from None
            except Exception:
                self._accounting_failed = True
                raise GatewayError("accounting_unavailable") from None
        reservation = None
        number = None
        started = self._clock()
        reply = None
        result = None
        error = None
        provider_status = None
        cancelled = False
        confirmed = uncertain = Decimal(0)
        usage_status: UsageStatus = "unknown"
        try:
            try:
                reservation = await self.budgets.reserve(request.context.budget, prepared.amount)
            except GatewayError:
                raise
            except Exception:
                self._accounting_failed = True
                raise GatewayError("accounting_unavailable") from None
            self._remaining(request.deadline)
            if isinstance(self.limiter, DispatchRateLimiter):
                await self.limiter.mark_dispatched(admission)
            model = prepared.model.config
            model_timeout = model.attempt_timeout_s if model.id in self._configured_live else None
            time_limit = min(
                self._remaining(request.deadline), max(self._timeout, model_timeout or 0)
            )
            number = request.context.next_attempt()
            try:
                async with asyncio.timeout(time_limit):
                    response = await self._client.post(
                        prepared.wire.url,
                        headers=prepared.wire.headers,
                        json=prepared.wire.body,
                        timeout=httpx.Timeout(
                            time_limit, connect=min(time_limit, self._connect_timeout)
                        ),
                        follow_redirects=False,
                    )
                provider_status = response.status_code
                if not response.is_success:
                    raise response_error(response)
                if len(response.content) > MAX_FORM_RESPONSE:
                    raise GatewayError("malformed_response")
                try:
                    data = response.json()
                except (ValueError, RecursionError):
                    data = None
                if not isinstance(data, dict):
                    raise GatewayError("malformed_response")
                reply = prepared.adapter.parse(data)
                if (
                    reply.input_tokens is not None and reply.input_tokens > prepared.input_tokens
                ) or (
                    reply.output_tokens is not None and reply.output_tokens > prepared.output_tokens
                ):
                    usage_status = "estimation_violation"
                    self._disabled.add(prepared.model.config.id)
                    raise GatewayError("estimation_violation")
                secrets = [prepared.model.credential, *prepared.model.extra_headers.values()]
                if any(
                    secret.get_secret_value() in field
                    for secret in secrets
                    for field in (reply.text or "", reply.model or "", reply.finish_reason or "")
                ):
                    raise GatewayError("malformed_response")
                exhausted = (
                    reply.finish_reason in {"length", "max_tokens"}
                    or reply.output_tokens == prepared.output_tokens
                )
                if not reply.text or not reply.text.strip():
                    raise GatewayError(
                        "output_exhausted" if exhausted else "empty_response",
                        retryable=True,
                    )
                if schema is not None:
                    try:
                        result = validate_json(reply.text, schema)
                    except GatewayError as exc:
                        if exhausted:
                            raise GatewayError("output_exhausted", retryable=True) from exc
                        raise
            except (httpx.TimeoutException, TimeoutError) as exc:
                error = GatewayError(
                    "timeout", retryable=True, provider_error_class=type(exc).__name__
                )
            except httpx.HTTPError as exc:
                error = GatewayError(
                    "connection_error", retryable=True, provider_error_class=type(exc).__name__
                )
            except GatewayError as exc:
                error = exc
            if error is not None:
                raise error
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            inputs = reply.input_tokens if reply else None
            outputs = reply.output_tokens if reply else None
            reported = inputs is not None and outputs is not None
            if number is not None:
                if reported:
                    confirmed = token_cost(
                        prepared.model.config.price_per_million_tokens, inputs, outputs
                    )
                    if usage_status != "estimation_violation":
                        usage_status = "reported"
                elif not (error and error.definitive_rejection):
                    known_minimum = token_cost(
                        prepared.model.config.price_per_million_tokens, inputs or 0, outputs or 0
                    )
                    uncertain = max(prepared.amount, known_minimum)
            outcome: Outcome
            if cancelled:
                outcome = "cancelled"
            elif error is None:
                outcome = "success" if reply and reply.text else "uncertain"
            elif error.code in {
                "invalid_json",
                "schema_validation",
                "empty_response",
                "output_exhausted",
            }:
                outcome = "invalid_output"
            else:
                outcome = "rejected" if error.definitive_rejection else "uncertain"
            attempt = (
                AttemptUsage(
                    stage=request.stage,
                    model_id=prepared.model.config.id,
                    actual_provider_model=reply.model
                    if reply and reply.model and PROVIDER_LABEL.fullmatch(reply.model)
                    else None,
                    attempt_number=number,
                    input_tokens=inputs,
                    output_tokens=outputs,
                    reserved_input_tokens=prepared.input_tokens,
                    reserved_output_tokens=prepared.output_tokens,
                    reserved_cost=prepared.amount,
                    confirmed_cost=confirmed,
                    uncertain_cost=uncertain,
                    notional_pricing=prepared.model.config.notional_pricing,
                    latency_ms=round((self._clock() - started) * 1000, 3),
                    outcome=outcome,
                    usage_status=usage_status,
                    error_type=error.code if error else None,
                    provider_status=provider_status,
                    provider_error_class=error.provider_error_class if error else None,
                    provider_hint=error.provider_hint if error else None,
                )
                if number is not None
                else None
            )
            await _finish(
                self._reconcile(
                    request.context,
                    admission,
                    reservation,
                    attempt,
                    inputs + outputs
                    if reported
                    else (
                        max(
                            prepared.input_tokens + prepared.output_tokens,
                            (inputs or 0) + (outputs or 0),
                        )
                        if inputs is not None or outputs is not None
                        else None
                    ),
                    confirmed,
                    uncertain,
                )
            )
        assert reply is not None and reply.text and provider_status is not None
        return LLMResponse(
            text=reply.text,
            requested_model_id=request.model_id,
            model_id=prepared.model.config.id,
            actual_provider_model=reply.model
            if reply.model and PROVIDER_LABEL.fullmatch(reply.model)
            else None,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            finish_reason=reply.finish_reason
            if reply.finish_reason and PROVIDER_LABEL.fullmatch(reply.finish_reason)
            else None,
            latency_ms=attempt.latency_ms,
            accounted_cost=confirmed + uncertain,
            usage_status=usage_status,
            notional_pricing=prepared.model.config.notional_pricing,
            provider_status=provider_status,
        ), result

    async def _reconcile(
        self,
        context: RequestContext,
        admission: RateAdmission,
        reservation: BudgetReservation | None,
        attempt: AttemptUsage | None,
        actual_tokens: int | None,
        confirmed: Decimal,
        uncertain: Decimal,
    ) -> None:
        failed = False
        if reservation is not None:
            try:
                if isinstance(self.budgets, UsageBudgetStore):
                    await self.budgets.reconcile_usage(
                        reservation,
                        confirmed=confirmed,
                        uncertain=uncertain,
                        input_tokens=attempt.input_tokens if attempt else None,
                        output_tokens=attempt.output_tokens if attempt else None,
                    )
                else:
                    await self.budgets.reconcile(
                        reservation, confirmed=confirmed, uncertain=uncertain
                    )
            except Exception:
                failed = True
        try:
            await self.limiter.reconcile(
                admission, dispatched=attempt is not None, tokens=actual_tokens
            )
        except Exception:
            failed = True
        if attempt is not None:
            context.record(
                attempt
                if not failed
                else attempt.model_copy(
                    update={
                        "error_type": "accounting_unavailable",
                    }
                )
            )
        if failed:
            self._accounting_failed = True
            raise GatewayError("accounting_unavailable")
