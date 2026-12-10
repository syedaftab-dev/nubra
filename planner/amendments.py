"""Resolve corpus relationships without inferring repeals from recency."""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from time import monotonic
from typing import Literal, Self

import yaml
from pydantic import BaseModel, Field, PositiveInt

from planner.analyzer import ElementId
from planner.documents import Source
from planner.gateway.contracts import GatewayError
from planner.knowledge import Evidence
from planner.pipeline import PipelineState
from planner.retrieval import Retriever

Status = Literal[
    "candidate", "review_required", "historical", "future", "superseded", "amended", "ambiguous"
]
INACTIVE_STATUSES: frozenset[Status] = frozenset({"historical", "future", "superseded", "amended"})
Scope = Literal["exact", "possible", "outside"]
RelationState = Literal["advisory", "effective", "future", "date_unknown"]

SECTION_ID = r"(?:[A-Z]\.\d+(?:\.\d+)*|\d+(?:\.\d+)*(?:\([a-z\d]+\))*)"
SECTION_HEAD = re.compile(rf"(?m)^\s*(?:(?i:regulation|section)\s+)?({SECTION_ID})[.)]?(?=\s|$)")


class Anchor(BaseModel):
    document_id: str
    page: PositiveInt
    section: str | None = None
    quote: str | None = Field(default=None, repr=False)


class Amendment(BaseModel):
    id: str
    source: str
    target: str
    kind: Literal["superseded_whole", "amended_part", "clarified"]
    source_pages: tuple[PositiveInt, ...] = Field(min_length=1)
    target_pages: tuple[PositiveInt, ...] = ()
    affected_sections: tuple[str, ...] = ()
    effective: date | None
    evidence: tuple[Anchor, ...] = ()
    review_status: str


class Conflict(BaseModel):
    id: str
    anchors: tuple[Anchor, ...] = Field(min_length=2)
    review_status: str


class Registry(BaseModel):
    schema_version: Literal[1]
    amendments: tuple[Amendment, ...]
    conflicts: tuple[Conflict, ...]


@dataclass(frozen=True)
class Relationship:
    amendment: Amendment = field(repr=False)
    role: Literal["source", "target"]
    scope: Scope
    state: RelationState


@dataclass(frozen=True)
class ResolvedEvidence:
    evidence: Evidence = field(repr=False)
    status: Status
    effective_date: date | None
    relationships: tuple[Relationship, ...]
    conflict_ids: tuple[str, ...]


@dataclass(frozen=True)
class ConflictContext:
    conflict: Conflict
    chunk_ids: tuple[str, ...]
    preferred_chunk_ids: tuple[str, ...]
    missing_anchors: tuple[Anchor, ...]


@dataclass(frozen=True)
class ResolvedContext:
    as_of: date
    chunks: tuple[ResolvedEvidence, ...]
    by_element: dict[ElementId, tuple[str, ...]]
    conflicts: tuple[ConflictContext, ...]


def _section(value: str | None) -> str:
    return re.sub(r"^(regulation|section)\s+", "", (value or "").strip().casefold())


def _target_scope(edge: Amendment, hit: Evidence) -> Scope:
    if edge.kind == "superseded_whole":
        return "exact"
    if edge.target_pages and hit.page not in edge.target_pages:
        return "outside"
    scope = {_section(section) for section in edge.affected_sections if section.strip()}
    headings = {match.casefold() for match in SECTION_HEAD.findall(hit.trusted_text)}
    section = _section(hit.section)
    if headings & scope or (section and section in scope):
        # The index's section hint can describe a mixed chunk. Require an explicit
        # matching opening heading and no other clause headings before exclusion.
        opening = SECTION_HEAD.match(hit.trusted_text)
        if opening and opening[1].casefold() in scope and headings <= scope:
            return "exact"
        return "possible"
    if (
        section
        and headings
        and scope
        and all(
            re.fullmatch(SECTION_ID, item, re.IGNORECASE) for item in scope | headings | {section}
        )
    ):
        if not any(
            item.startswith((f"{key}.", f"{key}(")) or key.startswith((f"{item}.", f"{item}("))
            for item in headings | {section}
            for key in scope
        ):
            return "outside"
    return "possible"


def _at_anchor(hit: Evidence, anchor: Anchor) -> bool:
    return (hit.document_id, hit.page) == (anchor.document_id, anchor.page)


def _anchor_rank(hit: Evidence, anchor: Anchor) -> tuple[bool, bool]:
    phrase_found = bool(
        anchor.quote
        and " ".join(anchor.quote.split()).casefold()
        in " ".join(hit.trusted_text.split()).casefold()
    )
    section_found = bool(anchor.section and _section(hit.section) == _section(anchor.section))
    return phrase_found, section_found


class AmendmentResolver:
    def __init__(self, sources: list[Source], registry: Registry) -> None:
        self.sources = {source.id: source for source in sources}
        self.registry = registry
        if not sources or len(self.sources) != len(sources):
            raise ValueError("Corpus manifest needs unique source IDs")
        ids = [item.id for item in (*registry.amendments, *registry.conflicts)]
        if len(set(ids)) != len(ids):
            raise ValueError("Amendment and conflict IDs must be unique")
        for edge in registry.amendments:
            if edge.source == edge.target or {edge.source, edge.target} - self.sources.keys():
                raise ValueError(f"Invalid source or target for amendment {edge.id}")
            if any(
                anchor.document_id != edge.source or anchor.page not in edge.source_pages
                for anchor in edge.evidence
            ):
                raise ValueError(f"Amendment evidence must match its source anchors: {edge.id}")
            self._check_pages(edge.source, edge.source_pages)
            self._check_pages(edge.target, edge.target_pages)
        for conflict in registry.conflicts:
            for anchor in conflict.anchors:
                self._check_pages(anchor.document_id, (anchor.page,))

    @classmethod
    def load(
        cls,
        manifest_path: Path = Path("config/corpus_manifest.yaml"),
        amendments_path: Path = Path("config/amendments.yaml"),
    ) -> Self:
        manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        sources = [Source.model_validate(row) for row in manifest["documents"]]
        if manifest["schema_version"] != 1 or len(sources) != manifest["document_count"]:
            raise ValueError("Invalid corpus manifest version or source count")
        registry = Registry.model_validate(
            yaml.safe_load(amendments_path.read_text(encoding="utf-8"))
        )
        return cls(sources, registry)

    def _check_pages(self, document_id: str, pages: tuple[int, ...]) -> None:
        source = self.sources.get(document_id)
        if source is None or (source.page_count and any(p > source.page_count for p in pages)):
            raise ValueError(f"Invalid corpus page anchor for {document_id}")

    def _source(self, hit: Evidence) -> Source:
        self._check_pages(hit.document_id, (hit.page,))
        source = self.sources[hit.document_id]
        if (hit.document_name, hit.source_hash) != (source.filename, source.sha256):
            raise ValueError("Retrieved evidence does not match the corpus manifest")
        return source

    @staticmethod
    def _future(source: Source, as_of: date) -> bool:
        if source.effective_date and date.fromisoformat(source.effective_date) > as_of:
            return True
        return bool(
            source.date
            and source.date_kind in {"publication_or_parent_circular_date", "version_cutoff"}
            and date.fromisoformat(source.date) > as_of
        )

    def _relation_state(self, edge: Amendment, as_of: date) -> RelationState:
        if (edge.effective and edge.effective > as_of) or self._future(
            self.sources[edge.source], as_of
        ):
            return "future"
        if edge.review_status != "human_approved":
            return "advisory"
        return "effective" if edge.effective else "date_unknown"

    def annotate(self, hit: Evidence, *, as_of: date) -> ResolvedEvidence:
        source = self._source(hit)
        effective = date.fromisoformat(source.effective_date) if source.effective_date else None
        conflict_ids = tuple(
            conflict.id
            for conflict in self.registry.conflicts
            if any(_at_anchor(hit, anchor) for anchor in conflict.anchors)
        )
        relationships: list[Relationship] = []
        status: Status = "candidate"
        if (
            hit.content_type in {"footnote_history", "revision_marked"}
            or hit.regulatory_status == "non_operative"
        ):
            status = "historical"
        elif self._future(source, as_of):
            status = "future"
        elif (
            hit.regulatory_status == "review_required"
            or source.status == "revision_status_unverified"
        ):
            status = "review_required"
        for edge in self.registry.amendments:
            if hit.document_id == edge.source and hit.page in edge.source_pages:
                relationships.append(
                    Relationship(edge, "source", "possible", self._relation_state(edge, as_of))
                )
            elif hit.document_id == edge.target:
                scope = _target_scope(edge, hit)
                if scope != "outside":
                    relationships.append(
                        Relationship(edge, "target", scope, self._relation_state(edge, as_of))
                    )
        if status not in {"historical", "future"}:
            effective_targets = [
                rel for rel in relationships if rel.role == "target" and rel.state == "effective"
            ]
            if any(rel.amendment.kind == "superseded_whole" for rel in effective_targets):
                status = "superseded"
            elif any(
                rel.amendment.kind == "amended_part" and rel.scope == "exact"
                for rel in effective_targets
            ):
                status = "amended"
            elif conflict_ids or any(
                rel.amendment.kind == "amended_part" for rel in effective_targets
            ):
                status = "ambiguous"
        return ResolvedEvidence(hit, status, effective, tuple(relationships), conflict_ids)

    def _conflict_context(
        self, conflict: Conflict, chunks: dict[str, ResolvedEvidence]
    ) -> ConflictContext:
        eligible = [
            item.evidence
            for item in chunks.values()
            if conflict.id in item.conflict_ids and item.status not in INACTIVE_STATUSES
        ]
        # A circular is preferred over interpretive FAQ wording for the same
        # registered conflict. Keep both available and leave the conflict open.
        has_faq = any(self.sources[hit.document_id].document_type == "faq" for hit in eligible)
        preferred = tuple(
            hit.chunk_id
            for hit in eligible
            if has_faq and self.sources[hit.document_id].document_type.endswith("circular")
        )
        return ConflictContext(
            conflict,
            tuple(hit.chunk_id for hit in eligible),
            preferred,
            tuple(
                anchor
                for anchor in conflict.anchors
                if not any(_at_anchor(hit, anchor) for hit in eligible)
            ),
        )

    async def _expand(
        self, state: PipelineState, retriever: Retriever, as_of: date, limit: int
    ) -> ResolvedContext:
        chunks = {hit.chunk_id: self.annotate(hit, as_of=as_of) for hit in state.evidence.chunks}
        by_element = {key: list(ids) for key, ids in state.evidence.by_element.items()}
        relation_elements: dict[str, set[ElementId]] = defaultdict(set)
        conflict_elements: dict[str, set[ElementId]] = defaultdict(set)
        for element_id, ids in by_element.items():
            for key in ids:
                item = chunks[key]
                if item.status in {"historical", "future"}:
                    continue
                for rel in item.relationships:
                    if rel.role == "target" and rel.state != "future":
                        relation_elements[rel.amendment.id].add(element_id)
                for conflict_id in item.conflict_ids:
                    conflict_elements[conflict_id].add(element_id)

        requests: list[tuple[int, Anchor, set[ElementId]]] = []
        for edge in self.registry.amendments:
            elements = relation_elements.get(edge.id)
            if not elements:
                continue
            locators = list(edge.evidence)
            locators.extend(
                Anchor(document_id=edge.source, page=page)
                for page in edge.source_pages
                if not any(locator.page == page for locator in edge.evidence)
            )
            priority = 0 if self._relation_state(edge, as_of) == "effective" else 2
            requests.extend((priority, anchor, elements) for anchor in locators)
        for conflict in self.registry.conflicts:
            if elements := conflict_elements.get(conflict.id):
                requests.extend((1, anchor, elements) for anchor in conflict.anchors)

        fetched: dict[tuple[str, int], list[ResolvedEvidence]] = {}
        added = 0
        for _, anchor, elements in sorted(requests, key=lambda request: request[0]):
            if self._future(self.sources[anchor.document_id], as_of):
                continue
            page = (anchor.document_id, anchor.page)
            seed = [
                item
                for item in chunks.values()
                if item.status not in INACTIVE_STATUSES and _at_anchor(item.evidence, anchor)
            ]
            if added < limit and not any(
                (not anchor.quote and not anchor.section)
                or any(_anchor_rank(item.evidence, anchor))
                for item in seed
            ):
                if page not in fetched and len(fetched) < 2 * limit:
                    fetched[page] = [
                        self.annotate(hit, as_of=as_of)
                        for hit in await retriever.at_page(*page)
                        if _at_anchor(hit, anchor)
                    ]
                seed.extend(
                    item for item in fetched.get(page, ()) if item.status not in INACTIVE_STATUSES
                )
            if not seed:
                continue

            def rank(item: ResolvedEvidence) -> tuple[bool, bool, bool, str]:
                phrase, section = _anchor_rank(item.evidence, anchor)
                return (
                    not phrase,
                    not section,
                    item.evidence.chunk_id not in chunks,
                    item.evidence.chunk_id,
                )

            selected = min(seed, key=rank)
            key = selected.evidence.chunk_id
            if key not in chunks:
                chunks[key] = selected
                added += 1
            for element_id in elements:
                by_element[element_id].append(key)

        return ResolvedContext(
            as_of,
            tuple(chunks.values()),
            {key: tuple(dict.fromkeys(ids)) for key, ids in by_element.items()},
            tuple(
                self._conflict_context(conflict, chunks)
                for conflict in self.registry.conflicts
                if conflict.id in conflict_elements
            ),
        )

    async def resolve(
        self, state: PipelineState, retriever: Retriever, *, as_of: date, max_extra_chunks: int = 8
    ) -> ResolvedContext:
        if max_extra_chunks < 0:
            raise ValueError("Amendment expansion limit must be nonnegative")
        remaining = state.deadline - monotonic()
        if remaining <= 0:
            raise GatewayError("deadline_exceeded")
        timer = asyncio.timeout(remaining)
        try:
            async with timer:
                return await self._expand(state, retriever, as_of, max_extra_chunks)
        except TimeoutError as error:
            if timer.expired():
                raise GatewayError("deadline_exceeded") from error
            raise
