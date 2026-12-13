"""Typed runtime settings and provider registry configuration."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

import yaml
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    PositiveInt,
    RedisDsn,
    TypeAdapter,
    field_validator,
    model_validator,
)

Money = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
NonEmptyString = Annotated[str, Field(min_length=1)]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, validate_by_name=True, hide_input_in_errors=True)

    total_budget_usd: Money = Field(Decimal("5"), validation_alias="TOTAL_BUDGET_USD")
    max_cost_per_request_usd: Money = Field(
        Decimal("0.25"), validation_alias="MAX_COST_PER_REQUEST_USD"
    )
    request_deadline_s: float = Field(
        120, gt=0, allow_inf_nan=False, validation_alias="REQUEST_DEADLINE_S"
    )
    max_rate_queue_wait_s: float = Field(
        60, ge=0, allow_inf_nan=False, validation_alias="MAX_RATE_QUEUE_WAIT_S"
    )
    max_inflight: PositiveInt = Field(64, validation_alias="MAX_INFLIGHT")
    workers: PositiveInt = Field(2, validation_alias="WORKERS")
    plan_mode: Literal["disabled", "mock", "live"] = Field("disabled", validation_alias="PLAN_MODE")
    planner_mode: Literal["retrieval", "full_context"] = Field(
        "retrieval", validation_alias="PLANNER_MODE"
    )
    full_context_cache: Path = Field(
        Path("data/processed/full-context/calls"), validation_alias="FULL_CONTEXT_CACHE"
    )
    embedding_cache: Path = Field(
        Path("data/processed/models"), validation_alias="NUBRA_EMBEDDING_CACHE"
    )
    live_processing_approved: bool = Field(False, validation_alias="LIVE_PROCESSING_APPROVED")
    live_billing_approved: bool = Field(False, validation_alias="LIVE_BILLING_APPROVED")
    live_evaluation_approved: bool = Field(False, validation_alias="LIVE_EVALUATION_APPROVED")
    retrieval_profile: Literal["analyzer_rrf", "sparse_page_diverse"] = Field(
        "sparse_page_diverse", validation_alias="RETRIEVAL_PROFILE"
    )
    sparse_context_chunks: int = Field(12, ge=8, le=14, validation_alias="SPARSE_CONTEXT_CHUNKS")
    sparse_context_tokens: int = Field(
        4800, gt=0, le=4800, validation_alias="SPARSE_CONTEXT_TOKENS"
    )
    sparse_total_evidence_tokens: int = Field(
        6000, ge=1200, le=6000, validation_alias="SPARSE_TOTAL_EVIDENCE_TOKENS"
    )
    redis_url: RedisDsn = Field(
        RedisDsn("redis://redis:6379/0"), validation_alias="REDIS_URL", repr=False
    )
    budget_ledger_namespace: str = Field(
        "runtime", pattern=r"^[A-Za-z0-9_:-]{1,80}$", validation_alias="BUDGET_LEDGER_NAMESPACE"
    )
    rate_limit_namespace: str = Field(
        "runtime", pattern=r"^[A-Za-z0-9_:-]{1,80}$", validation_alias="RATE_LIMIT_NAMESPACE"
    )
    mock_rpm: PositiveInt = Field(600, validation_alias="MOCK_RPM")
    mock_tpm: PositiveInt = Field(4_000_000, validation_alias="MOCK_TPM")
    mock_token_price: Money = Field(Decimal(0), validation_alias="MOCK_TOKEN_PRICE")
    model_registry_path: Path = Field(
        Path("config/models-mock.yaml"), validation_alias="MODEL_REGISTRY_PATH"
    )
    model_pipeline_path: Path = Field(
        Path("config/pipeline-mock.yaml"), validation_alias="MODEL_PIPELINE_PATH"
    )
    model_selected_path: Path = Field(
        Path("config/selected.yaml"), validation_alias="MODEL_SELECTED_PATH"
    )
    qdrant_url: AnyHttpUrl = Field(
        AnyHttpUrl("http://qdrant:6333"), validation_alias="QDRANT_URL", repr=False
    )
    as_of_date: date = Field(default_factory=date.today, validation_alias="AS_OF_DATE")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Self:
        source = os.environ if environ is None else environ
        values = {
            alias: source[alias]
            for field in cls.model_fields.values()
            if isinstance(alias := field.validation_alias, str) and alias in source
        }
        if "AS_OF_DATE" in values and not values["AS_OF_DATE"].strip():
            del values["AS_OF_DATE"]
        return cls.model_validate(values)


class RegistryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)


class TokenPrice(RegistryModel):
    input: Annotated[Money, Field(max_digits=18, decimal_places=10)]
    output: Annotated[Money, Field(max_digits=18, decimal_places=10)]


class ModelLimits(RegistryModel):
    requests_per_minute: PositiveInt
    tokens_per_minute: PositiveInt
    requests_per_day: PositiveInt | None = None
    daily_quota_timezone: Literal["America/Los_Angeles"] | None = None
    tokens_per_day: PositiveInt | None = None


class ModelCapabilities(RegistryModel):
    max_output_tokens_param: NonEmptyString | None = None
    max_output_tokens: PositiveInt | None = None
    supports_temperature: bool | None = None
    supports_system_role: bool | None = None


OutputParameter = Literal["max_tokens", "max_completion_tokens", "max_output_tokens"]
EnvName = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
ENV_REFERENCE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
URL_COMPONENT = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
PROTECTED_BODY = {
    "model",
    "models",
    "messages",
    "system",
    "stream",
    "stream_options",
    "temperature",
    "max_tokens",
    "max_completion_tokens",
    "max_output_tokens",
    "api_key",
    "authorization",
    "timeout",
    "deadline",
    "n",
    "best_of",
    "tools",
    "tool_choice",
    "functions",
    "function_call",
}
PROTECTED_HEADERS = {
    "authorization",
    "proxy-authorization",
    "host",
    "api-key",
    "x-api-key",
    "x-goog-api-key",
    "anthropic-version",
    "content-type",
    "content-length",
    "connection",
    "transfer-encoding",
    "cookie",
    "accept-encoding",
}


class TokenEstimation(RegistryModel):
    tokens_per_utf8_byte: Decimal = Field(
        Decimal("1"), ge=Decimal("0.25"), le=10, allow_inf_nan=False, max_digits=5, decimal_places=3
    )
    overhead_tokens: PositiveInt = 96


class ModelConfig(RegistryModel):
    id: NonEmptyString
    api: Literal["openai", "anthropic", "openai_compatible", "anthropic_messages"]
    base_url: NonEmptyString
    api_key_env: EnvName
    model: NonEmptyString
    price_per_million_tokens: TokenPrice
    limits: ModelLimits
    enabled: bool = True
    notional_pricing: bool = False
    context_window: PositiveInt | None = None
    max_output_tokens: PositiveInt | None = None
    attempt_timeout_s: float | None = Field(default=None, gt=0, le=1200)
    planner_retries: int | None = Field(default=None, strict=True, ge=0, le=3)
    shared_quota_group: NonEmptyString | None = None
    quota_scope: Literal["account", "model"] = "account"
    max_tokens_param: OutputParameter | None = None
    supports_temperature: bool | None = None
    extra_body: dict[str, JsonValue] = Field(default_factory=dict, repr=False)
    extra_headers: dict[str, str] = Field(default_factory=dict, repr=False)
    token_estimation: TokenEstimation = Field(default_factory=TokenEstimation)
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        probe = ENV_REFERENCE.sub("env-placeholder", value)
        parsed = urlsplit(probe)
        original = urlsplit(value)
        if (
            ENV_REFERENCE.search(original.netloc)
            or re.search(r"[\x00-\x20{}$]", probe)
            or parsed.username is not None
            or parsed.password is not None
            or "?" in value
            or "#" in value
        ):
            raise ValueError("base URL must be an HTTP URL with path-only environment references")
        try:
            TypeAdapter(AnyHttpUrl).validate_python(probe)
        except ValueError:
            raise ValueError("base URL is invalid") from None
        return value.rstrip("/")

    @field_validator("extra_body")
    @classmethod
    def validate_extra_body(cls, body: dict[str, JsonValue]) -> dict[str, JsonValue]:
        if PROTECTED_BODY & {key.lower() for key in body}:
            raise ValueError("extra body overrides a gateway-controlled field")
        try:
            json.dumps(body, allow_nan=False)
        except (ValueError, RecursionError):
            raise ValueError("extra body must contain finite JSON values") from None
        return body

    @field_validator("extra_headers")
    @classmethod
    def validate_extra_headers(cls, headers: dict[str, str]) -> dict[str, str]:
        names = {name.lower() for name in headers}
        if PROTECTED_HEADERS & names or len(names) != len(headers):
            raise ValueError("extra header overrides a gateway-controlled field or is duplicated")
        if any(
            not HEADER_NAME.fullmatch(name) or not ENV_REFERENCE.fullmatch(value)
            for name, value in headers.items()
        ):
            raise ValueError("extra headers must reference environment variables")
        return headers

    @property
    def protocol(self) -> Literal["openai", "anthropic"]:
        return "openai" if self.api in {"openai", "openai_compatible"} else "anthropic"

    @property
    def output_parameter(self) -> str:
        return self.max_tokens_param or self.capabilities.max_output_tokens_param or "max_tokens"

    @property
    def output_limit(self) -> int | None:
        values = [v for v in (self.max_output_tokens, self.capabilities.max_output_tokens) if v]
        return min(values) if values else None

    @property
    def accepts_temperature(self) -> bool:
        if self.supports_temperature is not None:
            return self.supports_temperature
        return self.capabilities.supports_temperature is not False

    @model_validator(mode="after")
    def validate_output_fields(self) -> Self:
        if self.output_parameter not in {
            "max_tokens",
            "max_completion_tokens",
            "max_output_tokens",
        }:
            raise ValueError("unsupported output token parameter")
        if self.protocol == "anthropic" and self.output_parameter != "max_tokens":
            raise ValueError("Anthropic requires max_tokens")
        if self.context_window is not None and (self.output_limit or 0) >= self.context_window:
            raise ValueError("output token limit must be smaller than the context window")
        return self


class ModelRegistry(RegistryModel):
    models: list[ModelConfig]

    @model_validator(mode="after")
    def validate_unique_ids(self) -> Self:
        if len({model.id for model in self.models}) != len(self.models):
            raise ValueError("model IDs must be unique")
        return self


def load_model_registry(path: Path) -> ModelRegistry:
    with path.open(encoding="utf-8") as stream:
        return ModelRegistry.model_validate(yaml.safe_load(stream))
