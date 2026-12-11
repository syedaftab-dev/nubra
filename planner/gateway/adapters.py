"""Wire adapters for Chat Completions and Anthropic Messages."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite
from typing import Protocol

import httpx

from planner.gateway.contracts import ErrorType, GatewayError, LLMRequest
from planner.gateway.routing import ResolvedModel


@dataclass(frozen=True)
class ProviderRequest:
    url: str = field(repr=False)
    headers: dict[str, str] = field(repr=False)
    body: dict = field(repr=False)


@dataclass(frozen=True)
class ProviderReply:
    text: str | None = field(repr=False)
    input_tokens: int | None
    output_tokens: int | None
    model: str | None
    finish_reason: str | None


class Adapter(Protocol):
    def build(
        self, model: ResolvedModel, request: LLMRequest, output_cap: int
    ) -> ProviderRequest: ...

    def parse(self, data: dict) -> ProviderReply: ...


def _headers(model: ResolvedModel) -> dict[str, str]:
    return {key: value.get_secret_value() for key, value in model.extra_headers.items()}


def _body(model: ResolvedModel, request: LLMRequest, output_cap: int) -> dict:
    data = {
        **model.config.extra_body,
        "model": model.config.model,
        model.config.output_parameter: output_cap,
    }
    if model.config.accepts_temperature and request.temperature is not None:
        data["temperature"] = request.temperature
    return data


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _token_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


class OpenAIAdapter:
    def build(self, model: ResolvedModel, request: LLMRequest, output_cap: int) -> ProviderRequest:
        headers = {
            **_headers(model),
            "Authorization": f"Bearer {model.credential.get_secret_value()}",
        }
        body = _body(model, request, output_cap)
        if request.response_format is not None:
            body["response_format"] = request.response_format
        messages = [message.model_dump() for message in request.messages]
        if model.config.capabilities.supports_system_role is False and any(
            message["role"] == "system" for message in messages
        ):
            raise GatewayError("invalid_request")
        body.update(messages=messages, stream=False)
        return ProviderRequest(f"{model.base_url}/chat/completions", headers, body)

    def parse(self, data: dict) -> ProviderReply:
        choices = data.get("choices")
        choice = _mapping(choices[0]) if isinstance(choices, list) and choices else {}
        usage = _mapping(data.get("usage"))
        return ProviderReply(
            _text(_mapping(choice.get("message")).get("content")),
            _token_count(usage.get("prompt_tokens")),
            _token_count(usage.get("completion_tokens")),
            _text(data.get("model")),
            _text(choice.get("finish_reason")),
        )


class AnthropicAdapter:
    def build(self, model: ResolvedModel, request: LLMRequest, output_cap: int) -> ProviderRequest:
        headers = {
            **_headers(model),
            "x-api-key": model.credential.get_secret_value(),
            "anthropic-version": "2023-06-01",
        }
        body = _body(model, request, output_cap)
        system = [message.content for message in request.messages if message.role == "system"]
        messages = [
            message.model_dump() for message in request.messages if message.role != "system"
        ]
        if not messages:
            raise GatewayError("invalid_request")
        if system:
            if model.config.capabilities.supports_system_role is False:
                raise GatewayError("invalid_request")
            body["system"] = "\n\n".join(system)
        body.update(messages=messages, stream=False)
        return ProviderRequest(f"{model.base_url}/messages", headers, body)

    def parse(self, data: dict) -> ProviderReply:
        blocks = data.get("content")
        texts = (
            [
                block["text"]
                for block in blocks
                if isinstance(block, dict)
                and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            ]
            if isinstance(blocks, list)
            else []
        )
        usage = _mapping(data.get("usage"))
        input_tokens = _token_count(usage.get("input_tokens"))
        if input_tokens is not None:
            input_tokens += sum(
                _token_count(usage.get(field)) or 0
                for field in ("cache_creation_input_tokens", "cache_read_input_tokens")
            )
        return ProviderReply(
            "\n".join(texts) if texts else None,
            input_tokens,
            _token_count(usage.get("output_tokens")),
            _text(data.get("model")),
            _text(data.get("stop_reason")),
        )


def retry_after(value: str | None, now: datetime | None = None) -> float | None:
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        try:
            stamp = parsedate_to_datetime(value)
            delay = (stamp - (now or datetime.now(UTC))).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0.0, delay) if isfinite(delay) else None


def response_error(response: httpx.Response) -> GatewayError:
    status = response.status_code
    code: ErrorType
    hint = None
    if status in {401, 403}:
        code = "authentication"
    elif status == 429:
        code = "rate_limited"
    elif status == 404:
        code = "missing_model"
    elif status == 408:
        code = "timeout"
    elif status >= 500 or not 400 <= status < 500:
        code = "provider_error"
    elif status == 402:
        code = "budget_exceeded"
    else:
        code = "invalid_request"
        if status in {400, 413, 422} and len(response.content) <= 65536:
            try:
                error = _mapping(_mapping(response.json()).get("error"))
                description = " ".join(
                    value.lower()
                    for key in ("code", "type", "message")
                    if isinstance((value := error.get(key)), str)
                )
                if any(
                    marker in description
                    for marker in (
                        "context_length",
                        "context window",
                        "context length",
                        "maximum context",
                        "input length",
                        "prompt is too long",
                    )
                ):
                    code = "context_length"
                for label, markers in (
                    ("reasoning_parameter", ("reasoning", "thinking")),
                    ("output_token_parameter", ("max_tokens", "completion tokens")),
                    ("routing_price_filter", ("max_price", "pricing", "price filter")),
                    ("system_role", ("system role", "system message")),
                    ("model_endpoint", ("endpoint", "provider")),
                ):
                    if any(marker in description for marker in markers):
                        hint = label
                        break
            except (ValueError, RecursionError):
                pass
    return GatewayError(
        code,
        provider_status=status,
        retry_after=retry_after(response.headers.get("Retry-After")),
        retryable=status in {408, 429} or status >= 500,
        definitive_rejection=status in {400, 401, 402, 403, 404, 405, 413, 415, 422, 429},
        provider_hint=hint,
    )
