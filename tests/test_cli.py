import sys

import pytest
from pydantic import BaseModel, ValidationError

from planner import cli
from planner.gateway.contracts import GatewayError


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            ValueError("Set a valid registry model. custom-fixture-key"),
            "Set a valid registry model. [redacted]",
        ),
        (
            ValueError("Invalid endpoint https://user:private@provider.invalid?api_key=private"),
            "Invalid endpoint https://[redacted]@provider.invalid?api_key=[redacted]",
        ),
        (
            GatewayError("authentication"),
            "The provider rejected the configured credentials or permissions.",
        ),
    ],
)
def test_optimizer_reports_actionable_sanitized_errors(monkeypatch, capsys, error, expected):
    async def fail(_):
        raise error

    monkeypatch.setenv("MY_CUSTOM_SETTING", "custom-fixture-key")
    monkeypatch.setattr(cli, "run", fail)
    monkeypatch.setattr(sys, "argv", ["optimize", "--budget-usd", "5"])

    assert cli.optimize_main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == expected + "\n"
    assert "Traceback" not in captured.err
    assert "custom-fixture-key" not in captured.err


def test_optimizer_validation_message_omits_raw_input():
    class Registry(BaseModel):
        limit: int

    with pytest.raises(ValidationError) as error:
        Registry.model_validate({"limit": "private-fixture-input"})
    message = cli.optimizer_error_message(error.value)
    assert "limit: Input should be a valid integer" in message
    assert "private-fixture-input" not in message
