"""Offline chunking and atomic publication of complete or development indexes."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from collections import Counter
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict, dataclass
from importlib.metadata import version
from itertools import groupby
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid4, uuid5

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client import AsyncQdrantClient, models

from planner.documents import (
    OCR_OVERRIDES,
    InputError,
    LocalTools,
    Page,
    Source,
    digest,
    extract_pages,
    extraction_identity,
    load_qa_checklist,
    load_sources,
    normalize,
    validate_amendments,
)
from planner.embeddings import MAX_DENSE_TOKENS, LocalEmbeddings
from planner.knowledge import (
    DENSE_VECTOR_NAME,
    DENSE_VECTOR_SIZE,
    DEVELOPMENT_COLLECTION,
    INDEX_METADATA,
    INDEX_SCHEMA,
    KNOWLEDGE_COLLECTION,
    SPARSE_VECTOR_NAME,
    Evidence,
    IndexManifest,
    collection_manifest,
    fingerprint,
    published_manifest,
)

CHUNKER_VERSION = 2
REVIEW_METADATA_VERSION = 1
SECTION = re.compile(r"(?m)^\s*((?:\d+\.)+\d+[.)]?|[A-Z]\.\d+[.)]?)\s+")


@dataclass(frozen=True)
class ChunkConfig:
    tokens: int = 320
    overlap: int = 60

    def __post_init__(self) -> None:
        if not 0 <= self.overlap < self.tokens <= MAX_DENSE_TOKENS - 8:
            raise ValueError("Chunk size and overlap must fit the dense model input limit")


def page_chunks(
    page: Page, config: ChunkConfig, count_tokens: Callable[[str], int]
) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.tokens,
        chunk_overlap=config.overlap,
        length_function=lambda text: max(0, count_tokens(normalize(text)) - 2),
        keep_separator=True,
        strip_whitespace=True,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    records: list[Document] = []
    for group, ((kind, regulatory_status), segments) in enumerate(
        groupby(
            page.segments, key=lambda segment: (segment.content_type, segment.regulatory_status)
        )
    ):
        material = "\n".join(segment.text for segment in segments)
        previous_start = -1
        for trusted in splitter.split_text(material):
            # LangChain's start-index helper subtracts overlap as characters, even
            # when using a token length function. Locate each literal span here.
            offset = material.find(trusted, previous_start + 1)
            if offset < 0:
                raise InputError(
                    f"{page.source.id} page {page.number}: cannot locate a chunk in its source"
                )
            previous_start = offset
            retrieval = normalize(trusted)
            if not retrieval:
                continue
            if count_tokens(retrieval) > MAX_DENSE_TOKENS:
                raise InputError(f"{page.source.id} page {page.number}: chunk exceeds token limit")
            section = next(reversed(SECTION.findall(material[: offset + 1])), None)
            if match := SECTION.search(trusted):
                section = match.group(1).rstrip(".)")
            source = page.source
            chunk_id = fingerprint(
                [
                    source.id,
                    source.sha256,
                    page.number,
                    page.basis,
                    group,
                    offset,
                    page.text_source,
                    kind,
                    trusted,
                ]
            )
            evidence = Evidence(
                chunk_id=chunk_id,
                document_id=source.id,
                document_name=source.filename,
                page=page.number,
                printed_page_label=page.printed_label,
                page_basis=page.basis,
                section=section,
                issuer=source.issuer,
                authority_rank=source.authority_rank,
                source_hash=source.sha256,
                document_status=source.status,
                source_date=source.date,
                source_date_kind=source.date_kind,
                source_effective_date=source.effective_date,
                source_review_status=source.review_status,
                content_type=kind,
                regulatory_status=regulatory_status,
                text_source="pdf_ruled_table" if kind == "table" else page.text_source,
                qa_status=page.qa_status,
                trusted_text=trusted,
            )
            records.append(
                Document(
                    id=chunk_id,
                    page_content=retrieval,
                    metadata=evidence.model_dump(exclude={"score"}),
                )
            )
    return records


def point_id(chunk_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"nubra:chunk:{chunk_id}"))


@dataclass(frozen=True)
class CorpusPaths:
    raw: Path = Path("data/raw")
    manifest: Path = Path("config/corpus_manifest.yaml")
    amendments: Path = Path("config/amendments.yaml")
    checklist: Path = Path("page_qa_review.csv")
    output: Path = Path("data/processed")


@dataclass(frozen=True)
class CorpusPlan:
    sources: list[Source]
    converted: dict[str, Path]
    document_blockers: dict[str, str]
    checklist: dict[tuple[str, int], dict[str, str]]
    tools: LocalTools
    input_identity: dict


def source_layout(sources: list[Source]) -> str:
    return fingerprint(
        [(row.id, row.filename, row.sha256, row.document_type, row.page_count) for row in sources]
    )


def review_identity(paths: CorpusPaths, sources: list[Source]) -> dict:
    return {
        "corpus_manifest_sha256": digest(paths.manifest),
        "amendments_sha256": validate_amendments(paths.amendments, sources),
        "page_qa_checklist_sha256": digest(paths.checklist),
        "review_metadata_version": REVIEW_METADATA_VERSION,
        "source_layout": source_layout(sources),
    }


def chunker_identity(config: ChunkConfig) -> dict:
    return {
        **asdict(config),
        "version": CHUNKER_VERSION,
        "splitter_version": version("langchain-text-splitters"),
    }


def review_payload(payload: dict, source: Source, checklist: dict[tuple[str, int], dict]) -> dict:
    page = checklist.get((source.id, payload["page"]), {})
    return {
        **payload,
        "document_status": source.status,
        "issuer": source.issuer,
        "authority_rank": source.authority_rank,
        "source_date": source.date,
        "source_date_kind": source.date_kind,
        "source_effective_date": source.effective_date,
        "source_review_status": source.review_status,
        "source_reviewer": source.reviewer,
        "source_review_date": source.review_date,
        "page_review_status": page.get("status"),
        "page_reviewer": page.get("reviewer") or None,
        "page_review_date": page.get("review_date") or None,
    }


def prepare_plan(
    paths: CorpusPaths, config: ChunkConfig, embedder: LocalEmbeddings, ocr_mode: str
) -> CorpusPlan:
    sources = load_sources(paths.raw, paths.manifest)
    reviews = review_identity(paths, sources)
    checklist = load_qa_checklist(paths.checklist)
    tools = LocalTools.discover()
    converted = {}
    blocked = {}
    for source in sources:
        if Path(source.filename).suffix.lower() == ".docx":
            try:
                converted[source.id] = tools.convert(source, paths.raw, paths.output)
            except InputError as exc:
                blocked[source.id] = str(exc)
    identity = {
        **reviews,
        "source_hashes": {source.id: source.sha256 for source in sources},
        "converted_sha256": {doc: digest(path) for doc, path in converted.items()},
        "document_blockers": blocked,
        "extraction": extraction_identity(tools, ocr_mode),
        "chunker": chunker_identity(config),
        "embedding": embedder.identity(),
        "metadata_schema_version": INDEX_SCHEMA,
    }
    return CorpusPlan(sources, converted, blocked, checklist, tools, identity)


def prepare_pages(paths: CorpusPaths, plan: CorpusPlan, ocr_mode: str) -> list[Page]:
    pages: list[Page] = []
    for ordinal, source in enumerate(plan.sources, 1):
        if source.id in plan.document_blockers:
            continue
        print(
            f"Indexing: extracting document {ordinal}/{len(plan.sources)} ({source.id})",
            file=sys.stderr,
            flush=True,
        )
        path = plan.converted.get(source.id, paths.raw / source.filename)
        pages.extend(extract_pages(source, path, plan.tools, plan.checklist, ocr_mode))
    return pages


def write_json(path: Path, rows: object, *, jsonl: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        if jsonl:
            for row in rows:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        else:
            json.dump(rows, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    temporary.replace(path)


async def publish_alias(client: AsyncQdrantClient, alias: str, collection: str) -> None:
    existing = await client.get_aliases()
    actions = []
    if any(item.alias_name == alias for item in existing.aliases):
        actions.append(
            models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=alias))
        )
    actions.append(
        models.CreateAliasOperation(
            create_alias=models.CreateAlias(alias_name=alias, collection_name=collection)
        )
    )
    if not await client.update_collection_aliases(change_aliases_operations=actions):
        raise RuntimeError("Qdrant did not publish the alias")


async def publish_points(
    client: AsyncQdrantClient,
    batches: AsyncIterator[list[models.PointStruct]],
    manifest: IndexManifest,
    alias: str,
) -> None:
    collection = manifest.collection
    if not await client.create_collection(
        collection,
        vectors_config={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=DENSE_VECTOR_SIZE,
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: models.SparseVectorParams(modifier=models.Modifier.IDF),
        },
    ):
        raise RuntimeError("Qdrant did not create the staging collection")
    for field, field_type in (
        ("document_id", models.PayloadSchemaType.KEYWORD),
        ("page", models.PayloadSchemaType.INTEGER),
        ("content_type", models.PayloadSchemaType.KEYWORD),
        ("regulatory_status", models.PayloadSchemaType.KEYWORD),
    ):
        await client.create_payload_index(collection, field, field_schema=field_type, wait=True)
    async for points in batches:
        update = await client.upsert(collection, points, wait=True)
        if update.status != models.UpdateStatus.COMPLETED:
            raise RuntimeError("Qdrant did not finish a staging upsert")
    if (await client.count(collection, exact=True)).count != manifest.point_count:
        raise RuntimeError("Staging collection failed exact point-count validation")
    if not await client.update_collection(
        collection, metadata={INDEX_METADATA: manifest.model_dump(mode="json")}
    ):
        raise RuntimeError("Qdrant did not store the completion manifest")
    if collection_manifest(await client.get_collection(collection)) != manifest:
        raise RuntimeError("Staging collection failed manifest or vector validation")
    await publish_alias(client, alias, collection)


async def build_index(
    client: AsyncQdrantClient,
    embedder: LocalEmbeddings,
    chunks: list[Document],
    manifest: IndexManifest,
    alias: str,
    batch_size: int,
) -> None:
    async def embedded_batches() -> AsyncIterator[list[models.PointStruct]]:
        for offset in range(0, len(chunks), batch_size):
            batch = chunks[offset : offset + batch_size]
            vectors = await asyncio.to_thread(
                embedder.passage_batch, [chunk.page_content for chunk in batch]
            )
            yield [
                models.PointStruct(
                    id=point_id(chunk.metadata["chunk_id"]),
                    vector={DENSE_VECTOR_NAME: dense, SPARSE_VECTOR_NAME: sparse},
                    payload={**chunk.metadata, "retrieval_text": chunk.page_content},
                )
                for chunk, (dense, sparse) in zip(batch, vectors, strict=True)
            ]

    await publish_points(client, embedded_batches(), manifest, alias)


async def ingest(
    client: AsyncQdrantClient,
    embedder: LocalEmbeddings,
    paths: CorpusPaths,
    config: ChunkConfig,
    *,
    ocr_mode: str = "review",
    batch_size: int = 24,
) -> dict:
    if batch_size < 1:
        raise ValueError("Embedding batch size must be positive")
    started = perf_counter()
    plan = await asyncio.to_thread(prepare_plan, paths, config, embedder, ocr_mode)
    for alias in (KNOWLEDGE_COLLECTION, DEVELOPMENT_COLLECTION):
        existing = await published_manifest(client, alias)
        if existing and existing.inputs.get("plan") == plan.input_identity:
            return {
                "action": "unchanged",
                "alias": alias,
                "manifest": existing.model_dump(),
                "seconds": round(perf_counter() - started, 3),
            }
    pages = await asyncio.to_thread(prepare_pages, paths, plan, ocr_mode)
    print(f"Indexing: chunking {len(pages)} extracted pages", file=sys.stderr, flush=True)
    unresolved_overrides = sorted(
        [page.source.id, page.number]
        for page in pages
        if (page.source.id, page.number) in OCR_OVERRIDES and page.text_source == "quarantined"
    )
    is_complete = not plan.document_blockers and not unresolved_overrides
    chunks = await asyncio.to_thread(
        lambda: [
            chunk for page in pages for chunk in page_chunks(page, config, embedder.token_count)
        ]
    )
    if not chunks or len({record.id for record in chunks}) != len(chunks):
        raise InputError("Chunking produced an empty index or duplicate chunk IDs")
    sources = {source.id: source for source in plan.sources}
    for chunk in chunks:
        chunk.metadata = review_payload(
            chunk.metadata, sources[chunk.metadata["document_id"]], plan.checklist
        )
    report = {
        "documents": len({page.source.id for page in pages}),
        "page_counts": dict(Counter(page.basis for page in pages)),
        "ocr": dict(Counter(page.report["ocr_status"] for page in pages)),
        "empty_pages": sum(not page.segments for page in pages),
        "ruled_tables": sum(page.layout["ruled_tables"] for page in pages),
        "chunk_statuses": dict(Counter(chunk.metadata["regulatory_status"] for chunk in chunks)),
        "chunk_content_types": dict(Counter(chunk.metadata["content_type"] for chunk in chunks)),
        "unresolved_overrides": unresolved_overrides,
        "document_blockers": plan.document_blockers,
    }
    inputs = {
        "plan": plan.input_identity,
        "summary": report,
        "extraction_decisions": fingerprint([page.report for page in pages]),
        "chunk_ids": fingerprint([record.id for record in chunks]),
    }
    identity = fingerprint(inputs)
    manifest = IndexManifest(
        fingerprint=identity,
        collection=f"{KNOWLEDGE_COLLECTION}_{identity[:16]}_{uuid4().hex[:12]}",
        complete=is_complete,
        point_count=len(chunks),
        inputs=inputs,
    )
    alias = KNOWLEDGE_COLLECTION if is_complete else DEVELOPMENT_COLLECTION
    output = paths.output / "runs" / identity
    write_json(output / "page_qa.jsonl", (page.report for page in pages), jsonl=True)
    write_json(
        output / "pages.jsonl",
        (
            {
                "document_id": page.source.id,
                "document_name": page.source.filename,
                "source_hash": page.source.sha256,
                "page": page.number,
                "printed_page_label": page.printed_label,
                "page_basis": page.basis,
                "original_text": page.original_text,
                "qa_status": page.qa_status,
                "text_source": page.text_source,
                "layout": page.layout,
            }
            for page in pages
        ),
        jsonl=True,
    )
    print(f"Indexing: encoding and publishing {len(chunks)} chunks", file=sys.stderr, flush=True)
    await build_index(client, embedder, chunks, manifest, alias, batch_size)
    write_json(output / "index_manifest.json", manifest.model_dump(mode="json"))
    return {
        "action": "published",
        "alias": alias,
        "manifest": manifest.model_dump(),
        "seconds": round(perf_counter() - started, 3),
    }
