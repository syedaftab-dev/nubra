"""Independently usable asynchronous dense, sparse and hybrid Qdrant retrieval."""

from collections.abc import Iterable

from pydantic import BaseModel, Field, PositiveInt
from qdrant_client import AsyncQdrantClient, models

from planner.embeddings import Embedder, Mode
from planner.knowledge import (
    DENSE_VECTOR_NAME,
    KNOWLEDGE_COLLECTION,
    SPARSE_VECTOR_NAME,
    ContentType,
    Evidence,
    RegulatoryStatus,
)


class EvidenceFilter(BaseModel):
    document_id: str | None = None
    page: PositiveInt | None = None
    content_type: ContentType | None = None
    regulatory_status: RegulatoryStatus | None = None
    excluded_content_types: tuple[ContentType, ...] = Field(default=())
    excluded_statuses: tuple[RegulatoryStatus, ...] = Field(default=())

    def to_qdrant(self) -> models.Filter:
        return models.Filter(
            must=[
                models.FieldCondition(key=name, match=models.MatchValue(value=value))
                for name, value in self.model_dump(
                    exclude_none=True, exclude={"excluded_content_types", "excluded_statuses"}
                ).items()
            ],
            must_not=[
                models.FieldCondition(key=name, match=models.MatchAny(any=list(values)))
                for name, values in (
                    ("content_type", self.excluded_content_types),
                    ("regulatory_status", self.excluded_statuses),
                )
                if values
            ]
            or None,
        )


class Retriever:
    def __init__(
        self,
        client: AsyncQdrantClient,
        embeddings: Embedder,
        *,
        collection: str = KNOWLEDGE_COLLECTION,
        candidates: int = 32,
    ) -> None:
        if candidates < 1:
            raise ValueError("Retrieval candidate count must be positive")
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.candidates = candidates

    async def at_page(self, document_id: str, page: int, *, limit: int = 64) -> list[Evidence]:
        """Read a bounded set of chunks at an exact source anchor without embedding a query."""
        filters = EvidenceFilter(
            document_id=document_id,
            page=page,
            excluded_content_types=("footnote_history", "revision_marked"),
            excluded_statuses=("non_operative",),
        )
        points, _ = await self.client.scroll(
            self.collection,
            scroll_filter=filters.to_qdrant(),
            with_payload=True,
            with_vectors=False,
            limit=limit,
        )
        return [Evidence.model_validate(point.payload or {}) for point in points]

    async def search(
        self,
        query: str,
        *,
        mode: Mode = "hybrid",
        limit: int = 8,
        filters: EvidenceFilter | None = None,
    ) -> list[Evidence]:
        if not query.strip() or limit < 1 or mode not in ("dense", "sparse", "hybrid"):
            raise ValueError("Retrieval requires a query, supported mode, and a positive limit")
        query_filter = filters.to_qdrant() if filters else None
        dense, sparse = await self.embeddings.query(query.strip(), mode)
        using = None
        prefetch = None
        if mode == "dense":
            vector, using = dense, DENSE_VECTOR_NAME
        elif mode == "sparse":
            if sparse is None or not sparse.indices:
                return []
            vector, using = sparse, SPARSE_VECTOR_NAME
        elif sparse is None or not sparse.indices:
            vector, using = dense, DENSE_VECTOR_NAME
        else:
            if dense is None:
                raise RuntimeError("Hybrid retrieval did not receive a dense embedding")
            count = max(self.candidates, limit)
            prefetch = [
                models.Prefetch(
                    query=dense, using=DENSE_VECTOR_NAME, filter=query_filter, limit=count
                ),
                models.Prefetch(
                    query=sparse, using=SPARSE_VECTOR_NAME, filter=query_filter, limit=count
                ),
            ]
            vector = models.FusionQuery(fusion=models.Fusion.RRF)
        if vector is None:
            raise RuntimeError("Retrieval did not receive the requested embedding")
        response = await self.client.query_points(
            self.collection,
            query=vector,
            using=using,
            prefetch=prefetch,
            query_filter=query_filter,
            with_payload=True,
            with_vectors=False,
            limit=limit,
        )
        return [
            Evidence.model_validate({**(point.payload or {}), "score": point.score})
            for point in response.points
        ]

    async def search_many(
        self,
        queries: Iterable[str],
        *,
        mode: Mode = "hybrid",
        limit: int = 8,
        filters: EvidenceFilter | None = None,
    ) -> list[Evidence]:
        """Merge locally by reciprocal rank across query rankings, deduplicated by chunk ID."""
        scores: dict[str, float] = {}
        hits: dict[str, Evidence] = {}
        for query in dict.fromkeys(query.strip() for query in queries if query.strip()):
            evidence = await self.search(query, mode=mode, limit=limit, filters=filters)
            for rank, hit in enumerate(evidence, start=1):
                hits[hit.chunk_id] = hit
                scores[hit.chunk_id] = scores.get(hit.chunk_id, 0) + 1 / (60 + rank)
        ordered = sorted(scores, key=lambda key: (-scores[key], key))[:limit]
        return [hits[key].model_copy(update={"score": scores[key]}) for key in ordered]
