"""Offline query-rank and token diagnostics for the frozen Stage 1 review slots."""

import asyncio
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from planner.embeddings import LocalEmbeddings
from planner.retrieval_audit import STOP, lexical_analysis
from scripts.retrieval_lab import Lab, Trial, words

FROZEN = "4f07fdc789e0c4d16474291a47f218d51be1dd832fa839dc98ac5794909dca74"
ARTIFACT = Path("data/processed/index-v1.jsonl.gz")
OUTPUT = Path("data/processed/authority_stage2a")
GOLD = Path("eval/scenarios.jsonl")
TRACE = Path("reports/archive/authority_trace.csv")


def optimization_rows() -> dict:
    raw = GOLD.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FROZEN:
        raise ValueError("Use the frozen 22-scenario optimization split")
    return {row["id"]: row for row in map(json.loads, raw.splitlines())}


def trace_rows() -> list[dict]:
    with TRACE.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def slot_id(row: dict) -> str:
    return f"{row['key_point']}.set{row['support_set']}.slot{row['slot']}"


def anchor(row: dict) -> tuple[str, int]:
    doc, page = row["gold_anchors"].split(":p")
    return doc, int(page)


def quotes_for(point: dict, page: tuple[str, int]) -> list[str]:
    return list(
        dict.fromkeys(
            candidate["quote"]
            for candidate in point["candidate_evidence"]
            if (candidate["document_id"], candidate["page"]) == page and candidate.get("quote")
        )
    )


def rank_at(ranking: list[int], index: int) -> int | None:
    return ranking.index(index) + 1 if index in ranking else None


async def ranks(lab: Lab, query: str, index: int) -> dict:
    full = Trial("full_offline", depth=len(lab.hits))
    dense, sparse = await lab.legs(query, full)
    fusion, _ = await lab.rank(query, full)
    rrf_depth = None
    # These are nested prefixes of the existing static score order. No queries
    # are sent to Qdrant and no serving candidate lists are changed.
    for limit in (32, 60, 100, len(lab.hits)):
        fused, _ = await lab.rank(query, Trial("depth_diagnostic", depth=limit))
        if index in fused[:limit]:
            rrf_depth = limit
            break
    return {
        "dense": rank_at(dense, index),
        "sparse": rank_at(sparse, index),
        "rrf": rank_at(fusion, index),
        "first_checked_rrf_depth": rrf_depth,
    }


async def run() -> None:
    scenarios = optimization_rows()
    cases = [row for row in trace_rows() if row["reason_code"] == "R1"]
    if len(cases) != 11 or len({row["scenario"] for row in cases}) != 4:
        raise ValueError("R1 trace differs from the reviewed Stage 1 input")
    lab = Lab(ARTIFACT, LocalEmbeddings(Path("data/processed/models")))
    doc_freq = Counter(term for text in lab.clean for term in set(words(text)))
    data = {}
    for row in cases:
        case = scenarios[row["scenario"]]
        point = next(p for p in case["key_points"] if p["id"] == row["key_point"])
        idx = lab.by_chunk[row["matched_chunk_id"]]
        analysis = lexical_analysis(case["scenario"])
        queries = tuple(dict.fromkeys(query for e in analysis.elements for query in e.queries))
        per_query = {query: await ranks(lab, query, idx) for query in queries}
        oracle = await ranks(lab, point["text"], idx)
        absent = Counter(words(lab.clean[idx]))
        excluded = {term for query in queries for term in words(query)} | STOP
        missing = sorted(
            (term for term in absent if term not in excluded and len(term) > 2),
            key=lambda term: (
                -math.log1p(len(lab.hits) / doc_freq[term]) * (1 + math.log(absent[term])),
                term,
            ),
        )[:8]
        data[slot_id(row)] = {
            "queries": per_query,
            "oracle": oracle,
            "missing_terms": missing,
            "matched_index_chunk": lab.hits[idx].chunk_id,
        }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "query_diagnostics.json").write_text(
        json.dumps(
            {
                "optimization_sha256": FROZEN,
                "tokens": {
                    hit.chunk_id: lab.embedder.token_count(hit.trusted_text) for hit in lab.hits
                },
                "slots": data,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    asyncio.run(run())
