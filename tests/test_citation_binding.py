from dataclasses import replace

import pytest
from test_amendment_planner import AS_OF, QUOTE, chunk, edge, resolver, source

from planner.amendments import Anchor, Conflict, ResolvedEvidence, ScopeAnchor
from planner.citations import Citation, bind_citation, check_item
from planner.planning import DraftCitation, PlanItem
from planner.quote_matching import quote_spans, quote_text, source_quote_text


def supplied_texts(**texts: str) -> dict[str, ResolvedEvidence]:
    review = resolver()
    return {
        key: review.annotate(chunk(key, "new", index, trusted_text=text), as_of=AS_OF)
        for index, (key, text) in enumerate(texts.items(), start=1)
    }


def item_with(*citations: DraftCitation) -> PlanItem:
    return PlanItem(
        step="Follow the supplied requirement.",
        why="The supplied passage supports this condition.",
        element_ids=("e1",),
        citations=citations,
    )


def test_long_matching_quote_is_trimmed_only_after_full_binding():
    quote = " ".join(f"word{index}" for index in range(45))
    supplied = supplied_texts(live=quote)
    # The planner schema independently caps draft quotes at 40 words. Exercise
    # the binder's defensive handling of an already constructed longer draft.
    citation = DraftCitation.model_construct(evidence_id="live", quote=quote)
    result = bind_citation(citation, supplied, current_rule=True)
    assert isinstance(result, Citation)
    assert result.quote == " ".join(quote.split()[:40])
    bad_tail = citation.model_copy(update={"quote": quote + " invented ending"})
    assert bind_citation(bad_tail, supplied, current_rule=True) == "quote_mismatch"
    checked, issues = check_item("p1", item_with(citation), supplied, {"e1"})
    assert checked is not None and not issues
    assert checked.item.citations[0].quote == result.quote


def test_quote_rebinds_to_exactly_one_supplied_passage_with_trusted_metadata():
    supplied = supplied_texts(
        wrong="An unrelated passage contains a separate requirement.", right=QUOTE
    )
    citation = DraftCitation(evidence_id="wrong", quote=QUOTE)
    result = bind_citation(citation, supplied, current_rule=True)
    assert isinstance(result, Citation)
    hit = supplied["right"].evidence
    assert (result.evidence_id, result.document, result.page, result.source_hash) == (
        hit.chunk_id,
        hit.document_name,
        hit.page,
        hit.source_hash,
    )
    checked, issues = check_item("p1", item_with(citation), supplied, {"e1"})
    assert checked is not None and not issues
    assert checked.item.citations[0].evidence_id == "right"
    assert checked.citations == (result,)


def test_rebinding_requires_unique_match_including_inactive_candidates():
    supplied = supplied_texts(
        wrong="An unrelated passage contains a separate requirement.", a=QUOTE, b=QUOTE
    )
    supplied["b"] = replace(supplied["b"], status="superseded")
    assert (
        bind_citation(DraftCitation(evidence_id="wrong", quote=QUOTE), supplied, current_rule=True)
        == "quote_mismatch"
    )


@pytest.mark.parametrize("status", ["historical", "future", "superseded", "amended"])
def test_rebound_passage_must_pass_active_status_checks(status):
    supplied = supplied_texts(
        wrong="An unrelated passage contains a separate requirement.", right=QUOTE
    )
    supplied["right"] = replace(supplied["right"], status=status)
    assert (
        bind_citation(DraftCitation(evidence_id="wrong", quote=QUOTE), supplied, current_rule=True)
        == "inactive_evidence"
    )


def test_rebinding_preserves_unconfirmed_amendment_scope_guard():
    review = resolver(edge(kind="amended_part", target_pages=[2], affected_sections=["8.1"]))
    wrong = chunk(
        "wrong", "new", 1, trusted_text="An unrelated passage contains a separate requirement."
    )
    target = chunk("target", "old", 2, section=None, trusted_text=QUOTE)
    supplied = {hit.chunk_id: review.annotate(hit, as_of=AS_OF) for hit in (wrong, target)}
    assert (
        bind_citation(DraftCitation(evidence_id="wrong", quote=QUOTE), supplied, current_rule=True)
        == "inactive_evidence"
    )


def test_trimming_cannot_hide_a_disputed_span_after_word_forty():
    disputed = "Such orders would require registration with the Exchange"
    contrasting = "Such orders would not require registration with the Exchange"
    quote = " ".join(["introductory"] * 40 + disputed.split())
    review = resolver(
        conflicts=(
            Conflict(
                id="c1",
                review_status="human_approved",
                scope_review_status="human_approved",
                anchors=(Anchor(document_id="old", page=1), Anchor(document_id="new", page=1)),
                scope_anchor_quotes=(
                    ScopeAnchor(document_id="old", page=1, quote=disputed, role="disputed"),
                    ScopeAnchor(document_id="new", page=1, quote=contrasting, role="contrasting"),
                ),
            ),
        )
    )
    hit = chunk("live", "old", 1, trusted_text="49[***]" + quote)
    supplied = {"live": review.annotate(hit, as_of=AS_OF)}
    assert supplied["live"].quote_scopes
    citation = DraftCitation.model_construct(evidence_id="live", quote=quote)
    assert bind_citation(citation, supplied, current_rule=True) == "inactive_evidence"


@pytest.mark.parametrize(
    ("marked", "quote"),
    [
        (
            "49[***]All clients must follow the documented filing rules.",
            "All clients must follow the documented filing rules.",
        ),
        (
            "All clients must comply 50[:] with the documented filing rules.",
            "All clients must comply : with the documented filing rules.",
        ),
        (
            "51[Provided all clients follow the documented filing rules.]",
            "Provided all clients follow the documented filing rules.",
        ),
        (
            "Members must use OAuth (Open Authentication)3 for access.",
            "Members must use OAuth (Open Authentication) for access.",
        ),
    ],
)
def test_binding_ignores_explicit_pdf_footnote_marks_in_source_only(marked, quote):
    supplied = supplied_texts(live=marked)
    assert quote_text(marked) != source_quote_text(marked, "new", 1)
    result = bind_citation(
        DraftCitation(evidence_id="live", quote=quote), supplied, current_rule=True
    )
    assert isinstance(result, Citation)
    assert result.quote == quote


def test_footnote_normalization_preserves_real_numbers_and_negation():
    source_text = (
        "49[***]Clients shall not exceed 10 orders per second or 50% of the limit. "
        "The amount is -49 and the ratio is 3.51. Clause 51 applies for 3 days. "
        "OAuth (Open Authentication)30 and factor (Open Authentication)3.5 remain unchanged."
    )
    normalized = source_quote_text(source_text, "new", 1)
    assert normalized == source_text.removeprefix("49[***]")
    assert not quote_spans(normalized, "Clients shall not exceed 1 orders per second")
    assert not quote_spans(normalized, "Clients shall exceed 10 orders per second")
    assert not quote_spans(normalized, "The amount is 49")
    assert not quote_spans(normalized, "or 50 of the limit")


@pytest.mark.parametrize("closing", ["", "]"])
def test_proviso_mark_removal_keeps_numeric_text_and_nested_brackets(closing):
    marked = "Members comply 51[Provided the 10 orders in [2] groups are registered" + closing
    text = source_quote_text(marked, "new", 1)
    assert text == "Members comply Provided the 10 orders in [2] groups are registered"
    assert quote_spans(text, "Members comply Provided the 10 orders in [2] groups are registered")


def test_source_normalization_does_not_ignore_marks_in_model_quote():
    supplied = supplied_texts(live=QUOTE)
    assert (
        bind_citation(
            DraftCitation(evidence_id="live", quote="49[***]" + QUOTE),
            supplied,
            current_rule=True,
        )
        == "quote_mismatch"
    )


def test_item_keeps_valid_citation_and_drops_unknown_or_mismatched_citations():
    supplied = supplied_texts(live=QUOTE)
    valid = DraftCitation(evidence_id="live", quote=QUOTE)
    missing = DraftCitation(evidence_id="unknown", quote=QUOTE)
    mismatched = DraftCitation(
        evidence_id="live", quote="This fabricated source sentence does not exist here."
    )
    checked, issues = check_item("p1", item_with(valid, missing, mismatched), supplied, {"e1"})
    assert checked is not None and not issues
    assert checked.item.citations == (valid,)
    assert len(checked.citations) == 1


def test_item_without_valid_citation_still_fails_and_requires_coverage():
    supplied = supplied_texts(live=QUOTE)
    checked, issues = check_item(
        "p1",
        item_with(DraftCitation(evidence_id="unknown", quote=QUOTE)),
        supplied,
        {"e1"},
    )
    assert checked is None
    assert [issue.code for issue in issues] == ["unknown_evidence"]


def test_inactive_citation_rejects_item_even_with_another_valid_citation():
    supplied = supplied_texts(live=QUOTE, inactive=QUOTE)
    supplied["inactive"] = replace(supplied["inactive"], status="superseded")
    checked, issues = check_item(
        "p1",
        item_with(*(DraftCitation(evidence_id=key, quote=QUOTE) for key in supplied)),
        supplied,
        {"e1"},
    )
    assert checked is None
    assert [issue.code for issue in issues] == ["inactive_evidence"]


def test_rebinding_does_not_bypass_required_trusted_ocr():
    review = resolver(sources=[source("new"), source("doc_03")])
    wrong = chunk(
        "wrong", "new", 1, trusted_text="An unrelated passage contains a separate requirement."
    )
    right = chunk("right", "doc_03", 3, trusted_text=QUOTE, text_source="pdf_text_layer")
    supplied = {hit.chunk_id: review.annotate(hit, as_of=AS_OF) for hit in (wrong, right)}
    assert (
        bind_citation(DraftCitation(evidence_id="wrong", quote=QUOTE), supplied, current_rule=True)
        == "inactive_evidence"
    )
