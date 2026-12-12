"""Local, portable index export and bootstrap without rerunning passage embeddings."""

import asyncio
import gzip
import hashlib
import json
import re
import zlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from planner.documents import (
    InputError,
    LocalTools,
    Source,
    digest,
    extraction_identity,
    load_qa_checklist,
    load_sources,
    normalize,
)
from planner.embeddings import LocalEmbeddings
from planner.indexer import (
    ChunkConfig,
    CorpusPaths,
    chunker_identity,
    ingest,
    point_id,
    publish_points,
    review_identity,
    review_payload,
    source_layout,
)
from planner.knowledge import (
    DENSE_VECTOR_NAME,
    DENSE_VECTOR_SIZE,
    INDEX_SCHEMA,
    KNOWLEDGE_COLLECTION,
    SPARSE_VECTOR_NAME,
    Evidence,
    IndexManifest,
    fingerprint,
    published_manifest,
)

DEFAULT_ARTIFACT = Path("data/processed/index-v1.jsonl.gz")
MAX_RECORD_BYTES = 2_000_000
SHA256 = re.compile(r"[0-9a-f]{64}")


class ArtifactError(InputError):
    """A local artifact is invalid or does not describe the requested index."""


class ArtifactHeader(BaseModel):
    artifact_version: Literal[1]
    source_layout: str
    manifest: IndexManifest


@dataclass(frozen=True)
class BootstrapInputs:
    sources: dict[str, Source]
    reviews: dict
    vector_plan: dict


def current_inputs(
    paths: CorpusPaths, config: ChunkConfig, embedder: LocalEmbeddings, ocr_mode: str
) -> BootstrapInputs:
    sources = load_sources(paths.raw, paths.manifest)
    extraction = extraction_identity(LocalTools(None, None, None, None), ocr_mode)
    # The recorded conversion and OCR outputs are already captured by the artifact.
    extraction.pop("converter")
    extraction.pop("ocr")
    return BootstrapInputs(
        {source.id: source for source in sources},
        review_identity(paths, sources),
        {
            "source_hashes": {source.id: source.sha256 for source in sources},
            "chunker": chunker_identity(config),
            "embedding": embedder.identity(),
            "extraction": extraction,
            "metadata_schema_version": INDEX_SCHEMA,
        },
    )


def compatible(manifest: IndexManifest, current: BootstrapInputs, layout: str | None) -> bool:
    plan = manifest.inputs.get("plan", {})
    if not isinstance(plan, dict):
        return False
    source_manifest_hash = current.reviews.get("corpus_manifest_sha256")
    if (
        layout is None
        and source_manifest_hash
        and plan.get("corpus_manifest_sha256") == source_manifest_hash
    ):
        layout = current.reviews["source_layout"]
    if (
        not manifest.complete
        or (plan.get("source_layout") or layout) != current.reviews["source_layout"]
        or plan.get("document_blockers") != {}
    ):
        return False
    extraction = plan.get("extraction")
    converted = plan.get("converted_sha256")
    if not isinstance(extraction, dict) or not isinstance(converted, dict):
        return False
    docx = {
        source.id
        for source in current.sources.values()
        if Path(source.filename).suffix.lower() == ".docx"
    }
    if set(converted) != docx or not all(
        isinstance(h, str) and SHA256.fullmatch(h) for h in converted.values()
    ):
        return False
    recorded = {
        **plan,
        "extraction": {
            key: value for key, value in extraction.items() if key not in {"converter", "ocr"}
        },
    }
    return all(recorded.get(key) == value for key, value in current.vector_plan.items())


def same_review(manifest: IndexManifest, current: BootstrapInputs) -> bool:
    plan = manifest.inputs["plan"]
    return all(plan.get(key) == value for key, value in current.reviews.items())


def staging_manifest(manifest: IndexManifest, current: BootstrapInputs) -> IndexManifest:
    inputs = manifest.inputs
    if not same_review(manifest, current):
        inputs = {
            **inputs,
            "plan": {**inputs["plan"], **current.reviews},
            "vector_origin_fingerprint": inputs.get(
                "vector_origin_fingerprint", manifest.fingerprint
            ),
        }
    identity = fingerprint(inputs)
    return manifest.model_copy(
        update={
            "inputs": inputs,
            "fingerprint": identity,
            "collection": f"{KNOWLEDGE_COLLECTION}_{identity[:16]}_{uuid4().hex[:12]}",
        }
    )


def validate_point(point: models.PointStruct, sources: dict[str, Source]) -> models.PointStruct:
    payload, vector = point.payload, point.vector
    if (
        not isinstance(payload, dict)
        or not isinstance(vector, dict)
        or set(vector) != {DENSE_VECTOR_NAME, SPARSE_VECTOR_NAME}
    ):
        raise ArtifactError("Index artifact point lacks payload or named vectors")
    dense, sparse = vector[DENSE_VECTOR_NAME], vector[SPARSE_VECTOR_NAME]
    if (
        not isinstance(dense, list)
        or len(dense) != DENSE_VECTOR_SIZE
        or not all(isinstance(value, (int, float)) and isfinite(value) for value in dense)
        or not isinstance(sparse, models.SparseVector)
        or len(sparse.indices) != len(sparse.values)
        or len(set(sparse.indices)) != len(sparse.indices)
        or not all(0 <= value < 2**32 for value in sparse.indices)
        or not all(isfinite(value) for value in sparse.values)
    ):
        raise ArtifactError("Index artifact has invalid dense or sparse vectors")
    hit = Evidence.model_validate(payload, strict=True)
    source = sources.get(hit.document_id)
    if (
        source is None
        or hit.source_hash != source.sha256
        or hit.document_name != source.filename
        or (source.page_count is not None and hit.page > source.page_count)
        or hit.page_basis
        != ("physical_pdf" if Path(source.filename).suffix.lower() == ".pdf" else "converted_pdf")
        or not SHA256.fullmatch(hit.chunk_id)
        or str(point.id) != point_id(hit.chunk_id)
        or not hit.trusted_text
        or not payload.get("retrieval_text")
        or payload["retrieval_text"] != normalize(hit.trusted_text)
    ):
        raise ArtifactError("Index artifact point has inconsistent text or corpus provenance")
    return point.model_copy(update={"id": str(point.id)})


def line(row: dict) -> bytes:
    return (
        json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


async def scroll_points(
    client: AsyncQdrantClient, collection: str, batch_size: int
) -> AsyncIterator[models.PointStruct]:
    offset = None
    while True:
        rows, offset = await client.scroll(
            collection, offset=offset, limit=batch_size, with_payload=True, with_vectors=True
        )
        for row in rows:
            if row.vector is None or row.payload is None:
                raise ArtifactError("Published index has a missing vector or payload")
            yield models.PointStruct(id=row.id, vector=row.vector, payload=row.payload)
        if offset is None:
            return


async def export_index(
    client: AsyncQdrantClient,
    paths: CorpusPaths,
    artifact: Path,
    *,
    source_manifest: Path | None = None,
) -> dict:
    started = perf_counter()
    manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
    if manifest is None:
        raise ArtifactError("No complete published index is available to export")
    baseline = source_manifest or paths.manifest
    sources = load_sources(paths.raw, baseline)
    layout = source_layout(sources)
    plan = manifest.inputs.get("plan", {})
    if plan.get("source_layout") != layout and (
        plan.get("source_layout") is not None
        or plan.get("corpus_manifest_sha256") != digest(baseline)
    ):
        raise ArtifactError("Use the original corpus manifest for this legacy index export")
    if plan.get("source_hashes") != {source.id: source.sha256 for source in sources}:
        raise ArtifactError("The published index does not match the local corpus hashes")
    source_by_id = {source.id: source for source in sources}
    header = ArtifactHeader(artifact_version=1, source_layout=layout, manifest=manifest)
    temporary = artifact.with_name(f".{artifact.name}.{uuid4().hex}.tmp")
    artifact.parent.mkdir(parents=True, exist_ok=True)
    integrity = hashlib.sha256()
    count = 0
    try:
        with (
            temporary.open("wb") as raw,
            gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as stream,
        ):
            first = line(header.model_dump(mode="json"))
            integrity.update(first)
            stream.write(first)
            async for point in scroll_points(client, manifest.collection, 64):
                record = line(validate_point(point, source_by_id).model_dump(mode="json"))
                integrity.update(record)
                stream.write(record)
                count += 1
            if count != manifest.point_count:
                raise ArtifactError("Published collection changed during export")
            stream.write(line({"sha256": integrity.hexdigest()}))
        temporary.replace(artifact)
    finally:
        temporary.unlink(missing_ok=True)
    return {
        "action": "exported",
        "artifact": str(artifact),
        "bytes": artifact.stat().st_size,
        "manifest": manifest.model_dump(),
        "seconds": round(perf_counter() - started, 3),
    }


def read_artifact(
    artifact: Path, current: BootstrapInputs
) -> tuple[IndexManifest, list[models.PointStruct]]:
    try:
        with gzip.open(artifact, "rb") as stream:
            first = stream.readline(MAX_RECORD_BYTES)
            header = ArtifactHeader.model_validate_json(first)
            manifest = header.manifest
            if fingerprint(manifest.inputs) != manifest.fingerprint or not compatible(
                manifest, current, header.source_layout
            ):
                raise ArtifactError("Index artifact fingerprint or configuration is incompatible")
            checksum = hashlib.sha256(first)
            points = []
            ids = set()
            for _ in range(manifest.point_count):
                record = stream.readline(MAX_RECORD_BYTES)
                checksum.update(record)
                point = validate_point(
                    models.PointStruct.model_validate_json(record), current.sources
                )
                if point.id in ids:
                    raise ArtifactError("Index artifact has duplicate point IDs")
                ids.add(point.id)
                points.append(point)
            trailer = json.loads(stream.readline(MAX_RECORD_BYTES))
            if trailer != {"sha256": checksum.hexdigest()} or stream.read(1):
                raise ArtifactError("Index artifact checksum or record count does not match")
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        raise ArtifactError("Index artifact is unreadable or has an invalid record") from exc
    return manifest, points


async def wait_for_qdrant(client: AsyncQdrantClient) -> None:
    started = perf_counter()
    while True:
        try:
            await client.info()
            return
        except (ResponseHandlingException, UnexpectedResponse):
            if perf_counter() - started >= 30:
                raise
            await asyncio.sleep(0.4)


async def bootstrap(
    client: AsyncQdrantClient,
    embedder: LocalEmbeddings,
    paths: CorpusPaths,
    config: ChunkConfig,
    artifact: Path,
    *,
    ocr_mode: str = "review",
    batch_size: int = 64,
) -> dict:
    if batch_size < 1:
        raise ValueError("Bootstrap batch size must be positive")
    started = perf_counter()
    await wait_for_qdrant(client)
    current = await asyncio.to_thread(current_inputs, paths, config, embedder, ocr_mode)
    existing = await published_manifest(client, KNOWLEDGE_COLLECTION)
    if existing is not None and compatible(existing, current, None):
        if same_review(existing, current):
            return {
                "action": "unchanged",
                "manifest": existing.model_dump(),
                "seconds": round(perf_counter() - started, 3),
            }
        manifest = existing
        action = "metadata_synchronized"
        points = scroll_points(client, existing.collection, batch_size)
    else:
        if not artifact.is_file() and artifact != DEFAULT_ARTIFACT and DEFAULT_ARTIFACT.is_file():
            artifact = DEFAULT_ARTIFACT
        try:
            if not artifact.is_file():
                raise ArtifactError("No local index artifact was provided")
            manifest, restored = await asyncio.to_thread(read_artifact, artifact, current)
        except ArtifactError as exc:
            result = await ingest(
                client, embedder, paths, config, ocr_mode=ocr_mode, batch_size=batch_size
            )
            if result["alias"] != KNOWLEDGE_COLLECTION:
                raise InputError("Full ingestion did not produce a complete index") from exc
            return {
                **result,
                "action": "full_ingestion",
                "fallback_reason": str(exc),
                "seconds": round(perf_counter() - started, 3),
            }
        action = "artifact_restored"

        async def artifact_points() -> AsyncIterator[models.PointStruct]:
            for point in restored:
                yield point

        points = artifact_points()
    checklist = load_qa_checklist(paths.checklist)
    target = staging_manifest(manifest, current)
    update_reviews = not same_review(manifest, current)

    async def batches() -> AsyncIterator[list[models.PointStruct]]:
        batch = []
        async for point in points:
            if update_reviews:
                point = validate_point(point, current.sources)
                assert point.payload is not None
                payload = review_payload(
                    point.payload, current.sources[point.payload["document_id"]], checklist
                )
                point = point.model_copy(update={"payload": payload})
            batch.append(point)
            if len(batch) == batch_size:
                yield batch
                batch = []
        if batch:
            yield batch

    await publish_points(client, batches(), target, KNOWLEDGE_COLLECTION)
    return {
        "action": action,
        "review_metadata_updated": update_reviews,
        "manifest": target.model_dump(),
        "seconds": round(perf_counter() - started, 3),
    }
