import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import test_api
from demo_analyzer_retrieval import mock_gateway, mock_reply
from fastapi.testclient import TestClient
from qdrant_client import models
from redis.exceptions import ConnectionError as RedisConnectionError
from test_amendment_planner import QUOTE, chunk, resolver
from test_gateway import gateway as build_test_gateway
from test_gateway import model
from test_verification import payload, response, step

from planner.api import create_app
from planner.config import Settings
from planner.gateway.routing import PipelineConfig
from planner.retrieval import Retriever
from planner.runtime import PlanRuntime
from planner.workflow import compile_workflow

clients = test_api.clients


def app_for(clients, provider, *, price=0, embedding_error=None, workers=1, gateway_factory=None):
    redis, qdrant = clients
    settings = Settings(plan_mode="mock", workers=workers)
    hit = chunk("live", "old", 2)
    qdrant.query_points.return_value = SimpleNamespace(
        points=[models.ScoredPoint(id=1, version=0, score=1.0, payload=hit.model_dump())]
    )

    def factory(config, client, _budgets, _limiter):
        embeddings = AsyncMock()
        embeddings.query.return_value = ([1.0], models.SparseVector(indices=[1], values=[1.0]))
        embeddings.query.side_effect = embedding_error
        embeddings.token_count = Mock(side_effect=lambda text: len(text.split()))
        retriever = Retriever(client, embeddings)
        gateway = (
            gateway_factory(provider)
            if gateway_factory
            else mock_gateway(provider, context_window=32768, price=price)
        )
        return PlanRuntime(
            compile_workflow(config, gateway, retriever, resolver()),
            gateway,
            asyncio.Semaphore(config.max_inflight),
            retriever,
        )

    factory_spy = Mock(side_effect=factory)
    return create_app(
        settings,
        qdrant_factory=Mock(return_value=qdrant),
        redis_factory=Mock(return_value=redis),
        mock_runtime_factory=factory_spy,
    ), factory_spy


def normal_provider(request):
    data = payload(request)
    if "evidence" not in data:
        return mock_reply({"elements": [{"id": "e1", "concern": "API", "queries": ["API access"]}]})
    if "analysis" in data:
        return mock_reply({"plan": [step()], "not_allowed": [], "open_questions": []})
    return response(data)


@pytest.mark.parametrize("primary_failure", [429, 503, "timeout"])
def test_planner_fallback_reports_the_model_that_answered(clients, primary_failure, monkeypatch):
    calls = []
    logger = Mock()
    monkeypatch.setattr("planner.api.log", logger)
    pipeline = PipelineConfig.model_validate(
        {
            "stages": {
                "analyzer": {"model": "backup", "max_output_tokens": 1200},
                "planner": {"model": "main", "max_output_tokens": 1200, "fallback": ["backup"]},
                "verifier": {"model": "backup", "max_output_tokens": 1200},
                "judge": {"model": "backup", "max_output_tokens": 1200},
            }
        }
    )

    def provider(request):
        data = payload(request)
        if "analysis" in data:
            model_id = json.loads(request.content)["model"]
            calls.append(model_id)
            if model_id == "main-provider":
                if primary_failure == "timeout":
                    raise httpx.ReadTimeout("upstream diagnostic must stay internal")
                headers = {"Retry-After": "120"} if primary_failure == 429 else {}
                label = "RESOURCE_EXHAUSTED" if primary_failure == 429 else "UNAVAILABLE"
                return httpx.Response(
                    primary_failure, headers=headers, json={"error": {"status": label}}
                )
            (failure,) = [
                call.kwargs
                for call in logger.info.call_args_list
                if call.args == ("model_attempt",) and call.kwargs["stage"] == "planner"
            ]
            assert failure["attempt"] == 2 and failure["stage_attempt"] == 1
            assert failure["provider_status"] == (
                None if primary_failure == "timeout" else primary_failure
            )
            assert (
                failure["error_class"]
                == {
                    429: "resource_exhausted",
                    503: "unavailable",
                    "timeout": "ReadTimeout",
                }[primary_failure]
            )
            reply = normal_provider(request).json()
            reply["model"] = "actual-backup-version"
            return httpx.Response(200, json=reply)
        return normal_provider(request)

    def make_gateway(handler):
        return build_test_gateway(
            handler,
            model(quota_scope="model"),
            model("backup", quota_scope="model"),
            pipeline=pipeline,
            retries_per_model=1 if primary_failure == 429 else 0,
        )

    app, _ = app_for(clients, provider, gateway_factory=make_gateway)
    with TestClient(app) as client:
        result = client.post("/v1/plan", json={"scenario": "Check API access."})
    assert result.status_code == 200, result.text
    assert calls == ["main-provider", "backup-provider"]
    assert {"step": "planner", "model": "actual-backup-version"} in result.json()["usage"]["models"]


def test_graph_compiles_once_and_returns_assignment_shape(clients):
    redis, _ = clients
    app, factory = app_for(clients, normal_provider)
    with TestClient(app) as client:
        assert client.get("/healthz").headers["X-Nubra-Mode"] == "mock"
        assert client.get("/readyz").status_code == 200
        for _ in range(2):
            result = client.post("/v1/plan", json={"scenario": "Check API access."})
            assert result.status_code == 200, result.text
            assert result.headers["X-Nubra-Mode"] == "mock"
            doc = result.json()
            assert set(doc) == {"plan", "not_allowed", "open_questions", "usage"}
            assert doc["plan"][0]["citations"] == [
                {"document": "old.pdf", "page": 2, "quote": QUOTE}
            ]
            assert doc["usage"]["input_tokens"] == 600
            assert doc["usage"]["output_tokens"] == 540
            assert {item["step"] for item in doc["usage"]["models"]} == {
                "analyzer",
                "planner",
                "verifier",
            }
    factory.assert_called_once()
    assert redis.ping.await_count == 2


def test_long_planner_quote_reaches_binding_and_returns_forty_words(clients):
    quote = " ".join(f"word{index}" for index in range(45))
    expected = " ".join(quote.split()[:40])
    stages = []

    def provider(request):
        data = payload(request)
        if "evidence" not in data:
            stages.append("analyzer")
            return normal_provider(request)
        if "analysis" in data:
            stages.append("planner")
            return mock_reply(
                {"plan": [step(quote=quote)], "not_allowed": [], "open_questions": []}
            )
        stages.append("verifier")
        assert len(data["claims"]) == 1
        assert data["claims"][0]["citations"] == [{"evidence_id": "live", "quote": expected}]
        return response(data)

    app, _ = app_for(clients, provider)
    _, qdrant = clients
    hit = chunk("live", "old", 2, trusted_text=quote)
    qdrant.query_points.return_value.points = [
        models.ScoredPoint(id=1, version=0, score=1.0, payload=hit.model_dump())
    ]
    with TestClient(app) as client:
        result = client.post("/v1/plan", json={"scenario": "Check API access."})
    assert result.status_code == 200, result.text
    assert result.json()["plan"][0]["citations"] == [
        {"document": "old.pdf", "page": 2, "quote": expected}
    ]
    assert stages == ["analyzer", "planner", "verifier"]


def test_usage_and_readiness_fail_closed_when_redis_cannot_run_scripts(clients):
    redis, _ = clients
    app, _ = app_for(clients, normal_provider)
    with TestClient(app) as client:
        response = client.get("/v1/usage")
        assert response.json() == {
            "budget_usd": 5.0,
            "confirmed_usd": 0.0,
            "reserved_usd": 0.0,
            "uncertain_usd": 0.0,
            "remaining_usd": 5.0,
            "known_input_tokens": 0,
            "known_output_tokens": 0,
        }
        redis.eval.side_effect = RedisConnectionError("offline")
        for path in ("/readyz", "/v1/usage"):
            failure = client.get(path)
            assert failure.status_code == 503
            assert failure.json()["error"]["type"] == "accounting_unavailable"


@pytest.mark.parametrize(
    "data",
    [
        {"scenario": "  "},
        {"scenario": "x", "unexpected": 1},
        {"scenario": 12},
        {"scenario": "x", "max_cost_usd": -1},
        {"scenario": "x", "max_cost_usd": "0.25"},
    ],
)
def test_malformed_requests_do_not_call_provider(clients, data):
    provider = Mock(side_effect=AssertionError("unexpected provider call"))
    app, _ = app_for(clients, provider)
    with TestClient(app) as client:
        result = client.post("/v1/plan", json=data)
        assert result.status_code == 422
        assert result.json()["error"]["type"] == "invalid_request"
    provider.assert_not_called()


def test_budget_rejects_before_dispatch(clients):
    provider = Mock(side_effect=AssertionError("unexpected provider call"))
    app, _ = app_for(clients, provider, price=1)
    with TestClient(app) as client:
        result = client.post("/v1/plan", json={"scenario": "API access", "max_cost_usd": 0})
        assert result.status_code == 402
        assert result.json()["error"]["type"] == "budget_exceeded"
    provider.assert_not_called()


def test_retry_usage_and_bounded_repair_do_not_expose_bad_citations(clients):
    calls = []

    def provider(request):
        data = payload(request)
        calls.append(data)
        if len(calls) == 1:
            return httpx.Response(503, json={"error": {"message": "hidden details"}})
        if "analysis" in data:
            return mock_reply({"plan": [step(key="fake")], "not_allowed": [], "open_questions": []})
        if "targets" in data:
            assert data["validation_issues"][0]["code"] == "unknown_evidence"
            return mock_reply({"proposals": [{"target_id": "g-e1", "claim": step()}]})
        if "claims" in data and data["claims"]:
            return response(data, "unsupported")
        return normal_provider(request)

    app, _ = app_for(clients, provider, price=1)
    with TestClient(app) as client:
        result = client.post("/v1/plan", json={"scenario": "Check API access."})
        assert result.status_code == 200, result.text
        doc = result.json()
        assert len(calls) == 6
        assert sum("targets" in call for call in calls) == 1
        assert not doc["plan"] and doc["open_questions"]
        assert doc["usage"]["input_tokens"] == 1000
        assert doc["usage"]["output_tokens"] == 900
        assert doc["usage"]["cost_usd"] > 0.0019
        assert "repair" in {item["step"] for item in doc["usage"]["models"]}


@pytest.mark.parametrize("failure", [503, 429, "timeout", "invalid_output"])
def test_failed_repair_returns_only_the_verified_draft(clients, failure):
    kept = step(text="Keep the verified step.")
    dropped = step(element="e2", text="Remove the unsupported step.")
    repairs = []

    def provider(request):
        data = payload(request)
        if "targets" in data:
            repairs.append(data)
            if failure == "timeout":
                raise httpx.ReadTimeout("repair timed out")
            if failure == "invalid_output":
                return mock_reply({"unexpected": "shape"})
            return httpx.Response(failure)
        if "analysis" in data:
            return mock_reply({"plan": [kept, dropped], "not_allowed": [], "open_questions": []})
        if "claims" in data:
            verdicts = response(data).json()
            content = json.loads(verdicts["choices"][0]["message"]["content"])
            for claim in content["claims"]:
                if claim["id"] == "p2:step_and_rationale":
                    claim["verdict"] = "unsupported"
            return mock_reply(content)
        return mock_reply(
            {
                "elements": [
                    {"id": "e1", "concern": "API access", "queries": ["API access"]},
                    {"id": "e2", "concern": "Separate approval", "queries": ["Approval"]},
                ]
            }
        )

    app, _ = app_for(clients, provider)
    with TestClient(app) as client:
        result = client.post("/v1/plan", json={"scenario": "Check access and approval."})
    assert result.status_code == 200, result.text
    assert result.headers["X-Nubra-Repair"] == "skipped"
    assert len(repairs) == 1
    body = result.json()
    assert body["plan"] == [
        {
            "step": kept["step"],
            "why": kept["why"],
            "citations": [{"document": "old.pdf", "page": 2, "quote": QUOTE}],
        }
    ]
    assert body["open_questions"]
    assert "repair" in {row["step"] for row in body["usage"]["models"]}


def test_provider_failure_is_sanitized(clients):
    app, _ = app_for(clients, lambda _: httpx.Response(401, text="private provider error"))
    with TestClient(app) as client:
        result = client.post("/v1/plan", json={"scenario": "Check API access."})
        assert result.status_code == 502
        assert result.json()["error"]["type"] == "authentication"
        assert "private" not in result.text


def test_health_and_readiness_report_embedding_failure(clients):
    app, _ = app_for(clients, normal_provider, embedding_error=ValueError("cache missing"))
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        for result in (
            client.get("/readyz"),
            client.post("/v1/plan", json={"scenario": "API access"}),
        ):
            assert result.status_code == 503
            assert result.json()["error"]["type"] == "embeddings_unavailable"


@pytest.mark.parametrize(
    ("mode", "workers", "error"),
    [
        ("live", 2, "processing permission"),
        ("live", 1, "processing permission"),
    ],
)
def test_unsafe_startup_is_rejected(mode, workers, error):
    with (
        pytest.raises(RuntimeError, match=error),
        TestClient(create_app(Settings(plan_mode=mode, workers=workers))),
    ):
        pytest.fail("Unsafe runtime started")


def test_multiple_workers_reject_local_accounting(clients):
    app, _ = app_for(clients, normal_provider, workers=2)
    with pytest.raises(RuntimeError, match="Redis budget and rate"), TestClient(app):
        pytest.fail("Unsafe runtime started")
