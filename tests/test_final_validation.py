from datetime import date

from planner.amendments import ResolvedEvidence
from planner.evaluation import aggregate
from planner.knowledge import Evidence
from planner.ocr_audit import compare_text, records
from planner.retrieval_audit import coverage, lexical_analysis


def test_ocr_flags_missing_negative_and_changed_number():
    result = compare_text("Orders must not exceed 100.", "Orders must exceed 10.")
    assert result["negative_count_differs"]
    assert result["numbers_differ"]
    assert result["similarity"] < 1


def test_ocr_resume_keeps_complete_records_after_a_partial_write(tmp_path):
    journal = tmp_path / "journal.jsonl"
    first = b'{"document_id":"doc_01","page":1,"status":"compared"}\n'
    journal.write_bytes(first + b'{"document_id":"doc_01","pa')
    assert set(records(journal, recover_tail=True)) == {("doc_01", 1)}
    assert journal.read_bytes() == first


def test_evidence_groups_require_each_group_and_allow_alternatives():
    candidate = Evidence(
        chunk_id="fixture",
        document_id="doc_03",
        document_name="Example.pdf",
        page=2,
        page_basis="physical_pdf",
        issuer="Example",
        authority_rank=1,
        source_hash="example",
        document_status="current",
        content_type="operative_body",
        regulatory_status="candidate",
        text_source="pdf_text_layer",
        qa_status="human_approved",
        trusted_text="Mock text.",
    )
    row = {
        "key_points": [
            {
                "id": "S01.k01",
                "type": "plan",
                "weight": 1,
                "required_evidence_groups": [[("doc_03", 1), ("doc_03", 2)], [("doc_07", 1)]],
            }
        ]
    }
    left = ResolvedEvidence(candidate, "candidate", date(2026, 12, 9), (), ())
    right = ResolvedEvidence(
        candidate.model_copy(update={"document_id": "doc_07", "page": 1}),
        "candidate",
        date(2026, 12, 9),
        (),
        (),
    )
    assert coverage(row, [left])["key_point_evidence_coverage"] == 0
    assert coverage(row, [left, right])["key_point_evidence_coverage"] == 1


def test_local_analyzer_stays_within_the_typed_query_budget():
    analysis = lexical_analysis(
        "A workshop shares tools while teams manage stock. The cashier tracks supplies, "
        "and the supervisor registers deliveries. The editor writes notices."
    )
    assert 1 <= sum(len(item.queries) for item in analysis.elements) <= 8


def test_hallucination_without_claims_is_undefined_and_does_not_pass():
    row = {
        "id": "S01",
        "schema_valid": True,
        "gc_applicable": True,
        "kp": 1,
        "gc": 1,
        "st": 1,
        "quality": 1,
        "attempts": [],
        "cost_usd": 0,
        "judge_cost_usd": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }
    report = aggregate([row])
    assert report["raw_hallucination_rate"] is None
    assert report["final_hallucination_rate"] is None
    assert not report["gates"]["hallucination"]
