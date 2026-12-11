"""Local retrieval diagnostics and controlled experiments on the optimization split."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations, product
from pathlib import Path
from random import Random
from statistics import mean
from time import perf_counter

import numpy as np
from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver
from planner.citations import _quote_text as normalize_quote
from planner.embeddings import MAX_DENSE_TOKENS, QUERY_PREFIX, LocalEmbeddings
from planner.gateway import RequestContext
from planner.gateway.accounting import RequestBudget
from planner.indexer import write_json
from planner.knowledge import KNOWLEDGE_COLLECTION, Evidence, published_manifest
from planner.pipeline import PipelineState, _allocate_evidence, retrieve_evidence
from planner.retrieval import Retriever
from planner.retrieval_audit import lexical_analysis
from planner.retrieval_eval import current_scope_excluded, read_scenarios, score_scenario

OPERATIVE = {"candidate", "review_required", "ambiguous"}
NEGATIVE = re.compile(
    r"\b(?:not|no|never|without|except|unless|only|prohibited|shall|must|may)\b", re.I
)
NUMBER = re.compile(r"\b\d+(?:[.,:/-]\d+)*(?:\s*%)?")
WORD = re.compile(r"[a-z][a-z0-9-]*|\d+(?:[.,:/-]\d+)*", re.I)
IDENTIFIER = re.compile(
    r"\b(?:[A-Z]{2,}[-/]\d[\w/-]*|\d+(?:\.\d+)+(?:\([a-z]+\))?|\d[\d,]*(?:\s*%))"
)
IGNORE_BOILERPLATE = frozenset({"page", "member", "exchange", "circular"})


def words(text: str) -> list[str]:
    return WORD.findall(text.casefold())


def shingles(text: str) -> set[tuple[str, ...]]:
    terms = words(text)
    return set(zip(*(terms[offset:] for offset in range(5))))


@dataclass(frozen=True)
class Trial:
    name: str
    sparse_weight: float = 0.5
    rrf_constant: int = 2
    depth: int = 60
    queries: str = "raw"
    context_limit: int = 8
    page_policy: str = "diverse"
    token_limit: int = 4800  # Reserve the remaining 1,200 of the 6,000 for amendments and gaps.
    operative: bool = True
    doc16_downweight: bool = False
    literal_boost: bool = False
    canonicalize: bool = False
    neighbors: bool = False
    sparse_control: bool = False
    candidate_page_diverse: bool = False


TRIALS = (
    Trial("baseline_raw_native", depth=32, page_policy="rank", operative=False),
    Trial("baseline_lexical_native", queries="lexical", depth=32, page_policy="allocation"),
    Trial("filtered_sparse", sparse_weight=1),
    Trial("filtered_rrf"),
    Trial("weighted_65_k20", sparse_weight=0.65, rrf_constant=20),
    Trial("weighted_80_k20", sparse_weight=0.80, rrf_constant=20),
    Trial("weighted_80_k60", sparse_weight=0.80, rrf_constant=60),
    Trial("weighted_80_depth30", sparse_weight=0.80, rrf_constant=20, depth=30),
    Trial("weighted_80_depth100", sparse_weight=0.80, rrf_constant=20, depth=100),
    Trial("doc16_soft_prior_unfiltered", operative=False, doc16_downweight=True),
    Trial("pooled_lexical", sparse_weight=0.65, rrf_constant=20, queries="pool"),
    Trial("raw_plus_concerns", sparse_weight=0.80, rrf_constant=20, queries="anchored"),
    Trial("scope_literal_boost", sparse_weight=0.80, rrf_constant=20, literal_boost=True),
    Trial("glossary_expansion", sparse_weight=0.80, rrf_constant=20, queries="glossary"),
    Trial("verified_alias_votes", sparse_weight=0.80, rrf_constant=20, canonicalize=True),
    Trial("bm25_control", sparse_weight=1, sparse_control=True),
)


def mean_valid(values) -> float | None:
    usable = [value for value in values if value is not None]
    return mean(usable) if usable else None


def paired_interval(left: list[float], right: list[float], draws: int = 2000) -> dict:
    differences = [y - x for x, y in zip(left, right, strict=True)]
    if not differences:
        return {"n": 0, "delta": None, "ci95": None}
    random = Random(20261210)
    samples = sorted(mean(random.choices(differences, k=len(differences))) for _ in range(draws))
    return {
        "n": len(differences),
        "delta": mean(differences),
        "ci95": [samples[int(draws * 0.025)], samples[int(draws * 0.975) - 1]],
    }


class Lab:
    def __init__(self, artifact: Path, embedder: LocalEmbeddings):
        self.embedder = embedder
        with gzip.open(artifact, "rb") as stream:
            first = stream.readline()
            self.header = json.loads(first)
            count = self.header["manifest"]["point_count"]
            checksum = hashlib.sha256(first)
            records = []
            for _ in range(count):
                line = stream.readline()
                checksum.update(line)
                records.append(json.loads(line))
            if json.loads(stream.readline()) != {"sha256": checksum.hexdigest()} or stream.read(1):
                raise ValueError("Bootstrap checksum does not match")
        self.hits = [Evidence.model_validate(row["payload"]) for row in records]
        self.text = [row["payload"]["retrieval_text"] for row in records]
        self.ids = [str(row["id"]) for row in records]
        self.by_chunk = {hit.chunk_id: i for i, hit in enumerate(self.hits)}
        self.by_page: dict[tuple[str, int], list[int]] = defaultdict(list)
        self.dense = np.asarray([row["vector"]["dense"] for row in records], dtype=np.float32)
        self.sparse = [row["vector"]["sparse"] for row in records]
        postings = defaultdict(list)
        for index, vector in enumerate(self.sparse):
            for term, weight in zip(vector["indices"], vector["values"], strict=True):
                postings[term].append((index, weight))
        self.postings = {
            term: (
                np.array([p[0] for p in entries]),
                np.asarray([p[1] for p in entries], dtype=np.float32),
            )
            for term, entries in postings.items()
        }
        self.tokens: list[int] = []
        self.clean = [normalize_quote(hit.trusted_text) for hit in self.hits]
        for i, hit in enumerate(self.hits):
            self.by_page[hit.document_id, hit.page].append(i)
        self._query_cache = {}
        self._score_cache = {}
        self._idf_cache = {}
        self._bm25 = self._independent_bm25(self.text)
        self.operative = np.asarray(
            [
                hit.regulatory_status != "non_operative"
                and hit.content_type not in {"footnote_history", "revision_marked"}
                for hit in self.hits
            ]
        )
        self.aliases = {i: i for i in range(len(self.hits))}
        self.glossary = self._glossary()

    def _glossary(self) -> dict[str, str]:
        seen = defaultdict(Counter)
        for hit in self.hits:
            if hit.regulatory_status == "non_operative":
                continue
            for phrase, key in re.findall(
                r"([A-Za-z][A-Za-z /-]{4,65})\s+\(([A-Z]{2,8})\)", hit.trusted_text
            ):
                suffix = phrase.split()[-len(key) :]
                if "".join(word[0] for word in suffix).upper() == key:
                    seen[key][" ".join(suffix)] += 1
        return {
            key: counts.most_common(1)[0][0]
            for key, counts in sorted(seen.items())
            if sum(counts.values()) > 1
        }

    @staticmethod
    def _independent_bm25(documents: list[str]):
        terms = [Counter(words(doc)) for doc in documents]
        post = defaultdict(list)
        lengths = [sum(row.values()) for row in terms]
        average = mean(lengths) or 1
        n = len(terms)
        for i, row in enumerate(terms):
            for term, count in row.items():
                normalizer = count + 1.2 * (0.25 + 0.75 * lengths[i] / average)
                post[term].append((i, count * 2.2 / normalizer))
        return {
            term: (
                np.array([p[0] for p in group]),
                np.array([p[1] for p in group])
                * math.log1p((n - len(group) + 0.5) / (len(group) + 0.5)),
            )
            for term, group in post.items()
        }

    async def query(self, text: str):
        if text not in self._query_cache:
            self._query_cache[text] = await self.embedder.query(text, "hybrid")
        return self._query_cache[text]

    async def scores(self, text: str, operative: bool, control: bool = False):
        key = (text, operative, control)
        if key in self._score_cache:
            return self._score_cache[key]
        dense, sparse = await self.query(text)
        dense_vector = np.asarray(dense, dtype=np.float32)
        dense_scores = self.dense @ (dense_vector / np.linalg.norm(dense_vector))
        sparse_scores = np.zeros(len(self.hits), dtype=np.float32)
        if control:
            for term in set(words(text)):
                if term in self._bm25:
                    ids, values = self._bm25[term]
                    sparse_scores[ids] += values
        elif sparse is not None:
            n = int(self.operative.sum()) if operative else len(self.hits)
            for term, value in zip(sparse.indices, sparse.values, strict=True):
                if term not in self.postings:
                    continue
                ids, weights = self.postings[term]
                idf_key = (term, operative)
                if idf_key not in self._idf_cache:
                    df = int(self.operative[ids].sum()) if operative else len(ids)
                    self._idf_cache[idf_key] = math.log1p((n - df + 0.5) / (df + 0.5))
                sparse_scores[ids] += value * self._idf_cache[idf_key] * weights
        if operative:
            dense_scores[~self.operative] = -np.inf
            sparse_scores[~self.operative] = 0
        self._score_cache[key] = (dense_scores, sparse_scores)
        return dense_scores, sparse_scores

    def order(self, values: np.ndarray, limit: int, *, positive: bool = False) -> list[int]:
        ordered = np.argsort(-values, kind="stable")
        return [
            int(i)
            for i in ordered[:limit]
            if np.isfinite(values[i]) and (values[i] > 0 or not positive)
        ]

    async def legs(self, query: str, trial: Trial) -> tuple[list[int], list[int]]:
        dense, sparse = await self.scores(query, trial.operative, trial.sparse_control)
        return self.order(dense, trial.depth), self.order(sparse, trial.depth, positive=True)

    async def rank(self, query: str, trial: Trial) -> tuple[list[int], set[int]]:
        dense, sparse = await self.legs(query, trial)
        scores = defaultdict(float)
        for weight, ranked in zip(
            (1 - trial.sparse_weight, trial.sparse_weight), (dense, sparse), strict=True
        ):
            if weight == 0:
                continue
            for pos, i in enumerate(ranked):
                index = self.aliases[i] if trial.canonicalize else i
                scores[index] += weight / (trial.rrf_constant + pos)
        literals = set(IDENTIFIER.findall(query))
        for i in scores:
            if trial.doc16_downweight and self.hits[i].document_id == "doc_16":
                scores[i] *= 0.70
            if trial.literal_boost and literals:
                scores[i] *= 1 + 0.12 * len(literals.intersection(IDENTIFIER.findall(self.text[i])))
        return sorted(scores, key=lambda i: (-scores[i], self.ids[i])), set(dense) | set(sparse)

    def deduplicate(self) -> dict:
        exact = defaultdict(list)
        inverted = defaultdict(list)
        sets = []
        for i, hit in enumerate(self.hits):
            exact[self.clean[i]].append(i)
            shingle_set = shingles(self.clean[i])
            sets.append(shingle_set)
            for term in shingle_set:
                inverted[term].append(i)
        intersections = Counter(
            (i, j)
            for indices in inverted.values()
            for i, j in combinations(indices, 2)
            if 0.85 <= len(sets[i]) / max(1, len(sets[j])) <= 1 / 0.85
        )
        near = []
        for (i, j), common in intersections.items():
            union = len(sets[i]) + len(sets[j]) - common
            if not union or common / union < 0.85:
                continue
            if self.clean[i] == self.clean[j]:
                continue
            left, right = self.hits[i], self.hits[j]
            guard = (
                NEGATIVE.findall(self.clean[i]) != NEGATIVE.findall(self.clean[j])
                or NUMBER.findall(self.clean[i]) != NUMBER.findall(self.clean[j])
                or (left.document_id, left.section) != (right.document_id, right.section)
            )
            near.append(
                {
                    "left": left.chunk_id,
                    "right": right.chunk_id,
                    "jaccard": common / union,
                    "scope_or_material_differences": guard,
                    "review_status": "candidate_only",
                }
            )
        for group in exact.values():
            groups = defaultdict(list)
            for i in group:
                hit = self.hits[i]
                groups[(hit.document_id, hit.page, hit.section, hit.regulatory_status)].append(i)
            for same_anchor in groups.values():
                if len(same_anchor) > 1:
                    for i in same_anchor:
                        self.aliases[i] = same_anchor[0]
        return {
            "threshold": 0.85,
            "exact_clusters": [
                [self.hits[i].chunk_id for i in group] for group in exact.values() if len(group) > 1
            ],
            "near_duplicate_candidates": near,
            "confirmed_same_anchor_aliases": {
                self.hits[i].chunk_id: self.hits[j].chunk_id
                for i, j in self.aliases.items()
                if i != j
            },
            "legal_cross_source_equivalents_approved": 0,
        }

    async def run(self, row: dict, trial: Trial) -> tuple[list[int], list[int], set[int], int]:
        raw = row["scenario"]
        analysis = lexical_analysis(raw)
        allocation = {}
        pool = set()
        votes = defaultdict(float)
        query_count = 0
        for element in (
            analysis.elements if trial.queries in {"lexical", "pool", "anchored"} else ()
        ):
            local = defaultdict(float)
            for query in element.queries:
                rank, candidates = await self.rank(query, trial)
                query_count += 1
                pool.update(candidates)
                for pos, i in enumerate(
                    rank[: max(12, trial.context_limit)] if trial.queries == "lexical" else rank
                ):
                    local[i] += 1 / (60 + pos + 1)
                    votes[i] += 1 / (60 + pos + 1)
            allocation[element.id] = [
                self.hits[i]
                for i in sorted(local, key=lambda i: (-local[i], self.hits[i].chunk_id))
            ]
        if trial.queries not in {"lexical", "pool"}:
            query = raw
            if trial.queries == "glossary":
                additions = [
                    phrase
                    for key, phrase in self.glossary.items()
                    if re.search(rf"\b{key}\b", raw, re.I)
                ]
                query = " ".join((raw, *additions[:3]))
            rank, candidates = await self.rank(query, trial)
            query_count += 1
            pool.update(candidates)
            for pos, i in enumerate(rank):
                votes[i] += (3 if trial.queries == "anchored" else 1) / (60 + pos + 1)
        ordered = sorted(votes, key=lambda i: (-votes[i], self.ids[i]))
        if trial.candidate_page_diverse:
            first_per_page = {}
            repetitions = []
            for i in ordered:
                hit = self.hits[i]
                key = hit.document_id, hit.page
                if key in first_per_page:
                    repetitions.append(i)
                else:
                    first_per_page[key] = i
            ordered = [*first_per_page.values(), *repetitions]
        selection = ordered
        if trial.page_policy == "allocation" and allocation:
            selection = [
                self.by_chunk[hit.chunk_id]
                for hit in _allocate_evidence(allocation, trial.context_limit).chunks
            ]
        elif trial.page_policy in {"diverse", "relaxed"}:
            pages = Counter()
            first, deferred = [], []
            for i in ordered:
                hit = self.hits[i]
                anchor = hit.document_id, hit.page
                (
                    first
                    if pages[anchor] < (1 if trial.page_policy == "diverse" else 2)
                    else deferred
                ).append(i)
                pages[anchor] += 1
            selection = [*first, *deferred]
        context = []
        budget = trial.token_limit
        for i in selection:
            if self.tokens[i] > budget:
                continue
            context.append(i)
            budget -= self.tokens[i]
            if len(context) == trial.context_limit:
                break
        if trial.neighbors:
            for i in context[:3]:
                hit = self.hits[i]
                a = words(hit.trusted_text)
                for j in self.by_page[hit.document_id, hit.page]:
                    candidate = self.hits[j]
                    b = words(candidate.trusted_text)
                    if (
                        j not in context
                        and self.operative[j]
                        and len(a) >= 8
                        and len(b) >= 8
                        and self.tokens[j] <= budget + self.tokens[context[-1]]
                        and (a[-8:] == b[:8] or b[-8:] == a[:8])
                    ):
                        context[-1] = j
                        return ordered, context, pool, query_count
        return ordered, context, pool, query_count


def support_sets(point: dict) -> list[set[tuple[str, int]]]:
    if explicit := point.get("acceptable_support_sets"):
        return [set(map(tuple, support)) for support in explicit]
    if required := point.get("required_evidence_groups"):
        return [set(map(tuple, support)) for support in product(*required)]
    return [{tuple(anchor)} for anchor in point["acceptable_citations"]]


def evidence_metrics(row: dict, lab: Lab, selected: list[int], status: list[str]) -> dict:
    matched_weight = soft_weight = weight = 0.0
    valid_indexes = set()
    understood = {}
    for point in row["key_points"]:
        supports = support_sets(point)
        if not supports:
            continue
        expected = set.union(*supports)
        scope = point.get(
            "evidence_scope", "unsettled" if point["type"] == "open_question" else "current"
        )
        relevant = {
            i
            for i in selected
            if (lab.hits[i].document_id, lab.hits[i].page) in expected
            and (
                scope == "historical"
                or (
                    status[i] in ({"candidate"} if scope == "current" else OPERATIVE)
                    and (
                        scope != "current"
                        or not current_scope_excluded(
                            lab.hits[i], row.get("expect", {}).get("must_not_cite_as_current", [])
                        )
                    )
                )
            )
        }
        anchors = {(lab.hits[i].document_id, lab.hits[i].page) for i in relevant}
        soft = max(len(support & anchors) / len(support) for support in supports)
        matched_weight += point["weight"] * (soft == 1)
        soft_weight += point["weight"] * soft
        weight += point["weight"]
        valid_indexes.update(relevant)
        understood[point["id"]] = soft
    tokens = sum(lab.tokens[i] for i in selected)
    hitdocs = {lab.hits[i].document_id for i in valid_indexes if status[i] == "candidate"}
    required_docs = set(row.get("expect", {}).get("must_rely_on", []))
    return {
        "strict_weighted_coverage": matched_weight / weight if weight else None,
        "soft_weighted_coverage": soft_weight / weight if weight else None,
        "precision": len(valid_indexes) / len(selected) if selected and weight else None,
        "context_tokens": tokens,
        "context_chunks": len(selected),
        "distinct_passages": len({lab.clean[i] for i in selected}),
        "token_waste": tokens - sum(lab.tokens[i] for i in valid_indexes) if weight else None,
        "joint_authority_documents": required_docs <= hitdocs if required_docs else None,
        "irrelevant_tokens_no_gold": tokens if not weight else None,
        "missing_key_points": [key for key, value in understood.items() if value < 1],
    }


def page_stats(row: dict, lab: Lab, indexes: list[int]) -> dict:
    return score_scenario(row, [lab.hits[i] for i in indexes])


async def self_retrieval(lab: Lab, rows: list[dict], ocr: Path | None) -> list[dict]:
    inspected = set()
    if ocr is not None and ocr.is_file():
        with ocr.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("status") == "compared":
                    inspected.add((row["document_id"], row["page"]))
    results = []
    for row in rows:
        for point in row["key_points"]:
            for item in point["candidate_evidence"]:
                quote = item.get("quote")
                if not quote:
                    continue
                anchor = item["document_id"], item["page"]
                query = normalize_quote(quote)
                target = lab.by_page[anchor]
                exact = {i for i in target if query in lab.clean[i]}
                anywhere = (
                    {i for i, text in enumerate(lab.clean) if query in text} if not exact else exact
                )
                dense, sparse = await lab.legs(quote, Trial("self", depth=100, operative=False))
                hybrid, _ = await lab.rank(quote, Trial("self", depth=100, operative=False))
                ranks = {"dense": dense, "sparse": sparse, "hybrid": hybrid}
                match = {
                    mode: {
                        "source_page_top3": bool(set(rank[:3]) & set(target)),
                        "exact_passage_top3": bool(set(rank[:3]) & exact),
                        "exact_passage_rank": next(
                            (pos for pos, i in enumerate(rank, 1) if i in exact), None
                        ),
                    }
                    for mode, rank in ranks.items()
                }
                if exact:
                    diagnosis = (
                        "ranked_below_3"
                        if not match["hybrid"]["exact_passage_top3"]
                        else "retrieved"
                    )
                elif any(lab.hits[i].document_id == anchor[0] for i in anywhere):
                    diagnosis = "same_document_other_page_candidate"
                elif not target:
                    diagnosis = "source_page_has_no_indexed_chunk"
                else:
                    boundary = any(
                        query in f"{lab.clean[a]} {lab.clean[b]}"
                        for a in target
                        for b in target
                        if a != b
                    )
                    diagnosis = (
                        "possible_chunk_boundary" if boundary else "quote_not_contiguous_in_index"
                    )
                results.append(
                    {
                        "scenario": row["id"],
                        "key_point": point["id"],
                        "document_id": anchor[0],
                        "page": anchor[1],
                        "quote_sha256": hashlib.sha256(query.encode()).hexdigest(),
                        "known_source_check": item.get("source_check"),
                        "new_ocr_comparison_available": anchor in inspected,
                        "diagnosis": diagnosis,
                        "metrics": match,
                    }
                )
    return results


async def miss_taxonomy(
    lab: Lab, row: dict, top_trial: Trial, strict_context: list[int]
) -> list[dict]:
    results = []
    raw = row["scenario"]
    analysis = lexical_analysis(raw)
    analyzer = list(dict.fromkeys(query for e in analysis.elements for query in e.queries))
    for point in row["key_points"]:
        targets = set(map(tuple, point["acceptable_citations"]))
        source = {i for anchor in targets for i in lab.by_page[anchor]}
        if not targets:
            results.append({"id": point["id"], "reason": "no_gold", "ranks": {}})
            continue
        passage = {
            i
            for item in point["candidate_evidence"]
            for i in lab.by_page[item["document_id"], item["page"]]
            if item.get("quote") and normalize_quote(item["quote"]) in lab.clean[i]
        }
        ranks = {}
        for name, queries in (
            ("raw", [raw]),
            ("lexical_analyzer", analyzer),
            ("oracle", [point["text"]]),
        ):
            best = {}
            for query in queries:
                diagnostic = Trial("diagnostic", depth=100, operative=False)
                dense, sparse = await lab.legs(query, diagnostic)
                ranked, _ = await lab.rank(query, diagnostic)
                for mode, ranking in (("dense", dense), ("sparse", sparse), ("hybrid", ranked)):
                    for category, lookup in (("page", source), ("passage", passage)):
                        result = next(
                            (pos for pos, i in enumerate(ranking, 1) if i in lookup), None
                        )
                        key = f"{mode}_{category}"
                        current = best.get(key)
                        if key not in best or (
                            result is not None and (current is None or result < current)
                        ):
                            best[key] = result
            ranks[name] = best
        fused, _, pool, _ = await lab.run(row, top_trial)
        if source.intersection(strict_context):
            label = "source_page_selected"
        elif not source:
            label = "source_mapping_or_extraction"
        elif not passage and point["candidate_evidence"]:
            label = "chunking_or_extraction"
        elif source.intersection(fused[:10]):
            label = "context_selection"
        elif source.intersection(pool) and (ranks["raw"]["hybrid_page"] or 101) > 10:
            label = "fusion_or_depth"
        elif (ranks["oracle"]["hybrid_page"] or 101) <= 10:
            label = "query_formulation"
        elif any(lab.aliases[i] in strict_context for i in source):
            label = "confirmed_duplicate_measurement_artifact"
        else:
            label = "candidate_retrieval"
        results.append({"id": point["id"], "reason": label, "ranks": ranks})
    return results


def chunk_audit(lab: Lab) -> dict:
    starts = Counter(
        line
        for text in lab.text
        for line in {part.strip() for part in text.splitlines()[:2]}
        if 5 <= len(line) <= 140
    )
    overlaps = set()
    for (doc, page), indices in lab.by_page.items():
        for i in indices:
            a = words(lab.clean[i])
            for j in (*indices, *lab.by_page.get((doc, page + 1), [])):
                if i == j:
                    continue
                b = words(lab.clean[j])
                if len(a) >= 8 and len(b) >= 8 and a[-8:] == b[:8]:
                    overlaps.add((i, j))
    return {
        "chunks": len(lab.hits),
        "min_tokens": min(lab.tokens),
        "mean_tokens": mean(lab.tokens),
        "p95_tokens": sorted(lab.tokens)[math.ceil(len(lab.tokens) * 0.95) - 1],
        "max_tokens": max(lab.tokens),
        "chunks_at_or_over_embedding_limit": sum(n >= MAX_DENSE_TOKENS for n in lab.tokens),
        "query_instruction": QUERY_PREFIX,
        "max_dense_tokens": MAX_DENSE_TOKENS,
        "repeated_start_line_candidates": [
            {"text": line, "chunks": count} for line, count in starts.most_common(25) if count > 2
        ],
        "overlap_neighbors": len(overlaps),
        "cross_page_overlap_neighbors": sum(
            lab.hits[a].page != lab.hits[b].page for a, b in overlaps
        ),
    }


def aggregate_runs(rows: list[dict]) -> dict:
    fields = (
        "recall10",
        "recall20",
        "recall50",
        "pooled_recall40",
        "unselected_union_recall",
        "context_recall",
        "alternative_aware_at10",
        "strict_weighted_coverage",
        "soft_weighted_coverage",
        "precision",
        "context_tokens",
        "context_chunks",
        "distinct_passages",
        "token_waste",
        "joint_authority_documents",
        "irrelevant_tokens_no_gold",
        "redundant_top10",
        "redundant_context",
        "offline_ranking_ms",
        "query_count",
    )
    return {key: mean_valid([row.get(key) for row in rows]) for key in fields}


async def evaluate_trial(lab: Lab, rows: list[dict], trial: Trial, statuses: dict) -> dict:
    results = []
    for row in rows:
        start = perf_counter()
        ordered, context, candidates, query_count = await lab.run(row, trial)
        elapsed = (perf_counter() - start) * 1000
        status = statuses[row["as_of_date"]]
        top10 = page_stats(row, lab, ordered[:10])
        evidence = evidence_metrics(row, lab, context, status)
        results.append(
            {
                "id": row["id"],
                "recall10": top10["recall"],
                "recall20": page_stats(row, lab, ordered[:20])["recall"],
                "recall50": page_stats(row, lab, ordered[:50])["recall"],
                "pooled_recall40": page_stats(row, lab, ordered[:40])["recall"],
                "unselected_union_recall": page_stats(row, lab, list(candidates))["recall"],
                "context_recall": page_stats(row, lab, context)["recall"],
                "alternative_aware_at10": evidence_metrics(row, lab, ordered[:10], status)[
                    "strict_weighted_coverage"
                ],
                **evidence,
                "redundant_top10": len(ordered[:10]) - len({lab.clean[i] for i in ordered[:10]}),
                "redundant_context": len(context) - len({lab.clean[i] for i in context}),
                "offline_ranking_ms": elapsed,
                "query_count": query_count,
                "missing_pages_top10": top10["missing_pages"],
                "missing_pages_context": page_stats(row, lab, context)["missing_pages"],
                "context_chunk_ids": [lab.hits[i].chunk_id for i in context],
            }
        )
    return {
        "configuration": asdict(trial),
        "aggregate": aggregate_runs(results),
        "scenarios": results,
    }


async def parity(
    lab: Lab, client: AsyncQdrantClient, rows: list[dict], configs: list[Trial]
) -> dict:
    manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
    if manifest is None or manifest.point_count != len(lab.hits):
        raise ValueError("The isolated Qdrant alias does not match the artifact point count")
    artifact_id = lab.header["manifest"]["fingerprint"]
    if artifact_id not in {manifest.fingerprint, manifest.inputs.get("vector_origin_fingerprint")}:
        raise ValueError("Qdrant belongs to a different vector generation")
    from planner.retrieval_audit import FILTER

    class Cache:
        async def query(self, text, _mode):
            return await lab.query(text)

    retriever = Retriever(client, Cache(), collection=manifest.collection)
    checks = []
    for row in rows[:8]:
        for mode in ("dense", "sparse", "hybrid"):
            query = row["scenario"]
            source = Trial("parity", depth=32, operative=False)
            if mode == "hybrid":
                local, _ = await lab.rank(query, source)
            else:
                dense, sparse = await lab.legs(query, source)
                local = dense if mode == "dense" else sparse
            remote = await retriever.search(query, mode=mode, limit=10)
            text_ids = [lab.hits[i].chunk_id for i in local[:10]]
            remote_ids = [hit.chunk_id for hit in remote]
            checks.append(
                {
                    "id": row["id"],
                    "mode": mode,
                    "exact_order": text_ids == remote_ids,
                    "overlap_at_10": len(set(text_ids) & set(remote_ids)) / max(1, len(remote_ids)),
                }
            )
    winning = {}
    for cfg in configs:
        # These are raw single-query experiments. Re-run their retrieval legs in Qdrant.
        if cfg.queries != "raw" or cfg.sparse_control or cfg.canonicalize:
            continue
        original = lab.legs

        async def remote_legs(query, trial):
            filt = FILTER if trial.operative else None
            results = []
            for kind in ("dense", "sparse"):
                results.append(
                    [
                        lab.by_chunk[hit.chunk_id]
                        for hit in await retriever.search(
                            query, mode=kind, limit=trial.depth, filters=filt
                        )
                    ]
                )
            return tuple(results)

        lab.legs = remote_legs
        try:
            winning[cfg.name] = await evaluate_trial(lab, rows, cfg, lab._statuses)
        finally:
            lab.legs = original
    return {
        "qdrant_fingerprint": manifest.fingerprint,
        "exact": sum(r["exact_order"] for r in checks),
        "total": len(checks),
        "mean_top10_overlap": {
            kind: mean(r["overlap_at_10"] for r in checks if r["mode"] == kind)
            for kind in ("dense", "sparse", "hybrid")
        },
        "checks": checks,
        "qdrant_leg_replays": winning,
        "notes": "Dense cosine and sparse IDF dot products use stored vectors. Local tie order differs. Native Qdrant RRF is separately compared to local k=2 ranks.",
    }


async def run(args):
    file_hash = hashlib.sha256(args.eval.read_bytes()).hexdigest()
    rows = read_scenarios(args.eval)
    if len(rows) != 22 or {row["id"] for row in rows} != {f"S{i:02}" for i in range(1, 23)}:
        raise ValueError("Use the frozen 22-case optimization split")
    lab = Lab(args.artifact, LocalEmbeddings(args.model_cache))
    lab.tokens = [lab.embedder.token_count(text) for text in lab.text]
    if args.serving_replay:
        if not args.qdrant_url:
            raise ValueError("The serving replay requires an isolated Qdrant endpoint")
        await serving_replay(lab, rows, args.output, args.qdrant_url)
        return
    if args.depth_followup:
        resolver = AmendmentResolver.load()
        lab._statuses = {
            as_of: [
                resolver.annotate(hit, as_of=date.fromisoformat(as_of)).status for hit in lab.hits
            ]
            for as_of in {row["as_of_date"] for row in rows}
        }
        for row in rows:
            await lab.query(row["scenario"])
        trials = [
            Trial("deep_sparse_page_pool", sparse_weight=1, depth=100, candidate_page_diverse=True),
            Trial(
                "deep_weighted_page_pool",
                sparse_weight=0.8,
                rrf_constant=20,
                depth=100,
                candidate_page_diverse=True,
            ),
        ]
        results = [await evaluate_trial(lab, rows, trial, lab._statuses) for trial in trials]
        write_json(args.output / "depth_followup.json", results)
        if args.qdrant_url:
            client = AsyncQdrantClient(url=args.qdrant_url, timeout=30, check_compatibility=False)
            try:
                write_json(
                    args.output / "depth_followup_parity.json",
                    await parity(lab, client, rows, trials),
                )
            finally:
                await client.close()
        return
    if args.pilot:
        await embedding_pilot(lab, rows, args.output)
        return
    duplicates = lab.deduplicate()
    duplicate_hash = hashlib.sha256(json.dumps(duplicates, sort_keys=True).encode()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(
        args.output / "frozen_inputs.json",
        {
            "optimization_sha256": file_hash,
            "artifact_manifest": lab.header["manifest"],
            "duplicate_mapping_sha256": duplicate_hash,
            "holdout_used": False,
        },
    )
    write_json(args.output / "duplicates.json", duplicates)
    write_json(args.output / "chunks.json", chunk_audit(lab))
    resolver = AmendmentResolver.load()
    lab._statuses = {
        as_of: [resolver.annotate(hit, as_of=date.fromisoformat(as_of)).status for hit in lab.hits]
        for as_of in {row["as_of_date"] for row in rows}
    }
    # Warm all non-oracle query embeddings once. Timings below measure ranking and selection.
    for row in rows:
        analysis = lexical_analysis(row["scenario"])
        for query in dict.fromkeys(
            [row["scenario"], *(q for item in analysis.elements for q in item.queries)]
        ):
            await lab.query(query)
    experiments = []
    for trial in TRIALS:
        if trial.queries == "glossary":
            for row in rows:
                raw = row["scenario"]
                additions = [
                    phrase
                    for key, phrase in lab.glossary.items()
                    if re.search(rf"\b{key}\b", raw, re.I)
                ]
                await lab.query(" ".join((raw, *additions[:3])))
        experiments.append(await evaluate_trial(lab, rows, trial, lab._statuses))
        print(
            "trial",
            trial.name,
            round(experiments[-1]["aggregate"]["strict_weighted_coverage"], 4),
            flush=True,
        )
    best_round = max(
        (
            i
            for i in range(len(experiments))
            if experiments[i]["configuration"]["operative"]
            and experiments[i]["configuration"]["queries"] == "raw"
            and not experiments[i]["configuration"]["sparse_control"]
        ),
        key=lambda i: experiments[i]["aggregate"]["strict_weighted_coverage"],
    )
    base = TRIALS[best_round]
    from dataclasses import replace

    refinements = [
        replace(base, name=f"{base.name}_context{limit}", context_limit=limit)
        for limit in (10, 12, 14)
    ] + [
        replace(base, name=f"{base.name}_relaxed", context_limit=12, page_policy="relaxed"),
        replace(base, name=f"{base.name}_neighbor", context_limit=12, neighbors=True),
    ]
    for trial in refinements:
        experiments.append(await evaluate_trial(lab, rows, trial, lab._statuses))
        print(
            "trial",
            trial.name,
            round(experiments[-1]["aggregate"]["strict_weighted_coverage"], 4),
            flush=True,
        )
    best = max(
        (
            r
            for r in experiments
            if r["configuration"]["operative"]
            and r["configuration"]["queries"] == "raw"
            and not r["configuration"]["sparse_control"]
        ),
        key=lambda r: (
            r["aggregate"]["strict_weighted_coverage"],
            r["aggregate"]["recall10"],
            -r["aggregate"]["context_tokens"],
        ),
    )
    winner = Trial(**best["configuration"])
    baseline = experiments[1]
    pairs = [
        (a["strict_weighted_coverage"], b["strict_weighted_coverage"])
        for a, b in zip(baseline["scenarios"], best["scenarios"], strict=True)
        if a["strict_weighted_coverage"] is not None and b["strict_weighted_coverage"] is not None
    ]
    summary = {
        "benchmark_kind": "offline optimization experiment",
        "gold_sha256": file_hash,
        "evidence_group_policy": "OR between acceptable support sets; AND within a set. Existing individual page alternatives are singleton sets.",
        "aliased_gold_credit_policy": "Only same-document/page/section exact aliases. No cross-source near-duplicate credit.",
        "experiments": experiments,
        "winner": winner.name,
        "paired_context_delta": paired_interval([a for a, _ in pairs], [b for _, b in pairs]),
        "glossary_from_corpus": lab.glossary,
    }
    write_json(args.output / "experiments.json", summary)
    if args.qdrant_url:
        client = AsyncQdrantClient(url=args.qdrant_url, timeout=30, check_compatibility=False)
        try:
            write_json(
                args.output / "parity.json",
                await parity(lab, client, rows, [base, winner] if base != winner else [winner]),
            )
        finally:
            await client.close()
    diagnostic = await self_retrieval(lab, rows, args.ocr)
    write_json(
        args.output / "self_retrieval.json",
        {
            "quotes": len(diagnostic),
            "summary": {
                kind: {
                    metric: mean(r["metrics"][kind][metric] for r in diagnostic)
                    for metric in ("source_page_top3", "exact_passage_top3")
                }
                for kind in ("dense", "sparse", "hybrid")
            },
            "causes": dict(Counter(r["diagnosis"] for r in diagnostic)),
            "records": diagnostic,
        },
    )
    selected = {
        record["id"]: [lab.by_chunk[k] for k in record["context_chunk_ids"]]
        for record in best["scenarios"]
    }
    taxonomy = []
    for row in rows:
        taxonomy.append(
            {
                "id": row["id"],
                "key_points": await miss_taxonomy(lab, row, winner, selected[row["id"]]),
            }
        )
        print("diagnostic", row["id"], flush=True)
    write_json(args.output / "miss_taxonomy.json", taxonomy)
    if hashlib.sha256(args.eval.read_bytes()).hexdigest() != file_hash:
        raise RuntimeError("The optimization dataset changed during the run")


async def embedding_pilot(lab: Lab, rows: list[dict], output: Path) -> None:
    """Try embedding-text changes on a fixed, gold-independent candidate pool."""
    resolver = AmendmentResolver.load()
    statuses = {
        as_of: [resolver.annotate(hit, as_of=date.fromisoformat(as_of)).status for hit in lab.hits]
        for as_of in {row["as_of_date"] for row in rows}
    }
    base_trial = Trial("fixed_pool", depth=20, sparse_weight=0.65, rrf_constant=20)
    retrieval = []
    sample = set()
    for row in rows:
        rank, _ = await lab.rank(row["scenario"], base_trial)
        selected = rank[:12]
        retrieval.append(selected)
        sample.update(selected)
    indexed = sorted(sample)
    repeats = defaultdict(set)
    for hit, text in zip(lab.hits, lab.text, strict=True):
        for line in text.splitlines():
            if re.match(
                r"(?i)^(?:page\s+\d+|\d+\s+of\s+\d+|www\.|copyright|telephone:|fax:|©)", line
            ):
                repeats[hit.document_id, line].add(hit.page)
    filtered = [
        "\n".join(
            line
            for line in lab.text[i].splitlines()
            if len(repeats.get((lab.hits[i].document_id, line), ())) < 3
        )
        or lab.text[i]
        for i in indexed
    ]
    headings = [
        f"{Path(lab.hits[i].document_name).stem} {lab.hits[i].source_date or ''} "
        f"{lab.hits[i].section or ''}\n"
        for i in indexed
    ]
    variants = {
        "dense_header": [
            heading + lab.text[i] for heading, i in zip(headings, indexed, strict=True)
        ],
        "dense_safe_boilerplate_removal": filtered,
        "dense_header_and_safe_boilerplate_removal": [
            heading + text for heading, text in zip(headings, filtered, strict=True)
        ],
    }
    text_to_vector = {}
    for name, texts in variants.items():
        missing = list(
            dict.fromkeys(
                text
                for text, i in zip(texts, indexed, strict=True)
                if text != lab.text[i]
                and text not in text_to_vector
                and lab.embedder.token_count(text) <= MAX_DENSE_TOKENS
            )
        )
        for offset in range(0, len(missing), 16):
            batch = missing[offset : offset + 16]
            vectors = await asyncio.to_thread(lab.embedder.passage_batch, batch)
            text_to_vector.update(zip(batch, (value for value, _ in vectors), strict=True))
        print("pilot_embeddings", name, len(missing), flush=True)
    modes = {"dense_original": dict(zip(indexed, lab.dense[indexed], strict=True))}
    for name, texts in variants.items():
        modes[name] = {
            i: np.asarray(text_to_vector.get(text, lab.dense[i]))
            for text, i in zip(texts, indexed, strict=True)
        }
    output_rows = {}
    for name, vectors in modes.items():
        results = []
        for row, pool in zip(rows, retrieval, strict=True):
            started = perf_counter()
            query, _ = await lab.query(row["scenario"])
            dense = sorted(pool, key=lambda i: (-float(vectors[i] @ query), lab.ids[i]))
            context = []
            pages = set()
            for i in dense:
                hit = lab.hits[i]
                key = hit.document_id, hit.page
                if key not in pages:
                    context.append(i)
                    pages.add(key)
            context = (context + [i for i in dense if i not in context])[:8]
            gold = page_stats(row, lab, dense[:10])
            results.append(
                {
                    "id": row["id"],
                    "recall10": gold["recall"],
                    **evidence_metrics(row, lab, context, statuses[row["as_of_date"]]),
                    "offline_ranking_ms": (perf_counter() - started) * 1000,
                }
            )
        output_rows[name] = {"aggregate": aggregate_runs(results), "scenarios": results}
    write_json(
        output / "embedding_pilot.json",
        {
            "purpose": "Fixed-pool dense rerank pilot; no serving collection or payload changes",
            "candidate_limit": 12,
            "unique_chunks_embedded": len(indexed),
            "generated_vector_count": len(text_to_vector),
            "safe_boilerplate_changed_chunks": sum(
                text != lab.text[i] for text, i in zip(filtered, indexed, strict=True)
            ),
            "variants": output_rows,
        },
    )


async def serving_replay(lab: Lab, rows: list[dict], output: Path, url: str) -> None:
    """Compare the serving retrieval and amendment functions with paired lexical analyses."""
    from time import monotonic

    resolver = AmendmentResolver.load()
    client = AsyncQdrantClient(url=url, timeout=30, check_compatibility=False)
    try:
        manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
        if manifest is None:
            raise ValueError("A complete index is required")
        artifact_fingerprint = lab.header["manifest"]["fingerprint"]
        if artifact_fingerprint not in {
            manifest.fingerprint,
            manifest.inputs.get("vector_origin_fingerprint"),
        }:
            raise ValueError("Serving replay requires the same indexed vectors")

        class ReplayCache:
            async def query(self, text, _mode):
                return await lab.query(text)

            def token_count(self, text):
                return lab.embedder.token_count(text)

        retriever = Retriever(client, ReplayCache(), collection=manifest.collection)
        data = defaultdict(list)
        for row in rows:
            scenario = row["scenario"]
            as_of = date.fromisoformat(row["as_of_date"])
            analysis = lexical_analysis(scenario)
            for query in dict.fromkeys(
                [scenario, *(q for e in analysis.elements for q in e.queries)]
            ):
                await lab.query(query)
            status = [resolver.annotate(hit, as_of=as_of).status for hit in lab.hits]
            for index in (0, 1, 2) if int(row["id"][1:]) % 2 else (1, 2, 0):
                profile, chunks = (
                    ("analyzer_rrf", 8),
                    ("sparse_page_diverse_12", 12),
                    ("sparse_page_diverse_14", 14),
                )[index]
                started = perf_counter()
                initial = await retrieve_evidence(
                    analysis,
                    retriever,
                    context_limit=chunks,
                    sparse_scenario=scenario if index else None,
                )
                state = PipelineState(
                    scenario,
                    RequestContext(RequestBudget(Decimal(0))),
                    monotonic() + 60,
                    analysis,
                    initial,
                    True,
                    6000 if index else None,
                )
                expanded = await resolver.resolve(state, retriever, as_of=as_of)
                elapsed = (perf_counter() - started) * 1000
                seed = [lab.by_chunk[hit.chunk_id] for hit in initial.chunks]
                final = [lab.by_chunk[item.evidence.chunk_id] for item in expanded.chunks]
                data[profile].append(
                    {
                        "id": row["id"],
                        "initial": evidence_metrics(row, lab, seed, status),
                        "amendment_expanded": evidence_metrics(row, lab, final, status),
                        "initial_gold_page_recall": page_stats(row, lab, seed)["recall"],
                        "amendment_gold_page_recall": page_stats(row, lab, final)["recall"],
                        "retrieval_and_amendments_ms_cached_queries": elapsed,
                        "analyzer_concerns_with_evidence": sum(
                            bool(ids) for ids in initial.by_element.values()
                        ),
                        "analyzer_concerns": len(analysis.elements),
                        "all_initial_chunks_linked": set(hit.chunk_id for hit in initial.chunks)
                        == {k for ids in initial.by_element.values() for k in ids},
                    }
                )
            print("serving", row["id"], flush=True)

        def distribution(items, selector):
            ordered = sorted(value for entry in items if (value := selector(entry)) is not None)
            return {
                "mean": mean(ordered) if ordered else None,
                "p95": ordered[math.ceil(0.95 * len(ordered)) - 1] if ordered else None,
            }

        profiles = {}
        baseline = data["analyzer_rrf"]
        for profile, observations in data.items():
            paired = [
                (
                    old["amendment_expanded"]["strict_weighted_coverage"],
                    new["amendment_expanded"]["strict_weighted_coverage"],
                )
                for old, new in zip(baseline, observations, strict=True)
                if old["amendment_expanded"]["strict_weighted_coverage"] is not None
            ]
            profiles[profile] = {
                "initial_weighted_coverage": distribution(
                    observations, lambda x: x["initial"]["strict_weighted_coverage"]
                ),
                "expanded_weighted_coverage": distribution(
                    observations, lambda x: x["amendment_expanded"]["strict_weighted_coverage"]
                ),
                "expanded_precision": distribution(
                    observations, lambda x: x["amendment_expanded"]["precision"]
                ),
                "expanded_recall": distribution(
                    observations, lambda x: x["amendment_gold_page_recall"]
                ),
                "expanded_joint_authority": distribution(
                    observations, lambda x: x["amendment_expanded"]["joint_authority_documents"]
                ),
                "expanded_tokens": distribution(
                    observations, lambda x: x["amendment_expanded"]["context_tokens"]
                ),
                "context_latency_ms_cached_queries": distribution(
                    observations, lambda x: x["retrieval_and_amendments_ms_cached_queries"]
                ),
                "paired_expanded_delta": paired_interval(
                    [a for a, _ in paired], [b for _, b in paired]
                ),
                "scenarios_improved": sum(b > a for a, b in paired),
                "scenarios_regressed": sum(b < a for a, b in paired),
                "all_initial_evidence_linked": all(
                    r["all_initial_chunks_linked"] for r in observations
                ),
                "scenarios": observations,
            }
        write_json(
            output / "serving_replay.json",
            {
                "index_fingerprint": manifest.fingerprint,
                "analysis_mode": "same offline lexical query fixture for each profile",
                "phase": "actual Qdrant-backed serving retrieval and amendment expansion",
                "profiles": profiles,
            },
        )
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, default=Path("data/processed/index-v1.jsonl.gz"))
    parser.add_argument("--eval", type=Path, default=Path("eval/scenarios.jsonl"))
    parser.add_argument("--model-cache", type=Path, default=Path("data/processed/models"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--qdrant-url")
    parser.add_argument("--ocr", type=Path)
    parser.add_argument(
        "--pilot", action="store_true", help="Run the bounded isolated embedding-text pilot"
    )
    parser.add_argument("--serving-replay", action="store_true")
    parser.add_argument("--depth-followup", action="store_true")
    asyncio.run(run(parser.parse_args()))
