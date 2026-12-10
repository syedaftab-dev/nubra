from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pymupdf
import pytest
import yaml
from qdrant_client import models

from planner.documents import (
    InputError,
    LocalTools,
    Segment,
    Source,
    classify_pdf_line,
    digest,
    extract_pages,
    normalize,
)
from planner.embeddings import validated_dense
from planner.indexer import (
    ChunkConfig,
    CorpusPaths,
    build_index,
    ingest,
    page_chunks,
    point_id,
)
from planner.knowledge import (
    DENSE_VECTOR_NAME,
    INDEX_METADATA,
    KNOWLEDGE_COLLECTION,
    SPARSE_VECTOR_NAME,
    Evidence,
    IndexManifest,
    fingerprint,
)
from planner.retrieval import EvidenceFilter, Retriever
from planner.retrieval_eval import evaluate, read_scenarios, score_scenario


@pytest.fixture
def pdf(tmp_path: Path) -> tuple[Path, Source]:
    path = tmp_path / "fixture.pdf"
    with pymupdf.open() as document:
        for index in range(4):
            page = document.new_page()
            page.insert_text((60, 60), f"2.{index + 1} The fee would require registration.")
        document.set_page_labels(
            [{"startpage": 0, "prefix": "A-", "style": "D", "firstpagenum": 1}]
        )
        document.save(path)
    return path, Source(
        id="doc_03",
        filename=path.name,
        issuer="test",
        authority_rank=2,
        sha256=digest(path),
        size_bytes=path.stat().st_size,
        page_count=4,
        status="fixture",
        document_type="circular",
    )


def tokens(text: str) -> int:
    return len(text.split()) + 2


def test_page_provenance_and_stable_chunk_ids(pdf: tuple[Path, Source]) -> None:
    path, source = pdf
    pages = extract_pages(source, path, LocalTools(None, None, None, None), {}, "none")
    assert [page.number for page in pages] == [1, 2, 3, 4]
    assert pages[0].printed_label == "A-1"
    assert pages[0].layout["line_boxes"]
    chunks = page_chunks(pages[0], ChunkConfig(), tokens)
    assert chunks == page_chunks(pages[0], ChunkConfig(), tokens)
    chunk = chunks[0]
    hit = Evidence.model_validate(chunk.metadata)
    assert hit.source_hash == source.sha256
    assert hit.document_name == path.name
    assert hit.section == "2.1"
    assert hit.page == 1 and hit.page_basis == "physical_pdf"
    assert hit.trusted_text.startswith("2.1")
    assert point_id(hit.chunk_id) == point_id(hit.chunk_id)
    assert point_id(hit.chunk_id) != point_id("different")


def test_ocr_supersedes_known_hidden_layer(pdf: tuple[Path, Source]) -> None:
    path, source = pdf
    ocr = Mock(spec=LocalTools, ocr_version="fixture")
    ocr.render_ocr.return_value = "2.3 The client wouldn't require registration. Limit: 10 OPS."
    pages = extract_pages(source, path, ocr, {}, "review")
    page = pages[2]
    assert page.report["visible_negative_detected"] is True
    assert "would require" in page.original_text
    hit = Evidence.model_validate(page_chunks(page, ChunkConfig(), tokens)[0].metadata)
    assert "wouldn't require" in hit.trusted_text
    assert "would require" not in hit.trusted_text
    assert hit.text_source == "rendered_page_ocr"
    assert hit.regulatory_status == "review_required"
    ocr.render_ocr.return_value = "The client would require registration."
    assert not extract_pages(source, path, ocr, {}, "review")[2].segments


def test_overlapping_token_chunks_carry_their_source_section(pdf: tuple[Path, Source]) -> None:
    path, source = pdf
    page = extract_pages(source, path, LocalTools(None, None, None, None), {}, "none")[0]
    text = "9.1 " + " ".join(f"word{number}" for number in range(100))
    page = replace(page, segments=[Segment(text, "operative_body", "candidate")])
    chunks = page_chunks(page, ChunkConfig(24, 8), tokens)
    assert len(chunks) > 4
    assert {chunk.metadata["section"] for chunk in chunks} == {"9.1"}
    assert len({chunk.id for chunk in chunks}) == len(chunks)


def test_preprocessing_preserves_negatives_and_classifies_history(pdf: tuple[Path, Source]) -> None:
    _, source = pdf
    assert (
        normalize("2.1   must not ﬁle\nRs. 1,000 at 10%") == "2.1 must not file\nRs. 1,000 at 10%"
    )
    ra = source.model_copy(update={"id": "doc_14"})
    assert classify_pdf_line(ra, "1 Substituted by", 8, 11) == ("footnote_history", "non_operative")
    assert classify_pdf_line(ra, "4.1 Duty", 11, 11) == ("operative_body", "candidate")
    rev = source.model_copy(update={"id": "doc_16"})
    assert classify_pdf_line(rev, "Text", 11, 11) == ("revision_marked", "non_operative")


@pytest.mark.parametrize("problem", ["missing", "corrupt", "encrypted"])
def test_invalid_pdf_input(pdf: tuple[Path, Source], tmp_path: Path, problem: str) -> None:
    _, source = pdf
    path = tmp_path / f"{problem}.pdf"
    if problem == "corrupt":
        path.write_bytes(b"not a PDF")
    elif problem == "encrypted":
        with pymupdf.open() as document:
            document.new_page()
            document.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="protected")
    with pytest.raises(
        InputError, match="encrypted" if problem == "encrypted" else "missing or corrupt"
    ):
        extract_pages(source, path, LocalTools(None, None, None, None), {}, "none")


def test_fresh_conversion_canonicalizes_pdf_metadata(
    pdf: tuple[Path, Source], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, source = pdf
    source = source.model_copy(update={"filename": "fixture.docx"})

    def convert(arguments: list[str], **_kwargs):
        target = Path(arguments[arguments.index("--outdir") + 1]) / "fixture.pdf"
        with pymupdf.open() as fixture:
            fixture.new_page().insert_text((50, 50), "Stable source passage")
            fixture.save(target)

    monkeypatch.setattr("planner.documents.subprocess.run", convert)
    tools = LocalTools("fixture", "fixture-converter", None, None)
    first = tools.convert(source, tmp_path, tmp_path / "first")
    second = tools.convert(source, tmp_path, tmp_path / "second")
    assert first.read_bytes() == second.read_bytes()


def test_dense_dimensions() -> None:
    assert len(validated_dense([1] * 384)) == 384
    with pytest.raises(ValueError):
        validated_dense([1] * 383)
    with pytest.raises(ValueError):
        validated_dense([1] * 383 + [float("nan")])


def publication_mock(manifest: IndexManifest) -> AsyncMock:
    client = AsyncMock()
    client.create_collection.return_value = True
    client.upsert.return_value = SimpleNamespace(status=models.UpdateStatus.COMPLETED)
    client.count.return_value = models.CountResult(count=manifest.point_count)
    client.update_collection.return_value = True
    client.get_collection.return_value = SimpleNamespace(
        config=SimpleNamespace(
            metadata={INDEX_METADATA: manifest.model_dump()},
            params=models.CollectionParams(
                vectors={
                    DENSE_VECTOR_NAME: models.VectorParams(
                        size=384, distance=models.Distance.COSINE
                    )
                },
                sparse_vectors={
                    SPARSE_VECTOR_NAME: models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            ),
        )
    )
    client.get_aliases.return_value = models.CollectionsAliasesResponse(
        aliases=[
            models.AliasDescription(alias_name=KNOWLEDGE_COLLECTION, collection_name="old"),
        ]
    )
    client.update_collection_aliases.return_value = True
    return client


@pytest.mark.asyncio
async def test_publication_config_and_failure(pdf: tuple[Path, Source]) -> None:
    path, source = pdf
    pages = extract_pages(source, path, LocalTools(None, None, None, None), {}, "none")
    chunks = page_chunks(pages[0], ChunkConfig(), tokens)
    identity = fingerprint({"test": True})
    manifest = IndexManifest(
        fingerprint=identity,
        collection=f"{KNOWLEDGE_COLLECTION}_{identity[:16]}_new",
        complete=True,
        point_count=len(chunks),
        inputs={"test": True},
    )
    client = publication_mock(manifest)
    embedder = Mock()
    embedder.passage_batch.return_value = [
        ([1.0] * 384, models.SparseVector(indices=[1], values=[1]))
    ]
    await build_index(client, embedder, chunks, manifest, KNOWLEDGE_COLLECTION, 10)
    config = client.create_collection.await_args.kwargs
    assert config["vectors_config"][DENSE_VECTOR_NAME].distance == models.Distance.COSINE
    assert config["sparse_vectors_config"][SPARSE_VECTOR_NAME].modifier == models.Modifier.IDF
    assert client.upsert.await_args.args[1][0].id == point_id(chunks[0].id)
    actions = client.update_collection_aliases.await_args.kwargs["change_aliases_operations"]
    assert len(actions) == 2 and actions[0].delete_alias.alias_name == KNOWLEDGE_COLLECTION
    client.update_collection_aliases.reset_mock()
    client.count.return_value = models.CountResult(count=0)
    with pytest.raises(RuntimeError, match="point-count"):
        await build_index(client, embedder, chunks, manifest, KNOWLEDGE_COLLECTION, 10)
    client.update_collection_aliases.assert_not_awaited()
    client.delete_collection.assert_not_awaited()
    client.count.return_value = models.CountResult(count=manifest.point_count)
    client.update_collection_aliases.return_value = False
    with pytest.raises(RuntimeError, match="did not publish"):
        await build_index(client, embedder, chunks, manifest, KNOWLEDGE_COLLECTION, 10)
    assert (await client.get_aliases()).aliases[0].collection_name == "old"
    client.delete_collection.assert_not_awaited()


@pytest.mark.asyncio
async def test_reingestion_and_evaluation_isolation(
    pdf: tuple[Path, Source],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path, source = pdf
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(yaml.safe_dump({"documents": [source.model_dump()], "document_count": 1}))
    amendments = tmp_path / "amendments.yaml"
    amendments.write_text("amendments: []\nconflicts: []\n")
    checklist = tmp_path / "pages.csv"
    checklist.write_text("document_id,page,issue,status,recommended_action\n")
    (tmp_path / "scenarios.jsonl").write_text('{"answer":"SENTINEL_EVALUATION_ANSWER"}\n')
    paths = CorpusPaths(path.parent, manifest, amendments, checklist, tmp_path / "derived")
    client = AsyncMock()
    embedder = Mock()
    embedder.token_count.side_effect = tokens
    embedder.identity.return_value = {"fixture": "v1"}
    saved = None

    async def active(_client, alias):
        return saved if alias.endswith("_dev") else None

    async def publish(_client, _embeddings, chunks, version_manifest, _alias, _batch):
        nonlocal saved
        assert all("SENTINEL_EVALUATION_ANSWER" not in part.page_content for part in chunks)
        saved = version_manifest

    build = AsyncMock(side_effect=publish)
    monkeypatch.setattr("planner.indexer.published_manifest", active)
    monkeypatch.setattr("planner.indexer.build_index", build)
    first = await ingest(client, embedder, paths, ChunkConfig(), ocr_mode="none")
    repeat = await ingest(client, embedder, paths, ChunkConfig(), ocr_mode="none")
    assert repeat["action"] == "unchanged"
    assert repeat["manifest"] == first["manifest"]
    build.assert_awaited_once()
    altered = await ingest(client, embedder, paths, ChunkConfig(300, 60), ocr_mode="none")
    assert altered["manifest"]["fingerprint"] != first["manifest"]["fingerprint"]
    assert build.await_count == 2


@pytest.fixture
def evidence(pdf: tuple[Path, Source]) -> Evidence:
    path, source = pdf
    page = extract_pages(source, path, LocalTools(None, None, None, None), {}, "none")[0]
    return Evidence.model_validate(page_chunks(page, ChunkConfig(), tokens)[0].metadata)


@pytest.mark.asyncio
async def test_retrieval_modes_and_query_deduplication(evidence: Evidence) -> None:
    client = AsyncMock()
    client.query_points.return_value = SimpleNamespace(
        points=[
            SimpleNamespace(payload=evidence.model_dump(), score=0.75),
        ]
    )
    embedder = Mock()
    embedder.query = AsyncMock(
        return_value=([1.0] * 384, models.SparseVector(indices=[1], values=[1]))
    )
    retriever = Retriever(client, embedder)
    filters = EvidenceFilter(document_id=evidence.document_id, page=1)
    for mode in ("dense", "sparse", "hybrid"):
        found = await retriever.search("query", mode=mode, filters=filters)
        assert found[0].chunk_id == evidence.chunk_id
        args = client.query_points.await_args.kwargs
        assert args["query_filter"].must[0].key == "document_id"
        if mode == "hybrid":
            assert args["query"].fusion == models.Fusion.RRF
            assert [req.using for req in args["prefetch"]] == [
                DENSE_VECTOR_NAME,
                SPARSE_VECTOR_NAME,
            ]
        else:
            assert args["using"] == mode
    assert len(await retriever.search_many(["same", "same", "other"])) == 1


@pytest.mark.asyncio
async def test_recall_denominator_and_no_gold_query(evidence: Evidence, tmp_path: Path) -> None:
    row = {
        "id": "S01",
        "scenario": "input query",
        "key_points": [
            {
                "type": "plan",
                "text": "SECRET GOLD",
                "acceptable_citations": [[evidence.document_id, 1], [evidence.document_id, 2]],
            }
        ],
    }
    historic = evidence.model_copy(update={"regulatory_status": "non_operative", "page": 2})
    assert score_scenario(row, [evidence, evidence, historic])["recall"] == 0.5
    retriever = AsyncMock()
    retriever.search.return_value = [evidence, historic]
    result = await evaluate(retriever, [row])
    assert result["modes"]["hybrid"]["macro_recall"] == 0.5
    assert all(call.args[0] == "input query" for call in retriever.search.await_args_list)
    with pytest.raises(ValueError, match="optimization"):
        read_scenarios(tmp_path / "holdout.jsonl")
