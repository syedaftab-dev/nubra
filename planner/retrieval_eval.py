"""Independent optimization-set retrieval evaluation. No model-judge calls."""

import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

from planner.knowledge import Evidence
from planner.retrieval import Retriever

OPTIMIZATION_DATA = Path("eval/scenarios.jsonl")


def read_scenarios(path: Path) -> list[dict]:
    if path.name != OPTIMIZATION_DATA.name:
        raise ValueError("Use the optimization scenarios file")
    with path.open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    ids = [row["id"] for row in rows]
    if not ids or len(set(ids)) != len(ids) or any(not re.fullmatch(r"S\d+", i) for i in ids):
        raise ValueError("Expected unique optimization scenario IDs")
    return rows


def current_scope_excluded(hit: Evidence, rules: list[dict]) -> bool:
    for rule in rules:
        if hit.document_id != rule["document_id"]:
            continue
        if "page" not in rule:
            return True
        if hit.page != rule["page"]:
            continue
        if not hit.section or not rule.get("section") or hit.section in rule["section"]:
            return True
        # Section descriptions may be prose and otherwise require human scope review.
        if not re.match(r"^\d+(\.\d+)+", rule["section"]):
            return True
    return False


def score_scenario(row: dict, hits: list[Evidence]) -> dict:
    targets: dict[tuple[str, int], set[str]] = defaultdict(set)
    for point in row["key_points"]:
        scope = point.get(
            "evidence_scope", "unsettled" if point["type"] == "open_question" else "current"
        )
        for doc, page in point["acceptable_citations"]:
            targets[doc, page].add(scope)
    rules = row.get("expect", {}).get("must_not_cite_as_current", [])
    found = set()
    for hit in hits:
        key = hit.document_id, hit.page
        scopes = targets.get(key, set())
        if (
            "historical" in scopes
            or ("unsettled" in scopes and hit.regulatory_status != "non_operative")
            or (
                "current" in scopes
                and hit.regulatory_status == "candidate"
                and not current_scope_excluded(hit, rules)
            )
        ):
            found.add(key)
    documents = {doc for doc, _ in targets}
    covered = {doc for doc, _ in found}
    return {
        "scenario_id": row["id"],
        "gold_pages": len(targets),
        "matched_pages": len(found),
        "recall": len(found) / len(targets) if targets else None,
        "relevant_documents": len(documents),
        "covered_documents": len(covered),
        "relevant_document_coverage": len(covered) / len(documents) if documents else None,
        "missing_pages": sorted(targets.keys() - found),
        "missing_documents": sorted(documents - covered),
    }


async def evaluate(retriever: Retriever, scenarios: list[dict], *, limit: int = 10) -> dict:
    modes = {}
    for mode in ("dense", "sparse", "hybrid"):
        results = []
        for row in scenarios:
            start = perf_counter()
            hits = await retriever.search(row["scenario"], mode=mode, limit=limit)
            stats = score_scenario(row, hits)
            stats["latency_ms"] = round((perf_counter() - start) * 1000, 2)
            results.append(stats)
        measured = [row for row in results if row["gold_pages"]]
        latencies = sorted(row["latency_ms"] for row in results)
        modes[mode] = {
            "macro_recall": mean(row["recall"] for row in measured) if measured else None,
            "micro_recall": (
                sum(row["matched_pages"] for row in measured)
                / sum(row["gold_pages"] for row in measured)
                if measured
                else None
            ),
            "macro_relevant_document_coverage": (
                mean(row["relevant_document_coverage"] for row in measured) if measured else None
            ),
            "mean_latency_ms": round(mean(latencies), 2),
            "p95_latency_ms": latencies[(95 * len(latencies) + 99) // 100 - 1],
            "scenarios": results,
        }
    return {
        "cutoff": limit,
        "denominator": "Distinct acceptable (document ID, physical page) targets per scenario. "
        "Zero-target scenarios are excluded from recall and coverage. Current targets require "
        "eligible candidate evidence; unsettled targets may use review-required passages.",
        "modes": modes,
    }
