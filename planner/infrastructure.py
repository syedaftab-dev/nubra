"""Async clients and bounded dependency probes for a serving worker."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from planner.config import Settings

CONNECT_TIMEOUT_S = 2
PROBE_TIMEOUT_S = 3
KNOWLEDGE_COLLECTION = "nubra_regulatory"
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"
DENSE_VECTOR_SIZE = 384


def create_redis_client(settings: Settings) -> Redis:
    return Redis.from_url(
        str(settings.redis_url),
        socket_connect_timeout=CONNECT_TIMEOUT_S,
        socket_timeout=CONNECT_TIMEOUT_S,
        retry=Retry(NoBackoff(), retries=0),
    )


def create_qdrant_client(settings: Settings) -> AsyncQdrantClient:
    return AsyncQdrantClient(
        url=str(settings.qdrant_url),
        timeout=CONNECT_TIMEOUT_S,
        # The bounded lifespan probe performs connectivity checks explicitly.
        check_compatibility=False,
    )


@dataclass(frozen=True)
class Readiness:
    redis: bool
    qdrant: bool
    knowledge_index: bool


@dataclass(frozen=True)
class Infrastructure:
    redis: Redis
    qdrant: AsyncQdrantClient

    async def readiness(self) -> Readiness:
        redis_ready, (qdrant_ready, index_ready) = await asyncio.gather(
            self._probe_redis(), self._probe_qdrant()
        )
        return Readiness(redis_ready, qdrant_ready, index_ready)

    async def _probe_redis(self) -> bool:
        try:
            async with asyncio.timeout(PROBE_TIMEOUT_S):
                return bool(await self.redis.ping())
        except (RedisError, TimeoutError, OSError):
            return False

    async def _probe_qdrant(self) -> tuple[bool, bool]:
        qdrant_ready = False
        try:
            async with asyncio.timeout(PROBE_TIMEOUT_S):
                await self.qdrant.info()
                qdrant_ready = True
                collection = await self.qdrant.get_collection(KNOWLEDGE_COLLECTION)
        except UnexpectedResponse as exc:
            return (qdrant_ready and exc.status_code == 404, False)
        except (ResponseHandlingException, TimeoutError, OSError):
            return (qdrant_ready, False)

        params = collection.config.params
        dense = params.vectors.get(DENSE_VECTOR_NAME) if isinstance(params.vectors, dict) else None
        index_ready = bool(
            collection.points_count
            and dense
            and dense.size == DENSE_VECTOR_SIZE
            and SPARSE_VECTOR_NAME in (params.sparse_vectors or {})
        )
        return (True, index_ready)
