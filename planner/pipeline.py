"""Analyzer and retrieval stages and their typed handoff to later nodes."""

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from time import monotonic

from planner.analyzer import ElementId, ScenarioAnalysis, analyze_scenario
from planner.gateway import ModelGateway, RequestContext
from planner.gateway.contracts import GatewayError
from planner.knowledge import Evidence
from planner.retrieval import EvidenceFilter, Retriever

DEFAULT_CONTEXT_LIMIT = 8
GAP_EVIDENCE_RESERVE = 600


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
    evidence_token_limit: int | None = None
    full_context: bool = False
    full_context_dropped: list[dict[str, object]] = field(default_factory=list, compare=False)


async def count_evidence_tokens(retriever: Retriever, hits: Iterable[Evidence]) -> int:
    count_tokens = getattr(retriever.embeddings, "token_count", None)
    if not callable(count_tokens):
        raise ValueError("An evidence token limit requires a tokenizer")
    return await asyncio.to_thread(lambda: sum(count_tokens(hit.trusted_text) for hit in hits))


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
    sparse_scenario: str | None = None,
    context_tokens: int = 4800,
) -> EvidenceContext:
    if context_limit < 1:
        raise ValueError("Evidence context limit must be positive")
    filters = EvidenceFilter(
        excluded_content_types=("footnote_history", "revision_marked"),
        excluded_statuses=("non_operative",),
    )
    rankings = {
        element.id: await retriever.search_many(
            element.queries,
            mode="hybrid",
            limit=max(12, context_limit) if sparse_scenario is None else 32,
            filters=filters,
        )
        for element in analysis.elements
    }
    if sparse_scenario is not None:
        count_tokens = getattr(retriever.embeddings, "token_count", None)
        if not callable(count_tokens) or context_tokens < 1:
            raise ValueError(
                "Sparse page-diverse retrieval requires a tokenizer and positive token budget"
            )
        broad = await retriever.search(sparse_scenario, mode="sparse", limit=60, filters=filters)
        return await asyncio.to_thread(
            _sparse_page_context, rankings, broad, context_limit, context_tokens, count_tokens
        )
    return _allocate_evidence(rankings, context_limit)


def _sparse_page_context(
    rankings: dict[ElementId, list[Evidence]],
    broad: list[Evidence],
    context_limit: int,
    context_tokens: int,
    count_tokens: Callable[[str], int],
) -> EvidenceContext:
    """Reserve concern coverage before filling context with linked sparse evidence."""
    seed = _allocate_evidence(rankings, min(len(rankings), context_limit)).chunks
    fallback = _allocate_evidence(rankings, context_limit).chunks
    linked = {hit.chunk_id for ranking in rankings.values() for hit in ranking}
    remaining = [hit for hit in broad if hit.chunk_id in linked]
    seen_pages = {(hit.document_id, hit.page) for hit in seed}
    primary, secondary = [], []
    for hit in remaining:
        page = hit.document_id, hit.page
        (secondary if page in seen_pages else primary).append(hit)
        seen_pages.add(page)

    selected: dict[str, Evidence] = {}
    for hit in (*seed, *primary, *secondary, *fallback):
        if hit.chunk_id in selected:
            continue
        tokens = count_tokens(hit.trusted_text)
        if tokens > context_tokens:
            continue
        context_tokens -= tokens
        selected[hit.chunk_id] = hit
        if len(selected) == context_limit:
            break
    return EvidenceContext(
        tuple(selected.values()),
        {
            element_id: tuple(
                key for key in dict.fromkeys(hit.chunk_id for hit in ranking) if key in selected
            )
            for element_id, ranking in rankings.items()
        },
    )


async def analyze_and_retrieve(
    scenario: str,
    gateway: ModelGateway,
    retriever: Retriever,
    context: RequestContext,
    *,
    deadline: float,
    context_limit: int = DEFAULT_CONTEXT_LIMIT,
    optimization: bool = False,
    sparse_page_diverse: bool = False,
    context_tokens: int = 4800,
    evidence_token_limit: int | None = None,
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
            seed_budget = (
                min(context_tokens, evidence_token_limit - GAP_EVIDENCE_RESERVE)
                if evidence_token_limit is not None
                else context_tokens
            )
            evidence = await retrieve_evidence(
                analysis,
                retriever,
                context_limit=context_limit,
                sparse_scenario=scenario if sparse_page_diverse else None,
                context_tokens=seed_budget,
            )
    except TimeoutError as error:
        if timer.expired():
            raise GatewayError("deadline_exceeded") from error
        raise
    return PipelineState(
        scenario, context, deadline, analysis, evidence, optimization, evidence_token_limit
    )
