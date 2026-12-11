"""Local optimization-split retrieval comparisons with an offline lexical analyzer."""

import argparse
import asyncio
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import mean
from time import perf_counter
from uuid import uuid4

from qdrant_client import AsyncQdrantClient, models

from planner.amendments import AmendmentResolver, ResolvedEvidence
from planner.analyzer import ScenarioAnalysis
from planner.bootstrap import scroll_points
from planner.embeddings import LocalEmbeddings, Mode
from planner.indexer import write_json
from planner.knowledge import (
    DENSE_VECTOR_NAME,
    DENSE_VECTOR_SIZE,
    KNOWLEDGE_COLLECTION,
    SPARSE_VECTOR_NAME,
    Evidence,
    published_manifest,
)
from planner.pipeline import _allocate_evidence, retrieve_evidence
from planner.retrieval import EvidenceFilter, Retriever
from planner.retrieval_eval import current_scope_excluded, read_scenarios, score_scenario

FILTER = EvidenceFilter(
    excluded_content_types=("footnote_history", "revision_marked"),
    excluded_statuses=("non_operative",),
)
STOP = frozenset(
    "a an and the to from with in of for by as is are it on they their this that".split()
)
SPLIT = re.compile(r"[.;?!\n]+|\b(?:and|but|while|then|also)\b", re.I)


def lexical_analysis(scenario: str) -> ScenarioAnalysis:
    clauses = [" ".join(clause.split()) for clause in SPLIT.split(scenario)]
    clauses = [clause for clause in clauses if len(clause.split()) >= 4]
    broad = " ".join(scenario.split()).strip()[:120]
    elements = []
    for clause in (clauses or [broad])[:3]:
        phrases = [clause[:120]]
        terms = " ".join(
            word for word in re.findall(r"[\w-]+", clause) if word.casefold() not in STOP
        )
        if terms and terms[:120].casefold() != phrases[0].casefold():
            phrases.append(terms[:120])
        if not elements and all(broad.casefold() != phrase.casefold() for phrase in phrases):
            phrases.append(broad)
        elements.append(
            {"id": f"e{len(elements) + 1}", "concern": clause[:240], "queries": phrases}
        )
    return ScenarioAnalysis.model_validate({"elements": elements})


def coverage(row: dict, hits: list[ResolvedEvidence]) -> dict:
    current = {
        (item.evidence.document_id, item.evidence.page)
        for item in hits
        if item.status == "candidate"
        and not current_scope_excluded(
            item.evidence, row.get("expect", {}).get("must_not_cite_as_current", [])
        )
    }
    applicable = {
        (item.evidence.document_id, item.evidence.page)
        for item in hits
        if item.status in {"candidate", "review_required", "ambiguous"}
    }
    all_pages = {(item.evidence.document_id, item.evidence.page) for item in hits}
    passed = total = 0.0
    missed = []
    for point in row["key_points"]:
        groups = point.get("required_evidence_groups") or [point["acceptable_citations"]]
        if not any(groups):
            continue
        scope = point.get(
            "evidence_scope", "unsettled" if point["type"] == "open_question" else "current"
        )
        eligible = {"current": current, "unsettled": applicable, "historical": all_pages}[scope]
        total += point["weight"]
        if all(eligible.intersection(map(tuple, group)) for group in groups):
            passed += point["weight"]
        else:
            missed.append(point["id"])
    required = set(row.get("expect", {}).get("must_rely_on", ()))
    return {
        "key_point_evidence_coverage": passed / total if total else None,
        "missing_key_point_ids": missed,
        "joint_required_documents_met": required <= {doc for doc, _ in current}
        if required
        else None,
    }


class CachedEmbeddings(LocalEmbeddings):
    def __init__(self, cache: Path):
        super().__init__(cache)
        self.queries = {}

    async def query(self, text: str, mode: Mode):
        if text not in self.queries:
            self.queries[text] = await super().query(text, "hybrid")
        return self.queries[text]


class SparseWeighted(Retriever):
    async def search(self, query, *, mode="hybrid", limit=8, filters=None):
        if mode != "hybrid":
            return await super().search(query, mode=mode, limit=limit, filters=filters)
        rankings = [
            await super(SparseWeighted, self).search(
                query, mode=kind, limit=max(24, limit), filters=filters
            )
            for kind in ("dense", "sparse")
        ]
        scores = defaultdict(float)
        hits = {}
        for weight, ranked in zip((1, 3), rankings, strict=True):
            for rank, hit in enumerate(ranked, 1):
                scores[hit.chunk_id] += weight / (60 + rank)
                hits[hit.chunk_id] = hit
        return [
            hits[key].model_copy(update={"score": scores[key]})
            for key in sorted(scores, key=lambda key: (-scores[key], key))[:limit]
        ]


async def neighboring_context(
    retriever: Retriever, hits: list[Evidence], limit: int
) -> list[Evidence]:
    retained = hits[:limit]
    selected = {hit.chunk_id for hit in retained}
    for seed in retained[:3]:
        words = seed.trusted_text.casefold().split()
        if len(words) < 8:
            continue
        for candidate in await retriever.at_page(seed.document_id, seed.page):
            other = candidate.trusted_text.casefold().split()
            if candidate.chunk_id not in selected and (
                words[-8:] == other[:8] or other[-8:] == words[:8]
            ):
                return [*retained[: limit - 1], candidate]
    return retained


async def header_collection(client, embeddings, source: str) -> str:
    collection = f"nubra_audit_sparse_headers_{uuid4().hex[:12]}"
    await client.create_collection(
        collection,
        vectors_config={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=DENSE_VECTOR_SIZE, distance=models.Distance.COSINE
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: models.SparseVectorParams(modifier=models.Modifier.IDF)
        },
    )
    batch = []

    async def upload(points):
        def vectors():
            texts = []
            for point in points:
                item = point.payload
                title = Path(item["document_name"]).stem
                header = " ".join([title, item.get("source_date") or "", item.get("section") or ""])
                texts.append(f"{header}\n{item['retrieval_text']}")
            return list(embeddings.sparse.passage_embed(texts))

        sparse = await asyncio.to_thread(vectors)
        for point, value in zip(points, sparse, strict=True):
            point.vector[SPARSE_VECTOR_NAME] = models.SparseVector(
                indices=value.indices.tolist(), values=value.values.tolist()
            )
        await client.upsert(collection, points, wait=True)

    async for point in scroll_points(client, source, 64):
        batch.append(point)
        if len(batch) == 64:
            await upload(batch)
            batch = []
    if batch:
        await upload(batch)
    return collection


def diverse(hits: list[Evidence], limit: int) -> list[Evidence]:
    first = {}
    remaining = []
    for hit in hits:
        key = (hit.document_id, hit.page)
        if key in first:
            remaining.append(hit)
        else:
            first[key] = hit
    return [*first.values(), *remaining][:limit]


async def run(args):
    rows = read_scenarios(args.eval)
    resolver = AmendmentResolver.load()
    embeddings = CachedEmbeddings(Path("data/processed/models"))
    client = AsyncQdrantClient(url=args.qdrant_url, timeout=30, check_compatibility=False)
    try:
        manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
        if manifest is None:
            raise ValueError("Publish the local corpus index first")
        regular = Retriever(client, embeddings, collection=manifest.collection)
        weighted = SparseWeighted(client, embeddings, collection=manifest.collection)
        variants = {
            "scenario_dense": (regular, "dense", False),
            "scenario_sparse": (regular, "sparse", False),
            "scenario_rrf": (regular, "hybrid", False),
            "multi_dense": (regular, "dense", True),
            "multi_sparse": (regular, "sparse", True),
            "multi_rrf": (regular, "hybrid", True),
            "multi_sparse_weighted": (weighted, "hybrid", True),
            "multi_rrf_neighbor": (regular, "hybrid", True),
        }
        if args.filtered_only:
            variants = {
                "filtered_scenario_sparse": (regular, "sparse", False),
                "filtered_scenario_rrf": (regular, "hybrid", False),
                "filtered_scenario_sparse_weighted": (weighted, "hybrid", False),
                "filtered_scenario_sparse_diverse": (regular, "sparse", False),
            }
        header_seconds = None
        header_name = None
        if args.headers:
            ticking = perf_counter()
            header_name = await header_collection(client, embeddings, manifest.collection)
            header_seconds = round(perf_counter() - ticking, 3)
            variants["multi_weighted_sparse_headers"] = (
                SparseWeighted(client, embeddings, collection=header_name),
                "hybrid",
                True,
            )
        results = defaultdict(list)
        for row in rows:
            analysis = lexical_analysis(row["scenario"])
            as_of = date.fromisoformat(row["as_of_date"])
            queries = (
                list(
                    dict.fromkeys(
                        [row["scenario"], *(q for e in analysis.elements for q in e.queries)]
                    )
                )
                if not args.filtered_only
                else [row["scenario"]]
            )
            await asyncio.gather(*(embeddings.query(query, "hybrid") for query in queries))
            for key, (retriever, mode, multi) in variants.items():
                start = perf_counter()
                if multi:
                    rankings = {
                        e.id: await retriever.search_many(
                            e.queries, mode=mode, limit=12, filters=FILTER
                        )
                        for e in analysis.elements
                    }
                    hits = list(_allocate_evidence(rankings, 10).chunks)
                    context = list(
                        (await retrieve_evidence(analysis, retriever)).chunks
                        if key in {"multi_rrf", "multi_rrf_neighbor"}
                        else _allocate_evidence(rankings, 8).chunks
                    )
                    if key == "multi_rrf_neighbor":
                        context = await neighboring_context(retriever, context, 8)
                else:
                    page_diverse = key.endswith("_diverse")
                    hits = await retriever.search(
                        row["scenario"],
                        mode=mode,
                        limit=32 if page_diverse else 10,
                        filters=FILTER if args.filtered_only else None,
                    )
                    if page_diverse:
                        hits = diverse(hits, 10)
                    context = hits[:8]
                checked = [resolver.annotate(hit, as_of=as_of) for hit in context]
                results[key].append(
                    {
                        **score_scenario(row, hits),
                        **coverage(row, checked),
                        "context_gold_page_recall": score_scenario(row, context)["recall"],
                        "context_chunks": len(context),
                        "context_utf8_bytes": sum(
                            len(hit.trusted_text.encode()) for hit in context
                        ),
                        "retrieval_ms_cached_embedding": round((perf_counter() - start) * 1000, 3),
                        "document_16_hits": sum(hit.document_id == "doc_16" for hit in hits),
                    }
                )
            print(row["id"], flush=True)
        report = {
            "index_fingerprint": manifest.fingerprint,
            "analyzer": "offline_lexical_experiment",
            "comparison_cutoff": 10,
            "planner_context_chunks_limit": 8,
            "weighted_fusion_dense_to_sparse": "1:3",
            "sparse_header_collection": header_name,
            "sparse_header_build_seconds": header_seconds,
            "group_policy": "One group per legacy key point; explicit required groups are all required. Joint document checks use existing scenario labels.",
            "modes": {
                key: {
                    **{
                        name: mean(values)
                        if (values := [row[name] for row in items if row[name] is not None])
                        else None
                        for name in (
                            "recall",
                            "context_gold_page_recall",
                            "key_point_evidence_coverage",
                            "joint_required_documents_met",
                            "context_chunks",
                            "context_utf8_bytes",
                            "retrieval_ms_cached_embedding",
                            "document_16_hits",
                        )
                    },
                    "scenarios": items,
                }
                for key, items in results.items()
            },
        }
        write_json(args.output, report)
    finally:
        await client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval", type=Path, default=Path("eval/scenarios.jsonl"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--qdrant-url", default="http://qdrant:6333")
    parser.add_argument(
        "--headers", action="store_true", help="Build a separate sparse-header experiment"
    )
    parser.add_argument(
        "--filtered-only", action="store_true", help="Run filtered single-query controls"
    )
    asyncio.run(run(parser.parse_args()))
