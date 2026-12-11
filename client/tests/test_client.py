import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from inspect import isawaitable
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from nubra_client import (
    AsyncNubraClient,
    BudgetExceededError,
    NubraClient,
    PlanRequest,
    RateLimitedError,
    RequestTimeoutError,
    RequestValidationError,
    ResponseValidationError,
    ServerError,
    ServiceUnavailableError,
    TransportError,
    _client,
)

PLAN = {
    "plan": [
        {
            "step": "Review the passage.",
            "why": "It defines the rule.",
            "citations": [{"document": "Example.pdf", "page": 2, "quote": "Example passage."}],
        }
    ],
    "not_allowed": [{"what": "Example prohibition", "alternative": "Alternative", "citations": []}],
    "open_questions": [{"question": "Is it applicable?", "why_unclear": "Scope unknown."}],
    "usage": {
        "cost_usd": 0.01,
        "input_tokens": 5,
        "output_tokens": 7,
        "latency_ms": 1.3,
        "models": [{"step": "planner", "model": "fixture"}],
    },
}
LEDGER = {
    "budget_usd": 5,
    "confirmed_usd": 0.01,
    "reserved_usd": 0,
    "uncertain_usd": 0,
    "remaining_usd": 4.99,
    "known_input_tokens": 5,
    "known_output_tokens": 7,
}


@pytest.fixture(params=[NubraClient, AsyncNubraClient], ids=["sync", "async"])
def client_type(request):
    return request.param


async def invoke(client, method, *args, **kwargs):
    result = getattr(client, method)(*args, **kwargs)
    return await result if isawaitable(result) else result


@asynccontextmanager
async def connected(client_type, handler, **kwargs):
    with_transport = client_type(
        "https://example.invalid/prefix", transport=httpx.MockTransport(handler), **kwargs
    )
    if client_type is NubraClient:
        with with_transport as client:
            yield client
    else:
        async with with_transport as client:
            yield client


def error_response(status, code, *, retryable=True, retry_after=None):
    headers = {"X-Request-ID": "req-1"}
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return httpx.Response(
        status,
        headers=headers,
        json={"error": {"type": code, "message": "Example API error.", "retryable": retryable}},
    )


@pytest.mark.asyncio
async def test_typed_plan_budget_and_status_endpoints(client_type):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "/prefix/v1/plan": PLAN,
                "/prefix/v1/usage": LEDGER,
                "/prefix/healthz": {"status": "ok"},
                "/prefix/readyz": {"status": "ready"},
            }[request.url.path],
        )

    async with connected(client_type, handler, max_cost_usd=0.1, timeout=4) as client:
        result = await invoke(client, "plan", "  A scenario  ")
        assert result.plan[0].citations[0].page == 2
        assert result.not_allowed[0].alternative == "Alternative"
        assert result.open_questions[0].question == "Is it applicable?"
        assert result.usage.models[0].step == "planner"
        assert result.usage.models[0].model == "fixture"
        await invoke(client, "plan", PlanRequest(scenario="Another", max_cost_usd=0.08))
        await invoke(client, "plan", "Another", max_cost_usd=0)
        assert (await invoke(client, "usage")).known_input_tokens == 5
        assert (await invoke(client, "health")).status == "ok"
        assert (await invoke(client, "readiness")).status == "ready"
    assert [json.loads(request.content) for request in requests[:3]] == [
        {"scenario": "A scenario", "max_cost_usd": 0.1},
        {"scenario": "Another", "max_cost_usd": 0.08},
        {"scenario": "Another", "max_cost_usd": 0},
    ]
    assert all(request.method == "POST" for request in requests[:3])
    assert requests[0].extensions["timeout"]["read"] == 4.0


@pytest.mark.asyncio
async def test_local_validation_and_optional_budget(client_type):
    def handler(request):
        assert json.loads(request.content) == {"scenario": "Scenario"}
        return httpx.Response(200, json=PLAN)

    async with connected(client_type, handler) as client:
        for scenario, budget in [
            (" ", None),
            ("Scenario", -1),
            ("Scenario", "0.01"),
            ("Scenario", True),
            ("Scenario", float("nan")),
        ]:
            with pytest.raises(RequestValidationError, match="schema"):
                await invoke(client, "plan", scenario, max_cost_usd=budget)
        await invoke(client, "plan", "Scenario")


@pytest.mark.parametrize(
    ("status", "code", "exception"),
    [
        (402, "budget_exceeded", BudgetExceededError),
        (422, "invalid_request", RequestValidationError),
        (429, "rate_limited", RateLimitedError),
        (500, "internal_error", ServerError),
        (502, "provider_error", ServerError),
        (503, "accounting_unavailable", ServiceUnavailableError),
        (504, "deadline_exceeded", RequestTimeoutError),
    ],
)
@pytest.mark.asyncio
async def test_structured_errors_and_no_ambiguous_post_replay(client_type, status, code, exception):
    handler = Mock(side_effect=lambda _: error_response(status, code, retry_after="1"))
    async with connected(client_type, handler) as client:
        with pytest.raises(exception, match="Example API error") as caught:
            await invoke(client, "plan", "Scenario")
    assert handler.call_count == 1
    assert caught.value.code == code
    assert caught.value.status_code == status
    assert caught.value.retry_after == 1
    assert caught.value.request_id == "req-1"
    assert caught.value.server_retryable is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        b"<html>bad response</html>",
        b'{"plan":[]}',
    ],
)
async def test_malformed_success_is_a_response_validation_error(client_type, payload):
    handler = Mock(return_value=httpx.Response(200, content=payload))
    async with connected(client_type, handler) as client:
        with pytest.raises(ResponseValidationError) as error:
            await invoke(client, "plan", "Scenario")
    assert error.value.status_code == 200
    assert handler.call_count == 1


@pytest.mark.asyncio
async def test_non_json_server_error_is_typed_without_exposing_body(client_type):
    handler = Mock(return_value=httpx.Response(502, text="proxy HTML and private data"))
    async with connected(client_type, handler) as client:
        with pytest.raises(ServerError, match="HTTP 502") as error:
            await invoke(client, "plan", "Scenario")
    assert "private data" not in str(error.value)
    assert handler.call_count == 1


@pytest.mark.parametrize(
    ("failure", "error_type", "expected_attempts"),
    [
        (httpx.ReadTimeout, RequestTimeoutError, 1),
        (httpx.WriteTimeout, RequestTimeoutError, 1),
        (httpx.RemoteProtocolError, TransportError, 1),
        (httpx.ConnectTimeout, RequestTimeoutError, 2),
        (httpx.PoolTimeout, RequestTimeoutError, 2),
    ],
)
@pytest.mark.asyncio
async def test_transport_retries_only_when_dispatch_is_safe(
    client_type, failure, error_type, expected_attempts
):
    def fail(request):
        raise failure("test error", request=request)

    handler = Mock(side_effect=fail)
    async with connected(client_type, handler, max_retries=1, max_retry_delay=0) as client:
        with pytest.raises(error_type):
            await invoke(client, "plan", "Scenario")
    assert handler.call_count == expected_attempts


@pytest.mark.asyncio
async def test_preflight_post_and_read_retries_honor_backoff_and_retry_after(
    client_type, monkeypatch
):
    if client_type is NubraClient:
        sleeper = Mock()
        monkeypatch.setattr(_client, "sleep", sleeper)
    else:
        sleeper = AsyncMock()
        monkeypatch.setattr(_client.asyncio, "sleep", sleeper)

    plan = Mock(
        side_effect=[
            error_response(503, "embeddings_unavailable", retry_after="2"),
            error_response(503, "embeddings_unavailable"),
            httpx.Response(200, json=PLAN),
        ]
    )
    usage = Mock(
        side_effect=[
            error_response(429, "rate_limited", retry_after="3"),
            httpx.Response(200, json=LEDGER),
        ]
    )
    async with connected(client_type, plan) as client:
        await invoke(client, "plan", "Scenario")
    async with connected(client_type, usage) as client:
        await invoke(client, "usage")
    assert [call.args[0] for call in sleeper.call_args_list] == [2, 0.5, 3]


@pytest.mark.asyncio
async def test_retry_after_http_date_above_local_limit_does_not_retry(client_type):
    after = format_datetime(datetime.now(UTC) + timedelta(seconds=45), usegmt=True)
    handler = Mock(return_value=error_response(429, "rate_limited", retry_after=after))
    async with connected(client_type, handler, max_retry_delay=1) as client:
        with pytest.raises(RateLimitedError) as caught:
            await invoke(client, "usage")
    assert 1 < caught.value.retry_after <= 45
    assert handler.call_count == 1


@pytest.mark.asyncio
async def test_context_and_explicit_cleanup(client_type):
    class TrackingTransport(httpx.MockTransport):
        closed = False

        def close(self):
            self.closed = True
            super().close()

        async def aclose(self):
            self.closed = True
            await super().aclose()

    transport = TrackingTransport(lambda _: httpx.Response(200, json=PLAN))
    first = client_type("https://example.invalid", transport=transport)
    if client_type is NubraClient:
        with first as client:
            client.plan("Scenario")
    else:
        async with first as client:
            await client.plan("Scenario")
    assert transport.closed
    assert first._http.is_closed
    another = TrackingTransport(lambda _: httpx.Response(200, json=PLAN))
    other = client_type("https://example.invalid", transport=another)
    await invoke(other, "close" if client_type is NubraClient else "aclose")
    assert another.closed
