"""Deterministic citation checks against the exact evidence supplied to a model."""

from dataclasses import dataclass
from typing import Literal

from planner.amendments import INACTIVE_STATUSES, ResolvedEvidence, quote_status
from planner.analyzer import ElementId
from planner.documents import OCR_OVERRIDES
from planner.planning import (
    DraftCitation,
    NotAllowedItem,
    OpenQuestion,
    PlanItem,
    UnverifiedPlanDraft,
)
from planner.quote_matching import quote_spans
from planner.quote_matching import quote_text as _quote_text

Item = PlanItem | NotAllowedItem | OpenQuestion
IssueCode = Literal[
    "unknown_evidence",
    "inactive_evidence",
    "quote_mismatch",
    "invalid_element_ids",
    "missing_citations",
    "missing_element_coverage",
]


@dataclass(frozen=True)
class Citation:
    evidence_id: str
    document: str
    page: int
    page_basis: str
    section: str | None
    quote: str
    source_hash: str
    text_source: str
    scoped_conflict_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ValidationIssue:
    code: IssueCode
    item_id: str | None
    element_ids: tuple[ElementId, ...]
    evidence_id: str | None = None


@dataclass(frozen=True)
class CheckedItem:
    id: str
    item: Item
    citations: tuple[Citation, ...]


@dataclass(frozen=True)
class CitationCheck:
    items: tuple[CheckedItem, ...]
    issues: tuple[ValidationIssue, ...]


def _contains_quote(text: str, quote: str) -> bool:
    return len(quote.split()) >= 6 and bool(quote_spans(text, quote))


def bind_citation(
    citation: DraftCitation, supplied: dict[str, ResolvedEvidence], *, current_rule: bool
) -> Citation | IssueCode:
    entry = supplied.get(citation.evidence_id)
    if entry is None:
        return "unknown_evidence"
    quote = _quote_text(citation.quote)
    result = _bind_passage(citation, entry, quote, current_rule=current_rule)
    if result != "quote_mismatch":
        return result
    # Count every matching passage before checking eligibility. An inactive match
    # must not make an otherwise ambiguous attribution appear unique.
    matches = [
        other
        for key, other in supplied.items()
        if key != citation.evidence_id and _contains_quote(other.citation_text(), quote)
    ]
    if len(matches) != 1:
        return result
    return _bind_passage(citation, matches[0], quote, current_rule=current_rule)


def _bind_passage(
    citation: DraftCitation, entry: ResolvedEvidence, quote: str, *, current_rule: bool
) -> Citation | IssueCode:
    hit = entry.evidence
    scoped_ids = {scope.record_id for scope in entry.quote_scopes}
    scoped_uncertainty = any(
        rel.role == "target"
        and rel.state == "effective"
        and rel.amendment.kind == "amended_part"
        and rel.scope == "possible"
        and rel.amendment.id not in scoped_ids
        for rel in entry.relationships
    )
    if (
        entry.status in INACTIVE_STATUSES
        or hit.content_type in {"footnote_history", "revision_marked"}
        or hit.regulatory_status == "non_operative"
        or hit.text_source == "quarantined"
        or (
            (hit.document_id, hit.page) in OCR_OVERRIDES
            and hit.text_source not in {"rendered_page_ocr", "corrected_text"}
        )
        or (current_rule and scoped_uncertainty)
    ):
        return "inactive_evidence"
    text = entry.citation_text()
    spans = quote_spans(text, quote) if len(quote.split()) >= 6 else ()
    if not spans:
        return "quote_mismatch"
    disputed = tuple(
        scope.record_id
        for scope in entry.quote_scopes
        if scope.kind == "conflict" and scope.overlaps(spans)
    )
    if current_rule and (disputed or quote_status(entry, spans) in INACTIVE_STATUSES):
        return "inactive_evidence"
    return Citation(
        hit.chunk_id,
        hit.document_name,
        hit.page,
        hit.page_basis,
        hit.section,
        " ".join(quote.split()[:40]) if len(quote.split()) > 40 else citation.quote,
        hit.source_hash,
        hit.text_source,
        disputed,
    )


def check_item(
    item_id: str, item: Item, supplied: dict[str, ResolvedEvidence], elements: set[ElementId]
) -> tuple[CheckedItem | None, tuple[ValidationIssue, ...]]:
    issues: list[ValidationIssue] = []
    current_rule = not isinstance(item, OpenQuestion)
    if not item.element_ids or set(item.element_ids) - elements:
        issues.append(ValidationIssue("invalid_element_ids", item_id, item.element_ids))
    if current_rule and not item.citations:
        issues.append(ValidationIssue("missing_citations", item_id, item.element_ids))
    citations: list[Citation] = []
    for draft_citation in item.citations:
        result = bind_citation(draft_citation, supplied, current_rule=current_rule)
        if isinstance(result, Citation):
            citations.append(result)
        else:
            issues.append(
                ValidationIssue(result, item_id, item.element_ids, draft_citation.evidence_id)
            )
    if citations:
        issues = [
            issue for issue in issues if issue.code not in {"quote_mismatch", "unknown_evidence"}
        ]
    if issues:
        return None, tuple(issues)
    # Subsequent semantic verification reads item.citations, so pass it the same
    # validated, possibly rebound/trimmed citations used for final assembly.
    item = item.model_copy(
        update={
            "citations": tuple(
                DraftCitation(evidence_id=cite.evidence_id, quote=cite.quote) for cite in citations
            )
        }
    )
    return CheckedItem(item_id, item, tuple(citations)), ()


def validate_citations(
    draft: UnverifiedPlanDraft,
    supplied: dict[str, ResolvedEvidence],
    element_ids: tuple[ElementId, ...],
) -> CitationCheck:
    checked: list[CheckedItem] = []
    issues: list[ValidationIssue] = []
    elements = set(element_ids)
    for prefix, items in (("p", draft.plan), ("n", draft.not_allowed), ("q", draft.open_questions)):
        for index, item in enumerate(items, start=1):
            valid, failures = check_item(f"{prefix}{index}", item, supplied, elements)
            issues.extend(failures)
            if valid is not None:
                checked.append(valid)
    covered = {element_id for row in checked for element_id in row.item.element_ids}
    issues.extend(
        ValidationIssue("missing_element_coverage", None, (element_id,))
        for element_id in element_ids
        if element_id not in covered
    )
    return CitationCheck(tuple(checked), tuple(issues))
