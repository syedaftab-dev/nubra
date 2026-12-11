from dataclasses import replace

from test_amendment_planner import AS_OF, chunk, resolver, source

from planner.amendments import Anchor, Conflict, ScopeAnchor, quote_status
from planner.citations import Citation, bind_citation
from planner.completion import _gap_findings, _unresolved_reason
from planner.planning import DraftCitation
from planner.quote_matching import quote_spans, source_quote_text
from planner.verification import Gap, VerificationBatch

POSITIVE = "Such orders would require registration with the Exchange"
NEGATIVE = "Such orders wouldn't require registration with the Exchange"
LOGOUT = "Clients shall be logged out before the next trading day"


def test_confirmed_conflict_binds_both_readings_and_separates_unrelated_quote():
    a = chunk("a", "old", 1, trusted_text=f"{LOGOUT}. {POSITIVE}.")
    b = chunk("b", "new", 1, trusted_text=f"{NEGATIVE}.", source_hash="b" * 64)
    sources = [source("old"), source("new").model_copy(update={"sha256": b.source_hash})]
    conflict = Conflict(
        id="c01",
        review_status="human_approved",
        scope_review_status="human_approved",
        anchors=(Anchor(document_id="old", page=1), Anchor(document_id="new", page=1)),
        scope_anchor_quotes=(
            ScopeAnchor(document_id="old", page=1, quote=POSITIVE, role="disputed"),
            ScopeAnchor(document_id="new", page=1, quote=NEGATIVE, role="contrasting"),
        ),
    )
    review = resolver(conflicts=(conflict,), sources=sources)
    supplied = {h.chunk_id: review.annotate(h, as_of=AS_OF) for h in (a, b)}
    positive = DraftCitation(evidence_id="a", quote=POSITIVE)
    negative = DraftCitation(evidence_id="b", quote=NEGATIVE)
    logout = DraftCitation(evidence_id="a", quote=LOGOUT)
    assert bind_citation(positive, supplied, current_rule=True) == "inactive_evidence"
    assert isinstance(bind_citation(logout, supplied, current_rule=True), Citation)
    spans = quote_spans(supplied["a"].citation_text(), LOGOUT)
    assert quote_status(supplied["a"], spans) == "candidate"
    assert quote_status(replace(supplied["a"], conflict_ids=("c01", "c05")), spans) == "ambiguous"
    gap = Gap("g", ("e1",), "What is required?", ("a", "b"), True)
    batch = VerificationBatch.model_validate(
        {
            "claims": [],
            "gaps": [{"id": "g", "verdict": "unsettled", "citations": [positive, negative]}],
        }
    )
    answer = _unresolved_reason(_gap_findings((gap,), batch, supplied)["g"])
    assert a.document_name in answer and b.document_name in answer
    assert POSITIVE in answer and NEGATIVE in answer
    pending = resolver(
        conflicts=(conflict.model_copy(update={"scope_review_status": "proposed"}),),
        sources=sources,
    )
    unchanged = pending.annotate(a, as_of=AS_OF)
    assert quote_status(unchanged, spans) == "ambiguous"


def test_footnote_repair_is_source_and_phrase_specific():
    body = "The specified threshold2. Further, the limit is 12. 2 Specified threshold for categorization"
    text = source_quote_text(body, "doc_01", 2)
    assert "specified threshold." in text and "limit is 12." in text
    assert source_quote_text(body, "doc_11", 2) == body
    assert not quote_spans(text, "the limit is 1")
