import gzip
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from qdrant_client import models

from planner import bootstrap as boot
from planner.documents import Source, digest
from planner.indexer import ChunkConfig, CorpusPaths, publish_points
from planner.knowledge import DENSE_VECTOR_NAME, SPARSE_VECTOR_NAME, IndexManifest, fingerprint


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    raw_pdf = raw / "document.pdf"
    raw_pdf.write_bytes(b"synthetic PDF fixture")
    source = Source(
        id="doc_01",
        filename=raw_pdf.name,
        issuer="Fixture",
        authority_rank=1,
        sha256=digest(raw_pdf),
        size_bytes=raw_pdf.stat().st_size,
        page_count=10,
        status="current",
        document_type="circular",
    )
    point = models.PointStruct(
        id=boot.point_id("a" * 64),
        vector={
            DENSE_VECTOR_NAME: [1.0, *([0.0] * 383)],
            SPARSE_VECTOR_NAME: models.SparseVector(indices=[12], values=[0.5]),
        },
        payload={
            "chunk_id": "a" * 64,
            "document_id": source.id,
            "document_name": source.filename,
            "source_hash": source.sha256,
            "source_review_status": "pending_human",
            "page": 4,
            "page_basis": "physical_pdf",
            "issuer": "Fixture",
            "authority_rank": 1,
            "document_status": "current",
            "content_type": "operative_body",
            "regulatory_status": "review_required",
            "text_source": "rendered_page_ocr",
            "qa_status": "ocr_override_pending_human",
            "trusted_text": "Fixture  quotation text",
            "retrieval_text": "Fixture quotation text",
        },
    )
    reviews = {
        "source_layout": boot.source_layout([source]),
        "review_metadata_version": 1,
        "corpus_manifest_sha256": "same",
        "page_qa_checklist_sha256": "old",
    }
    vector_plan = {
        "source_hashes": {source.id: source.sha256},
        "metadata_schema_version": 1,
        "embedding": {"dense": "fixture"},
        "extraction": {"ocr_mode": "review"},
    }
    inputs = {
        "plan": {
            **reviews,
            **vector_plan,
            "converted_sha256": {},
            "document_blockers": {},
        }
    }
    identity = fingerprint(inputs)
    manifest = IndexManifest(
        fingerprint=identity,
        inputs=inputs,
        complete=True,
        point_count=1,
        collection=f"nubra_regulatory_{identity[:16]}_original",
    )
    current = boot.BootstrapInputs({source.id: source}, reviews, vector_plan)
    monkeypatch.setattr(boot, "load_sources", Mock(return_value=[source]))
    monkeypatch.setattr(boot, "wait_for_qdrant", AsyncMock())
    monkeypatch.setattr(boot, "current_inputs", Mock(return_value=current))
    monkeypatch.setattr(boot, "load_qa_checklist", Mock(return_value={}))
    monkeypatch.setattr(boot, "published_manifest", AsyncMock(return_value=manifest))
    monkeypatch.setattr(boot, "scroll_points", lambda *_: make_points(point))
    return CorpusPaths(raw=raw, output=tmp_path), tmp_path / "fixture.gz", point, manifest, current


async def make_points(point):
    yield point


@pytest.mark.asyncio
async def test_artifact_round_trip_and_repeated_bootstrap_skip_embedding(snapshot, monkeypatch):
    paths, artifact, point, manifest, current = snapshot
    client = Mock()
    embedder = Mock()
    await boot.export_index(client, paths, artifact)
    original, restored = boot.read_artifact(artifact, current)
    assert original == manifest
    assert restored == [point]
    monkeypatch.setattr(boot, "published_manifest", AsyncMock(return_value=None))

    async def publish(_client, batches, target, alias):
        assert [item async for batch in batches for item in batch] == [point]
        assert target.fingerprint == manifest.fingerprint
        assert target.collection != manifest.collection
        assert alias == boot.KNOWLEDGE_COLLECTION

    monkeypatch.setattr(boot, "publish_points", AsyncMock(side_effect=publish))
    assert (await boot.bootstrap(client, embedder, paths, ChunkConfig(), artifact))["action"] == (
        "artifact_restored"
    )
    monkeypatch.setattr(boot, "published_manifest", AsyncMock(return_value=manifest))
    assert (await boot.bootstrap(client, embedder, paths, ChunkConfig(), artifact))["action"] == (
        "unchanged"
    )
    assert boot.publish_points.await_count == 1
    embedder.passage_batch.assert_not_called()


def test_legacy_layout_requires_the_exact_original_manifest(snapshot):
    _, _, _, manifest, current = snapshot
    plan = {key: value for key, value in manifest.inputs["plan"].items() if key != "source_layout"}
    legacy = manifest.model_copy(update={"inputs": {"plan": plan}})
    assert boot.compatible(legacy, current, None)
    plan["corpus_manifest_sha256"] = "different"
    assert not boot.compatible(legacy, current, None)


@pytest.mark.asyncio
async def test_artifact_refuses_mismatched_checksum(snapshot):
    paths, artifact, _, _, current = snapshot
    await boot.export_index(Mock(), paths, artifact)
    records = gzip.decompress(artifact.read_bytes()).splitlines(keepends=True)
    records[-1] = boot.line({"sha256": "0" * 64})
    artifact.write_bytes(gzip.compress(b"".join(records)))
    with pytest.raises(boot.ArtifactError, match="checksum"):
        boot.read_artifact(artifact, current)


@pytest.mark.asyncio
async def test_metadata_refresh_preserves_vectors_and_ocr_provenance(snapshot, monkeypatch):
    paths, artifact, point, manifest, current = snapshot
    source = current.sources["doc_01"].model_copy(
        update={
            "review_status": "human_approved",
            "reviewer": "Reviewer",
            "review_date": "2026-12-10",
        }
    )
    current = boot.BootstrapInputs(
        {source.id: source},
        {**current.reviews, "page_qa_checklist_sha256": "new"},
        current.vector_plan,
    )
    monkeypatch.setattr(boot, "current_inputs", Mock(return_value=current))
    monkeypatch.setattr(
        boot,
        "load_qa_checklist",
        Mock(
            return_value={
                (source.id, 4): {
                    "status": "human_approved",
                    "reviewer": "Reviewer",
                    "review_date": "2026-12-10",
                },
            }
        ),
    )

    async def publish(_client, batches, target, _alias):
        [updated] = [item async for batch in batches for item in batch]
        assert updated.id == point.id and updated.vector == point.vector
        assert updated.payload["trusted_text"] == point.payload["trusted_text"]
        assert updated.payload["qa_status"] == "ocr_override_pending_human"
        assert updated.payload["regulatory_status"] == "review_required"
        assert updated.payload["page_review_status"] == "human_approved"
        assert updated.payload["source_review_status"] == "human_approved"
        assert updated.payload["page"] == 4
        assert target.inputs["vector_origin_fingerprint"] == manifest.fingerprint
        assert target.fingerprint != manifest.fingerprint

    monkeypatch.setattr(boot, "publish_points", AsyncMock(side_effect=publish))
    embedder = Mock()
    result = await boot.bootstrap(Mock(), embedder, paths, ChunkConfig(), artifact)
    assert result["action"] == "metadata_synchronized"
    embedder.passage_batch.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["missing", "stale", "corrupt"])
async def test_full_ingestion_fallback_for_invalid_or_absent_artifact(
    snapshot, monkeypatch, problem
):
    paths, artifact, _, _, current = snapshot
    if problem == "stale":
        await boot.export_index(Mock(), paths, artifact)
        current.vector_plan["embedding"] = {"dense": "different"}
    if problem == "corrupt":
        artifact.write_bytes(b"corrupt")
    monkeypatch.setattr(boot, "published_manifest", AsyncMock(return_value=None))
    full = AsyncMock(return_value={"alias": boot.KNOWLEDGE_COLLECTION, "seconds": Decimal(1)})
    monkeypatch.setattr(boot, "ingest", full)
    result = await boot.bootstrap(Mock(), Mock(), paths, ChunkConfig(), artifact)
    assert result["action"] == "full_ingestion"
    assert result["fallback_reason"]
    full.assert_awaited_once()


@pytest.mark.asyncio
async def test_incomplete_upload_cannot_replace_published_alias(snapshot):
    _, _, point, manifest, _ = snapshot
    client = AsyncMock()
    client.create_collection.return_value = True
    client.upsert.return_value = models.UpdateResult(
        operation_id=1, status=models.UpdateStatus.ACKNOWLEDGED
    )

    async def batches():
        yield [point]

    with pytest.raises(RuntimeError, match="staging upsert"):
        await publish_points(client, batches(), manifest, boot.KNOWLEDGE_COLLECTION)
    client.update_collection_aliases.assert_not_awaited()
