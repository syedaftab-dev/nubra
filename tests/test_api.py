import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from planner.api import create_app
from planner.config import Settings
from planner.infrastructure import Infrastructure
from planner.knowledge import (
    DENSE_VECTOR_NAME,
    DENSE_VECTOR_SIZE,
    INDEX_METADATA,
    KNOWLEDGE_COLLECTION,
    SPARSE_VECTOR_NAME,
    IndexManifest,
    fingerprint,
)


@pytest.fixture
def clients() -> tuple[AsyncMock, AsyncMock]:
    redis = AsyncMock(spec=Redis)
    # The redis-py command returns an awaitable without using async def.
    redis.ping = AsyncMock(return_value=True)
    redis.eval = AsyncMock(return_value=[b"status", 0, 0, 0, 0, 0, 0])
    qdrant = AsyncMock(spec=AsyncQdrantClient)
    params = models.CollectionParams(
        vectors={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=DENSE_VECTOR_SIZE, distance=models.Distance.COSINE
            )
        },
        sparse_vectors={
            SPARSE_VECTOR_NAME: models.SparseVectorParams(modifier=models.Modifier.IDF)
        },
    )
    inputs = {"synthetic_test": True}
    identity = fingerprint(inputs)
    collection = f"{KNOWLEDGE_COLLECTION}_{identity[:16]}_synthetic"
    manifest = IndexManifest(
        fingerprint=identity,
        collection=collection,
        complete=True,
        point_count=2,
        inputs=inputs,
    )
    qdrant.get_collection.return_value = SimpleNamespace(
        points_count=2,
        config=SimpleNamespace(params=params, metadata={INDEX_METADATA: manifest.model_dump()}),
    )
    qdrant.get_collection_aliases.return_value = models.CollectionsAliasesResponse(
        aliases=[
            models.AliasDescription(alias_name=KNOWLEDGE_COLLECTION, collection_name=collection),
        ]
    )
    qdrant.count.return_value = models.CountResult(count=2)
    return redis, qdrant


def test_liveness_and_client_lifecycle(clients: tuple[AsyncMock, AsyncMock]) -> None:
    redis, qdrant = clients
    redis.ping.side_effect = RedisConnectionError("offline")
    settings = Settings.from_env({})
    redis_factory = Mock(return_value=redis)
    qdrant_factory = Mock(return_value=qdrant)
    app = create_app(settings, redis_factory=redis_factory, qdrant_factory=qdrant_factory)

    with TestClient(app) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert UUID(response.headers["X-Request-ID"]).version == 4
        assert client.get("/healthz").headers["X-Request-ID"] != response.headers["X-Request-ID"]
        redis.ping.assert_awaited_once()
        qdrant.info.assert_awaited_once()
        redis.aclose.assert_not_awaited()
        qdrant.close.assert_not_awaited()

    redis_factory.assert_called_once_with(settings)
    qdrant_factory.assert_called_once_with(settings)
    redis.aclose.assert_awaited_once()
    qdrant.close.assert_awaited_once()


@pytest.mark.parametrize(
    ("condition", "expected_error"),
    [
        ("ready", None),
        ("redis_offline", "redis_unavailable"),
        ("qdrant_offline", "qdrant_unavailable"),
        ("collection_missing", "knowledge_index_unavailable"),
        ("collection_empty", "knowledge_index_unavailable"),
        ("collection_wrong_vectors", "knowledge_index_unavailable"),
        ("collection_incomplete", "knowledge_index_unavailable"),
        ("collection_wrong_fingerprint", "knowledge_index_unavailable"),
        ("collection_not_published", "knowledge_index_unavailable"),
    ],
)
def test_readiness(
    clients: tuple[AsyncMock, AsyncMock], condition: str, expected_error: str | None
) -> None:
    redis, qdrant = clients
    if condition == "redis_offline":
        redis.ping.side_effect = RedisConnectionError("offline")
    elif condition == "qdrant_offline":
        qdrant.info.side_effect = ResponseHandlingException(OSError("offline"))
    elif condition == "collection_missing":
        qdrant.get_collection.side_effect = UnexpectedResponse(
            404, "Not Found", b"", httpx.Headers()
        )
    elif condition == "collection_empty":
        qdrant.count.return_value = models.CountResult(count=0)
    elif condition == "collection_wrong_vectors":
        qdrant.get_collection.return_value.config.params.sparse_vectors = None
    elif condition == "collection_incomplete":
        qdrant.get_collection.return_value.config.metadata[INDEX_METADATA]["complete"] = False
    elif condition == "collection_wrong_fingerprint":
        qdrant.get_collection.return_value.config.metadata[INDEX_METADATA]["inputs"] = {}
    elif condition == "collection_not_published":
        qdrant.get_collection_aliases.return_value.aliases = []

    app = create_app(
        Settings.from_env({}),
        redis_factory=Mock(return_value=redis),
        qdrant_factory=Mock(return_value=qdrant),
    )
    with TestClient(app) as client:
        response = client.get("/readyz")
    if expected_error is None:
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
    else:
        assert response.status_code == 503
        error = response.json()["error"]
        assert error["type"] == expected_error
        assert error["message"]
    if condition != "qdrant_offline":
        qdrant.get_collection.assert_awaited_with(KNOWLEDGE_COLLECTION)


def test_structured_http_error(clients: tuple[AsyncMock, AsyncMock]) -> None:
    redis, qdrant = clients
    app = create_app(
        Settings.from_env({}),
        redis_factory=Mock(return_value=redis),
        qdrant_factory=Mock(return_value=qdrant),
    )
    with TestClient(app) as client:
        response = client.post("/missing")
    assert response.status_code == 404
    assert response.json() == {"error": {"type": "not_found", "message": "Not Found"}}
    assert response.headers["X-Request-ID"]


def test_planning_waits_for_atomic_index_publication(clients: tuple[AsyncMock, AsyncMock]) -> None:
    redis, qdrant = clients
    qdrant.get_collection_aliases.return_value.aliases = []
    app = create_app(
        Settings.from_env({"PLAN_MODE": "mock"}),
        redis_factory=Mock(return_value=redis),
        qdrant_factory=Mock(return_value=qdrant),
    )
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        for response in (
            client.get("/readyz"),
            client.post("/v1/plan", json={"scenario": "Check the test concern."}),
        ):
            assert response.status_code == 503
            assert response.json()["error"]["type"] == "index_building"


@pytest.mark.asyncio
async def test_rate_limit_handler_preserves_retry_after_header():
    from planner.gateway.contracts import GatewayError

    app = create_app(Settings.from_env({}))
    response = await app.exception_handlers[GatewayError](
        None, GatewayError("rate_limited", retry_after=23.1)
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "24"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "hint", "status", "cause", "header"),
    [
        ("provider_error", None, 502, "provider_error", None),
        ("timeout", None, 504, "timeout", None),
        ("rate_limited", None, 429, "rate_limited", "60"),
        ("rate_limited", "provider_daily_quota", 429, "quota", "60"),
    ],
)
async def test_stage_error_reports_safe_cause(code, hint, status, cause, header):
    from planner.gateway.contracts import GatewayError

    app = create_app(Settings.from_env({}))
    error = GatewayError(code, provider_hint=hint)
    error.stage = "planner"
    response = await app.exception_handlers[GatewayError](None, error)
    assert response.status_code == status
    assert response.headers.get("Retry-After") == header
    assert f'"stage":"planner","cause":"{cause}"'.encode() in response.body


@pytest.mark.asyncio
async def test_stalled_redis_probe_is_bounded(
    clients: tuple[AsyncMock, AsyncMock], monkeypatch: pytest.MonkeyPatch
) -> None:
    redis, qdrant = clients
    redis.ping.side_effect = asyncio.Event().wait
    monkeypatch.setattr("planner.infrastructure.PROBE_TIMEOUT_S", 0.05)

    status = await asyncio.wait_for(Infrastructure(redis, qdrant).readiness(), timeout=1)
    assert not status.redis
    assert status.qdrant and status.knowledge_index
