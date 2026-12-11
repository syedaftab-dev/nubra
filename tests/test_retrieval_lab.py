from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_amendment_planner import AS_OF, chunk, resolver, state

from planner.citations import validate_citations
from planner.pipeline import _sparse_page_context
from planner.planning import UnverifiedPlanDraft
from planner.verification import probe_gaps
from scripts.retrieval_lab import evidence_metrics, paired_interval, shingles, support_sets


def test_support_sets_distinguish_joint_requirements_from_alternatives():
    a, b, c = ("doc_01", 2), ("doc_02", 1), ("doc_03", 4)
    assert support_sets({"acceptable_citations": [a, b]}) == [{a}, {b}]
    assert support_sets({"acceptable_support_sets": [[a, b], [c]]}) == [{a, b}, {c}]
    assert support_sets({"required_evidence_groups": [[a, b], [c]]}) == [{a, c}, {b, c}]


def test_authority_and_joint_support_gate_the_strict_metric():
    a, b = ("doc_01", 2), ("doc_02", 1)
    row = {
        "key_points": [
            {"id": "S01.k01", "weight": 1, "type": "plan", "acceptable_support_sets": [[a, b]]}
        ],
        "expect": {"must_rely_on": ["doc_01", "doc_02"]},
    }
    hits = [SimpleNamespace(document_id=doc, page=page) for doc, page in (a, b)]
    lab = SimpleNamespace(hits=hits, tokens=[100, 80], clean=["a", "b"])
    blocked = evidence_metrics(row, lab, [0, 1], ["candidate", "superseded"])
    assert blocked["strict_weighted_coverage"] == 0
    assert blocked["soft_weighted_coverage"] == 0.5
    assert blocked["token_waste"] == 80
    assert not blocked["joint_authority_documents"]
    supported = evidence_metrics(row, lab, [0, 1], ["candidate", "candidate"])
    assert supported["strict_weighted_coverage"] == 1
    assert supported["joint_authority_documents"]


def test_bootstrap_is_paired_and_shingles_use_five_words():
    assert paired_interval([0.1, 0.5], [0.2, 0.6])["ci95"][0] > 0
    assert len(shingles("A member must not submit orders.")) == 2


def test_sparse_context_keeps_linked_concerns_and_respects_budget():
    def hit(key, doc, page):
        return SimpleNamespace(chunk_id=key, document_id=doc, page=page, trusted_text="fixture")

    a, b, c, d = (
        hit("a", "doc_01", 1),
        hit("b", "doc_01", 1),
        hit("c", "doc_02", 1),
        hit("d", "doc_03", 1),
    )
    unrelated = hit("x", "doc_04", 1)
    ranking = {"e1": [a, b, d], "e2": [c]}
    result = _sparse_page_context(ranking, [unrelated, b, d], 4, 30, lambda _: 10)
    assert [item.chunk_id for item in result.chunks] == ["c", "a", "d"]
    assert result.by_element == {"e1": ("a", "d"), "e2": ("c",)}


@pytest.mark.asyncio
async def test_gap_budget_keeps_whole_trusted_text_and_counts_a_passage_once():
    raw = chunk("initial", "old", 1)
    found = chunk("found", "old", 2)
    extra = chunk("extra", "old", 3)
    initial = replace(state(raw), evidence_token_limit=200)
    review = resolver()
    retriever = SimpleNamespace(
        embeddings=SimpleNamespace(token_count=lambda _: 100),
        search=AsyncMock(return_value=[found, extra]),
    )
    resolved = await review.resolve(initial, retriever, as_of=AS_OF)
    draft = UnverifiedPlanDraft.model_validate(
        {
            "plan": [],
            "not_allowed": [],
            "open_questions": [
                {
                    "question": f"Mock question {i}?",
                    "why_unclear": "Missing details",
                    "element_ids": ["e1"],
                }
                for i in range(2)
            ],
        }
    )
    checked = validate_citations(draft, {raw.chunk_id: resolved.chunks[0]}, ("e1",))
    gaps, supplied = await probe_gaps(initial, resolved, draft, checked, review, retriever)
    assert set(supplied) == {"initial", "found"}
    assert [gap.evidence_ids for gap in gaps] == [("found",), ("found",)]
    assert supplied["found"].evidence.trusted_text == found.trusted_text


@pytest.mark.asyncio
async def test_full_context_gap_probe_caps_evidence_to_one_passage_for_provider_tpm():
    raw = chunk("initial", "old", 1)
    found = chunk("found", "old", 2)
    initial = replace(state(raw), full_context=True)
    review = resolver()
    retriever = SimpleNamespace(search=AsyncMock(return_value=[found, chunk("extra", "old", 3)]))
    resolved = await review.resolve(initial, retriever, as_of=AS_OF)
    draft = UnverifiedPlanDraft.model_validate(
        {
            "plan": [],
            "not_allowed": [],
            "open_questions": [
                {
                    "question": "Mock gap?",
                    "why_unclear": "Need one synthetic passage.",
                    "element_ids": ["e1"],
                }
            ],
        }
    )
    checked = validate_citations(draft, {raw.chunk_id: resolved.chunks[0]}, ("e1",))
    gaps, supplied = await probe_gaps(initial, resolved, draft, checked, review, retriever)
    assert gaps[0].evidence_ids == ("found",)
    assert "found" in supplied and "extra" not in supplied
    assert retriever.search.await_args.kwargs["limit"] == 1
