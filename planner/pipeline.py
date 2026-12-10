"""Analyzer and retrieval stages and their typed handoff to later nodes."""

import asyncio
from dataclasses import dataclass, field
from time import monotonic

from planner.analyzer import ElementId, ScenarioAnalysis, analyze_scenario
from planner.gateway import ModelGateway, RequestContext
from planner.gateway.contracts import GatewayError
from planner.knowledge import Evidence
from planner.retrieval import EvidenceFilter, Retriever

DEFAULT_CONTEXT_LIMIT = 8


@dataclass(frozen=True)
class EvidenceContext:
    chunks: tuple[Evidence, ...] = field(repr=False)
    by_element: dict[ElementId, tuple[str, ...]]


@dataclass(frozen=True)
class PipelineState:
    scenario: str = field(repr=False)
    context: RequestContext = field(repr=False)
    deadline: float
    analysis: ScenarioAnalysis = field(repr=False)
    evidence: EvidenceContext
    optimization: bool = False


def _allocate_evidence(rankings: dict[ElementId, list[Evidence]], limit: int) -> EvidenceContext:
    hits: dict[str, Evidence] = {}
    ranks: dict[str, dict[ElementId, int]] = {}
    counts = dict.fromkeys(rankings, 0)
    for element_id, ranking in rankings.items():
        for rank, hit in enumerate(ranking):
            hits.setdefault(hit.chunk_id, hit)
            ranks.setdefault(hit.chunk_id, {}).setdefault(element_id, rank)

    selected: list[Evidence] = []
    pages: set[tuple[str, int]] = set()

    def priority(chunk_id: str) -> tuple[int, int, bool, int, int, str]:
        element_ranks = ranks[chunk_id]
        hit = hits[chunk_id]
        counts_for_hit = [counts[element_id] for element_id in element_ranks]
        return (
            -counts_for_hit.count(0),
            min(counts_for_hit),
            (hit.document_id, hit.page) in pages,
            min(len(rankings[element_id]) for element_id in element_ranks),
            min(element_ranks.values()),
            chunk_id,
        )

    # Cover unrepresented concerns first. Prefer new pages among chunks serving concerns
    # with equal coverage, while allowing distinct chunks from a page when needed.
    while hits and len(selected) < limit:
        chunk_id = min(hits, key=priority)
        hit = hits.pop(chunk_id)
        selected.append(hit)
        pages.add((hit.document_id, hit.page))
        for element_id in ranks[chunk_id]:
            counts[element_id] += 1

    # Keep the original per-element ordering and include empty mappings for gaps.
    selected_ids = {hit.chunk_id for hit in selected}
    return EvidenceContext(
        chunks=tuple(selected),
        by_element={
            element_id: tuple(
                chunk_id
                for chunk_id in dict.fromkeys(hit.chunk_id for hit in ranking)
                if chunk_id in selected_ids
            )
            for element_id, ranking in rankings.items()
        },
    )


async def retrieve_evidence(
    analysis: ScenarioAnalysis,
    retriever: Retriever,
    *,
    context_limit: int = DEFAULT_CONTEXT_LIMIT,
) -> EvidenceContext:
    if context_limit < 1:
        raise ValueError("Evidence context limit must be positive")
    filters = EvidenceFilter(
        excluded_content_types=("footnote_history", "revision_marked"),
        excluded_statuses=("non_operative",),
    )
    rankings = {
        element.id: await retriever.search_many(
            element.queries, mode="hybrid", limit=max(12, context_limit), filters=filters
        )
        for element in analysis.elements
    }
    return _allocate_evidence(rankings, context_limit)


async def analyze_and_retrieve(
    scenario: str,
    gateway: ModelGateway,
    retriever: Retriever,
    context: RequestContext,
    *,
    deadline: float,
    context_limit: int = DEFAULT_CONTEXT_LIMIT,
    optimization: bool = False,
) -> PipelineState:
    if context_limit < 1:
        raise ValueError("Evidence context limit must be positive")
    if deadline <= monotonic():
        raise GatewayError("deadline_exceeded")
    timer = asyncio.timeout(deadline - monotonic())
    try:
        async with timer:
            analysis = await analyze_scenario(
                scenario, gateway, context, deadline=deadline, optimization=optimization
            )
            evidence = await retrieve_evidence(analysis, retriever, context_limit=context_limit)
    except TimeoutError as error:
        if timer.expired():
            raise GatewayError("deadline_exceeded") from error
        raise
    return PipelineState(scenario, context, deadline, analysis, evidence, optimization)
