"""Resolve model credentials and snapshot configurable stage routing."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Self
from urllib.parse import urlsplit

import yaml
from pydantic import PositiveInt, SecretStr, model_validator

from planner.config import (
    ENV_REFERENCE,
    URL_COMPONENT,
    ModelConfig,
    ModelLimits,
    ModelRegistry,
    RegistryModel,
)
from planner.gateway.contracts import Stage

log = logging.getLogger(__name__)
StageName = Literal["analyzer", "planner", "verifier", "judge"]


@dataclass(frozen=True)
class ResolvedModel:
    config: ModelConfig
    base_url: str = field(repr=False)
    credential: SecretStr = field(repr=False)
    extra_headers: Mapping[str, SecretStr] = field(repr=False)
    quota_group: str = field(repr=False)
    limits: ModelLimits


@dataclass(frozen=True)
class RuntimeRegistry:
    models: Mapping[str, ResolvedModel]
    availability: Mapping[str, str]


def _header_value(value: str) -> SecretStr:
    if (
        not value
        or not value.isascii()
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError("invalid credential material")
    if value != value.strip():
        raise ValueError("invalid credential material")
    return SecretStr(value)


def resolve_registry(
    config: ModelRegistry, environ: Mapping[str, str] | None = None
) -> RuntimeRegistry:
    source = os.environ if environ is None else environ
    entries = [model.model_copy(deep=True) for model in config.models]

    def account_for(model: ModelConfig) -> tuple[str, str]:
        parts = urlsplit(model.base_url)
        credential = source.get(model.api_key_env)
        identity = sha256(credential.encode()).hexdigest() if credential else model.api_key_env
        return parts.netloc.lower(), identity

    declared_groups: dict[tuple[str, str], str] = {}
    for model in entries:
        if not model.enabled or model.shared_quota_group is None:
            continue
        if model.quota_scope == "model":
            raise ValueError("Model-scoped quota cannot declare a shared quota group")
        previous = declared_groups.setdefault(account_for(model), model.shared_quota_group)
        if previous != model.shared_quota_group:
            raise ValueError(
                "models using the same provider credential have conflicting quota groups"
            )

    def group(model: ModelConfig) -> str:
        account = account_for(model)
        if model.quota_scope == "model":
            return f"model:{account[0]}/{account[1]}/{model.model}"
        explicit = declared_groups.get(account)
        return f"shared:{explicit}" if explicit else f"account:{account[0]}/{account[1]}"

    caps: dict[str, list[ModelLimits]] = {}
    for model in entries:
        if model.enabled:
            caps.setdefault(group(model), []).append(model.limits)

    def lowest_limits(quotas: list[ModelLimits]) -> ModelLimits:
        caps = {}
        for key in ModelLimits.model_fields:
            values = [value for quota in quotas if (value := getattr(quota, key)) is not None]
            if values:
                caps[key] = min(values)
        return ModelLimits.model_validate(caps)

    limits = {name: lowest_limits(quotas) for name, quotas in caps.items()}

    def url_component(match) -> str:
        value = source.get(match.group(1), "")
        if not URL_COMPONENT.fullmatch(value):
            raise ValueError("missing or invalid URL component")
        return value

    models: dict[str, ResolvedModel] = {}
    availability: dict[str, str] = {}
    for model in entries:
        if not model.enabled:
            availability[model.id] = "disabled"
            continue
        try:
            key = _header_value(source.get(model.api_key_env, ""))
            headers = {
                header: _header_value(source.get(reference[2:-1], ""))
                for header, reference in model.extra_headers.items()
            }
            base_url = ENV_REFERENCE.sub(url_component, model.base_url)
        except ValueError:
            availability[model.id] = "missing_or_invalid_environment"
            log.warning(
                "Gateway model %r disabled because required environment configuration is unavailable",
                model.id,
            )
            continue
        quota_group = group(model)
        models[model.id] = ResolvedModel(
            model, base_url, key, MappingProxyType(headers), quota_group, limits[quota_group]
        )
        availability[model.id] = "configured"
    return RuntimeRegistry(MappingProxyType(models), MappingProxyType(availability))


class StageRoute(RegistryModel):
    model: str | None = None
    max_output_tokens: PositiveInt
    fallback: tuple[str, ...] | None = None
    skip: bool = False


class StageRoutes(RegistryModel):
    analyzer: StageRoute
    planner: StageRoute
    verifier: StageRoute
    judge: StageRoute


class PipelineConfig(RegistryModel):
    stages: StageRoutes
    planner_prompt_version: Literal["v1", "v2", "v3"] = "v2"

    @model_validator(mode="after")
    def validate_stages(self) -> Self:
        for stage in ("analyzer", "planner", "verifier", "judge"):
            route = getattr(self.stages, stage)
            if route.skip and (stage in {"planner", "judge"} or route.model or route.fallback):
                raise ValueError("only unassigned analyzer and verifier stages may be skipped")
            if not route.skip and not route.model:
                raise ValueError("each active stage must reference a model")
            if route.fallback and (
                stage == "judge"
                or route.model in route.fallback
                or len(set(route.fallback)) != len(route.fallback)
            ):
                raise ValueError("invalid stage fallback chain")
        return self

    def route(self, stage: Stage) -> StageRoute:
        return getattr(self.stages, "planner" if stage == "repair" else stage)


class SelectedConfig(RegistryModel):
    stages: dict[StageName, str | None]
    fallbacks: dict[Literal["analyzer", "planner", "verifier"], tuple[str, ...]] | None = None
    mode: Literal["deterministic_mock"] | None = None
    planner_prompt_version: Literal["v1", "v2", "v3"] | None = None
    quality_bar_met: bool | None = None
    measured_quality: float | None = None
    quality_bar: float | None = None
    reason: str | None = None


def read_selection(path: Path) -> SelectedConfig | None:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as stream:
        return SelectedConfig.model_validate(yaml.safe_load(stream))


def load_pipeline(
    path: Path,
    registry: ModelRegistry,
    *,
    selected_path: Path | None = None,
    selection: SelectedConfig | None = None,
) -> PipelineConfig:
    with path.open(encoding="utf-8") as stream:
        document = PipelineConfig.model_validate(yaml.safe_load(stream)).model_dump()
    enabled = {entry.id for entry in registry.models if entry.enabled}
    if selected_path is not None:
        stored = read_selection(selected_path)
        if stored is not None and stored.mode is None:
            selection = stored
    if selection is not None:
        if selection.planner_prompt_version is not None:
            document["planner_prompt_version"] = selection.planner_prompt_version
        for stage, model_id in selection.stages.items():
            if model_id is not None and model_id not in enabled:
                raise ValueError("selected stage references an invalid or disabled model")
            route = document["stages"][stage]
            if stage == "judge" and model_id != route["model"]:
                raise ValueError("selected configuration cannot replace the fixed judge")
            route.update(model=model_id, skip=model_id is None)
            if model_id is None:
                route["fallback"] = None
            elif route["fallback"]:
                route["fallback"] = tuple(value for value in route["fallback"] if value != model_id)
        for stage, fallbacks in (selection.fallbacks or {}).items():
            document["stages"][stage]["fallback"] = fallbacks
    pipeline = PipelineConfig.model_validate(document)
    for stage in ("analyzer", "planner", "verifier", "judge"):
        route = getattr(pipeline.stages, stage)
        if route.model and not {route.model, *(route.fallback or ())} <= enabled:
            raise ValueError("pipeline references an invalid or disabled model")
    return pipeline
