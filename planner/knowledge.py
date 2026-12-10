"""Shared schema and publication contract for Qdrant knowledge indexes."""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field, PositiveInt, ValidationError
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

KNOWLEDGE_COLLECTION = "nubra_regulatory"
DEVELOPMENT_COLLECTION = "nubra_regulatory_dev"
DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"
DENSE_VECTOR_SIZE = 384
INDEX_SCHEMA = 1
INDEX_METADATA = "nubra_index"

ContentType = Literal[
    "operative_body", "footnote_history", "amendment_note", "table", "faq", "revision_marked"
]
RegulatoryStatus = Literal["candidate", "review_required", "non_operative"]


def fingerprint(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Evidence(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    page: PositiveInt
    printed_page_label: str | None = None
    page_basis: Literal["physical_pdf", "converted_pdf"]
    section: str | None = None
    issuer: str
    authority_rank: int
    source_hash: str
    document_status: str
    source_date: str | None = None
    source_date_kind: str | None = None
    source_effective_date: str | None = None
    source_review_status: str | None = None
    source_reviewer: str | None = None
    source_review_date: str | None = None
    content_type: ContentType
    regulatory_status: RegulatoryStatus
    text_source: str
    qa_status: str
    page_review_status: str | None = None
    page_reviewer: str | None = None
    page_review_date: str | None = None
    trusted_text: str
    score: float | None = None


class IndexManifest(BaseModel):
    schema_version: Literal[1] = INDEX_SCHEMA
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    collection: str
    complete: bool
    point_count: PositiveInt
    inputs: dict


def collection_manifest(info: models.CollectionInfo) -> IndexManifest | None:
    params = info.config.params
    dense = params.vectors.get(DENSE_VECTOR_NAME) if isinstance(params.vectors, dict) else None
    sparse = (params.sparse_vectors or {}).get(SPARSE_VECTOR_NAME)
    if (
        dense is None
        or dense.size != DENSE_VECTOR_SIZE
        or dense.distance != models.Distance.COSINE
        or sparse is None
        or sparse.modifier != models.Modifier.IDF
    ):
        return None
    try:
        manifest = IndexManifest.model_validate((info.config.metadata or {}).get(INDEX_METADATA))
    except ValidationError:
        return None
    if fingerprint(manifest.inputs) != manifest.fingerprint or not manifest.collection.startswith(
        f"{KNOWLEDGE_COLLECTION}_{manifest.fingerprint[:16]}_"
    ):
        return None
    return manifest


async def published_manifest(client: AsyncQdrantClient, alias: str) -> IndexManifest | None:
    try:
        info = await client.get_collection(alias)
        manifest = collection_manifest(info)
        if manifest is None or (alias == KNOWLEDGE_COLLECTION and not manifest.complete):
            return None
        aliases = await client.get_collection_aliases(manifest.collection)
        if not any(entry.alias_name == alias for entry in aliases.aliases):
            return None
        count = await client.count(manifest.collection, exact=True)
    except UnexpectedResponse as exc:
        if exc.status_code == 404:
            return None
        raise
    return manifest if count.count == manifest.point_count else None
