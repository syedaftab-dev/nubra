"""Typed runtime settings and provider registry configuration."""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    RedisDsn,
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
    max_inflight: PositiveInt = Field(64, validation_alias="MAX_INFLIGHT")
    workers: PositiveInt = Field(2, validation_alias="WORKERS")
    redis_url: RedisDsn = Field(
        RedisDsn("redis://redis:6379/0"), validation_alias="REDIS_URL", repr=False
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
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class TokenPrice(RegistryModel):
    input: Money
    output: Money


class ModelLimits(RegistryModel):
    requests_per_minute: PositiveInt
    tokens_per_minute: PositiveInt
    requests_per_day: PositiveInt | None = None
    tokens_per_day: PositiveInt | None = None


class ModelCapabilities(RegistryModel):
    max_output_tokens_param: NonEmptyString | None = None
    max_output_tokens: PositiveInt | None = None
    supports_temperature: bool | None = None
    supports_system_role: bool | None = None


class ModelConfig(RegistryModel):
    id: NonEmptyString
    api: Literal["openai_compatible", "anthropic_messages"]
    base_url: AnyHttpUrl
    api_key_env: Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
    model: NonEmptyString
    price_per_million_tokens: TokenPrice
    limits: ModelLimits
    enabled: bool = True
    notional_pricing: bool = False
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)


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
