"""Deterministic citation checks against the exact evidence supplied to a model."""

import re
from dataclasses import dataclass
from typing import Literal
from unicodedata import normalize as unicode_normalize

from planner.amendments import INACTIVE_STATUSES, ResolvedEvidence
from planner.analyzer import ElementId
from planner.documents import OCR_OVERRIDES, normalize
from planner.planning import (
    DraftCitation,
    NotAllowedItem,
    OpenQuestion,
    PlanItem,
    UnverifiedPlanDraft,
)

Item = PlanItem | NotAllowedItem | OpenQuestion
IssueCode = Literal[
    "unknown_evidence",
    "inactive_evidence",
    "quote_mismatch",
    "invalid_element_ids",
    "missing_citations",
    "missing_element_coverage",
]
TYPOGRAPHY = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})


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


def _quote_text(value: str) -> str:
    # Retain case, signs, digits and punctuation. Only normalize presentation differences.
    return " ".join(normalize(unicode_normalize("NFC", value).translate(TYPOGRAPHY)).split())


def _contains_quote(text: str, quote: str) -> bool:
    if not 6 <= len(quote.split()) <= 40:
        return False
    before = r"(?<!\w)" if quote[0].isalnum() else ""
    after = r"(?!\w)" if quote[-1].isalnum() else ""
    if quote[0].isdigit():
        before += r"(?<![+\-−])(?<!\d[.,])"
    if quote[-1].isdigit():
        after += r"(?![.,]\d|[%‰])"
    return re.search(before + re.escape(quote) + after, text) is not None


def bind_citation(
    citation: DraftCitation, supplied: dict[str, ResolvedEvidence], *, current_rule: bool
) -> Citation | IssueCode:
    entry = supplied.get(citation.evidence_id)
    if entry is None:
        return "unknown_evidence"
    hit = entry.evidence
    scoped_uncertainty = any(
        rel.role == "target"
        and rel.state == "effective"
        and rel.amendment.kind == "amended_part"
        and rel.scope == "possible"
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
    if not _contains_quote(_quote_text(hit.trusted_text), _quote_text(citation.quote)):
        return "quote_mismatch"
    return Citation(
        hit.chunk_id,
        hit.document_name,
        hit.page,
        hit.page_basis,
        hit.section,
        citation.quote,
        hit.source_hash,
        hit.text_source,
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
    return (None, tuple(issues)) if issues else (CheckedItem(item_id, item, tuple(citations)), ())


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
