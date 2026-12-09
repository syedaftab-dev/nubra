import hashlib
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_yaml_and_source_manifest() -> None:
    raw = ROOT / "data" / "raw"
    with (ROOT / "config" / "corpus_manifest.yaml").open(encoding="utf-8") as stream:
        manifest = yaml.safe_load(stream)
    with (ROOT / "config" / "amendments.yaml").open(encoding="utf-8") as stream:
        registry = yaml.safe_load(stream)

    documents = manifest["documents"]
    ids = {doc["id"] for doc in documents}
    assert len(ids) == len(documents) == manifest["document_count"] == 16
    assert all(doc.get("review_status") for doc in documents)
    assert registry["review_status"]
    for entry in registry["amendments"]:
        assert {entry["source"], entry["target"]} <= ids
        assert entry["review_status"]
    for conflict in registry["conflicts"]:
        assert {anchor["document_id"] for anchor in conflict["anchors"]} <= ids
        assert conflict["review_status"]

    if not raw.is_dir():
        pytest.skip("Supplied corpus is a local artifact")
    filenames = {doc["filename"] for doc in documents}
    assert filenames == {path.name for path in raw.iterdir() if path.is_file()}
    assert len(filenames) == len(documents)
    assert sum(name.lower().endswith(".pdf") for name in filenames) == 14
    assert sum(name.lower().endswith(".docx") for name in filenames) == 2
    for doc in documents:
        path = raw / doc["filename"]
        assert path.stat().st_size == doc["size_bytes"], doc["id"]
        with path.open("rb") as source:
            assert hashlib.file_digest(source, "sha256").hexdigest() == doc["sha256"], doc["id"]


def test_local_evaluation_jsonl_and_provenance() -> None:
    root = ROOT / "eval"
    if not root.is_dir():
        pytest.skip("Evaluation datasets are local artifacts")

    seen_scenarios: set[str] = set()
    seen_points: set[str] = set()
    for filename, expected_count in (("scenarios.jsonl", 22), ("holdout.jsonl", 4)):
        with (root / filename).open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        assert len(rows) == expected_count
        for row in rows:
            scenario_id = row["id"]
            assert scenario_id not in seen_scenarios, scenario_id
            seen_scenarios.add(scenario_id)
            assert row["key_points"]
            for record in (row, *row["key_points"]):
                item_id = record["id"]
                for field in ("review_status", "human_review_status", "review_method"):
                    assert isinstance(record.get(field), str) and record[field], (item_id, field)
            for point in row["key_points"]:
                point_id = point["id"]
                assert point_id not in seen_points, point_id
                seen_points.add(point_id)
