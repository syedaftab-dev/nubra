from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from planner.config import ModelRegistry, Settings, load_model_registry


def test_environment_defaults() -> None:
    settings = Settings.from_env({})
    assert settings.total_budget_usd == Decimal("5")
    assert settings.max_cost_per_request_usd == Decimal("0.25")
    assert settings.request_deadline_s == 120
    assert settings.max_inflight == 64
    assert settings.workers == 2
    assert str(settings.redis_url) == "redis://redis:6379/0"
    assert str(settings.qdrant_url) == "http://qdrant:6333/"
    assert settings.as_of_date == date.today()
    assert Settings.from_env({"AS_OF_DATE": ""}).as_of_date == date.today()


def test_environment_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOTAL_BUDGET_USD", "8.25")
    monkeypatch.setenv("MAX_COST_PER_REQUEST_USD", "0.05")
    monkeypatch.setenv("REQUEST_DEADLINE_S", "10.5")
    monkeypatch.setenv("MAX_INFLIGHT", "24")
    monkeypatch.setenv("WORKERS", "3")
    monkeypatch.setenv("REDIS_URL", "rediss://cache.example.invalid:6380/1")
    monkeypatch.setenv("QDRANT_URL", "https://vectors.example.invalid")
    monkeypatch.setenv("AS_OF_DATE", "2026-12-09")
    settings = Settings.from_env()
    assert settings.total_budget_usd == Decimal("8.25")
    assert settings.max_cost_per_request_usd == Decimal("0.05")
    assert settings.request_deadline_s == 10.5
    assert settings.max_inflight == 24
    assert settings.workers == 3
    assert str(settings.redis_url) == "rediss://cache.example.invalid:6380/1"
    assert str(settings.qdrant_url) == "https://vectors.example.invalid/"
    assert settings.as_of_date == date(2026, 12, 9)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("TOTAL_BUDGET_USD", "-1"),
        ("MAX_COST_PER_REQUEST_USD", "NaN"),
        ("REQUEST_DEADLINE_S", "inf"),
        ("MAX_INFLIGHT", "0"),
        ("WORKERS", "1.5"),
        ("REDIS_URL", "http://redis"),
        ("QDRANT_URL", "file:///qdrant"),
        ("AS_OF_DATE", "not-a-date"),
    ],
)
def test_invalid_environment_is_rejected(key: str, value: str) -> None:
    with pytest.raises(ValidationError):
        Settings.from_env({key: value})


def test_model_registry_template_and_optional_fields() -> None:
    root = Path(__file__).resolve().parents[1]
    registry = load_model_registry(root / "config" / "models.yaml")
    assert registry.models and any(model.enabled for model in registry.models)

    example = {
        "id": "test-model",
        "api": "anthropic_messages",
        "base_url": "https://example.invalid",
        "api_key_env": "TEST_MODEL_KEY",
        "model": "test",
        "enabled": False,
        "price_per_million_tokens": {"input": "0.10", "output": "0.20"},
        "limits": {"requests_per_minute": 1, "tokens_per_minute": 500, "requests_per_day": 2},
        "notional_pricing": True,
        "capabilities": {"max_output_tokens_param": "max_tokens"},
    }
    model = ModelRegistry.model_validate({"models": [example]}).models[0]
    assert model.price_per_million_tokens.input == Decimal("0.10")
    assert model.limits.requests_per_day == 2
    assert model.capabilities.max_output_tokens_param == "max_tokens"
    assert model.notional_pricing and not model.enabled
    with pytest.raises(ValidationError, match="model IDs must be unique"):
        ModelRegistry.model_validate({"models": [example, example]})
