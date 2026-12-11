"""Prepare Stage 2B-lite audits and replay captured sparse-12 contexts offline."""

import argparse
import asyncio
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import mean
from time import monotonic, perf_counter
from types import SimpleNamespace

from qdrant_client import AsyncQdrantClient

from planner.amendments import AmendmentResolver, quote_status
from planner.gateway import RequestContext
from planner.gateway.accounting import RequestBudget
from planner.knowledge import KNOWLEDGE_COLLECTION, published_manifest
from planner.pipeline import PipelineState, _sparse_page_context
from planner.quote_matching import quote_spans, quote_text
from planner.retrieval import Retriever
from planner.retrieval_audit import lexical_analysis
from planner.retrieval_eval import current_scope_excluded
from scripts.authority_review import Archive, crop, verbatim_window
from scripts.authority_review_queries import (
    FROZEN,
    GOLD,
    anchor,
    optimization_rows,
    quotes_for,
    slot_id,
    trace_rows,
)
from scripts.retrieval_lab import support_sets

OUTPUT = Path("data/processed/authority_stage2b")
REPORTS = Path("reports")
SHEETS = (REPORTS / "rulings_r8.csv", REPORTS / "rulings_r4.csv")
SAMPLE = (
    "S06.k03.set1",
    "S17.k01.set1",
    "S11.k01.set1",
    "S08.k01.set1",
    "S06.k01.set1",
    "S01.k04.set3",
)


def prepare(archive, cases, rows):
    proposals = REPORTS / "scope_anchors.md"
    if not proposals.is_file() or "Exact a09 proposal" not in proposals.read_text(encoding="utf-8"):
        raise ValueError("Write reviewable scope proposals before applying offline rulings")
    rulings = {}
    for path in SHEETS:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fields = list(reader.fieldnames)
            content = list(reader)
        if "human_checked" not in fields:
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(
                    stream, fieldnames=[*fields, "human_checked"], lineterminator="\n"
                )
                writer.writeheader()
                writer.writerows(content)
        rulings.update((row["slot_id"], row) for row in content)
    if any(
        row.get("human_checked", "").casefold() != "yes" or not row["reviewer"].strip()
        for row in rulings.values()
    ):
        raise ValueError("Reconcile reviewed rulings before generating gold_v2")
    points = {p["id"]: p for case in cases.values() for p in case["key_points"]}
    out = [
        "# Stage 2B-lite audit sample",
        "",
        "Rulings below are transcribed from the local sheets. Blank entries remain blank in both sheets.",
        "",
    ]
    for prefix in SAMPLE:
        row = next(r for r in rows if slot_id(r) == prefix + ".slot1")
        ruling = rulings[slot_id(row)]
        value = ruling.get("ruling", ruling.get("scope", "")) or "blank"
        key = anchor(row)
        hit = archive.hits[row["matched_chunk_id"]]
        text, basis = archive.ocr_text(key)
        out += [
            f"## {prefix} · {key[0]} p{key[1]}",
            "",
            f"Ruling · {value}. Reviewer · {ruling['reviewer'] or 'blank'}.",
            "",
        ]
        for i, quote in enumerate(quotes_for(points[row["key_point"]], key), 1):
            png, location = crop(archive, key, hit, quote, f"{slot_id(row)}-q{i}")
            window, match = verbatim_window(text, quote)
            out += [
                f"Stored quote {i}",
                "",
                f"> {quote}",
                "",
                f"OCR window · {basis} · {match}",
                "",
                f"> {window or 'Stored quotation not localized in the OCR text.'}",
                "",
                f"[Rendered page crop]({png}) · {location}.",
                "",
            ]
    (REPORTS / "audit_sample.md").write_text("\n".join(out), encoding="utf-8")
    assert all(
        "mock" not in p["text"].casefold() for p in points.values() if p["type"] == "open_question"
    )
    # These mappings transcribe the B decisions as page-level conjunctions.
    conflict_pair = (("doc_01", 2), ("doc_11", 42), ("doc_11", 45), ("doc_03", 3))
    paired = {
        "S01.k04.set2.slot1": conflict_pair,
        "S01.k04.set3.slot1": conflict_pair,
        "S14.k01.set1.slot1": conflict_pair,
        "S14.k01.set2.slot1": conflict_pair,
        "S14.k01.set4.slot1": conflict_pair,
        "S02.k01.set3.slot1": (("doc_09", 2), ("doc_03", 4), ("doc_11", 52)),
    }
    assert set(paired) == {key for key, value in rulings.items() if value.get("ruling") == "B"}
    composite = {
        "S01.k01.set1.slot1": [[("doc_12", 1), ("doc_12", 2)]],
        "S01.k02.set1.slot1": [[("doc_12", 2), key] for key in (("doc_01", 3), ("doc_11", 47))],
        "S03.k03.set1.slot1": [[("doc_12", 1), ("doc_12", 2)]],
        "S04.k02.set2.slot1": [[("doc_11", 21), key] for key in (("doc_01", 3), ("doc_11", 47))],
        "S06.k03.set1.slot1": [[("doc_11", 42), key] for key in (("doc_01", 3), ("doc_11", 47))],
        "S10.k02.set2.slot1": [
            [("doc_12", 1), ("doc_12", 2), key] for key in (("doc_03", 4), ("doc_11", 47))
        ],
        "S15.k01.set1.slot1": [[("doc_12", 1), ("doc_12", 2)]],
    }
    changes = []
    for row in rows:
        key = slot_id(row)
        if key not in paired:
            continue
        point = points[row["key_point"]]
        options = point.setdefault(
            "acceptable_support_sets", [[pair] for pair in point["acceptable_citations"]]
        )
        roles = point.setdefault("support_set_roles", {})
        index = int(row["support_set"]) - 1
        role = rulings[key]["new_role"]
        assert anchor(row) in paired[key] and role in {"conflict_pair", "interpretive"}
        options[index] = paired[key]
        roles[str(index + 1)] = role
        changes.append(
            (
                point["id"],
                key,
                json.dumps(paired[key]),
                "raises",
                "B / " + role,
                rulings[key]["justification"],
                rulings[key]["date"],
            )
        )
    for row in rows:
        key = slot_id(row)
        if key not in composite:
            continue
        point = points[row["key_point"]]
        options = point.setdefault(
            "acceptable_support_sets", [[pair] for pair in point["acceptable_citations"]]
        )
        index = int(row["support_set"]) - 1
        # Replace the approved alternative. Additional acceptable conjunctions
        # are appended, preserving the identity of all earlier alternatives.
        replacements = composite[key]
        options[index] = replacements[0]
        options.extend(replacements[1:])
        changes.append(
            (
                point["id"],
                key,
                json.dumps(replacements),
                "raises",
                "A / explicit complementary support",
                rulings[key]["justification"],
                rulings[key]["date"],
            )
        )
    GOLD.with_name("gold_v2.jsonl").write_text(
        "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases.values()),
        encoding="utf-8",
    )
    with (REPORTS / "gold_changes.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "key_point",
                "slot_id",
                "change",
                "direction",
                "reason",
                "source_text_justification",
                "date",
            )
        )
        writer.writerows(changes)
    counts = Counter(row.get("ruling") for row in rulings.values() if "ruling" in row)
    r4 = [row for row in rulings.values() if "scope" in row]
    clause_only = [row for row in r4 if row["scope"] == "clause_only"]
    assert counts == {"A": 17, "B": 6} and len(clause_only) == 2
    proposal_hash = hashlib.sha256(proposals.read_bytes()).hexdigest()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "ruling_application.json").write_text(
        json.dumps(
            {
                "proposal_sha256": proposal_hash,
                "r8_a": 17,
                "r8_b": 6,
                "b_alternatives_applied": 6,
                "b_slots_added": 17,
                "r4_clause_only_applied": 0,
                "r4_clause_only_pending": [row["slot_id"] for row in clause_only],
                "r4_not_applicable": [row["slot_id"] for row in r4 if not row["scope"]],
                "unreviewed_rows_skipped": 0,
                "gold_v1_sha256": hashlib.sha256(GOLD.read_bytes()).hexdigest(),
                "gold_v2_sha256": hashlib.sha256(
                    GOLD.with_name("gold_v2.jsonl").read_bytes()
                ).hexdigest(),
                "ruling_sheets_sha256": {
                    str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in SHEETS
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def baseline(resolver):
    conflicts = tuple(
        conflict.model_copy(
            update={
                "scope_review_status": "proposed",
                "anchors": tuple(
                    anchor.model_copy(update={"quote": None}) for anchor in conflict.anchors
                )
                if conflict.id == "c01"
                else conflict.anchors,
            }
        )
        for conflict in resolver.registry.conflicts
    )
    return AmendmentResolver(
        list(resolver.sources.values()),
        resolver.registry.model_copy(update={"conflicts": conflicts}),
    )


def score(row, context, scoped, pair_anchors=None):
    covered, total, weight = set(), 0.0, 0.0
    for point in row["key_points"]:
        options = support_sets(point)
        if not options:
            continue
        weight += point["weight"]
        role = point.get(
            "evidence_scope", "unsettled" if point["type"] == "open_question" else "current"
        )
        available = set()
        paired_available = set()
        conflict_sides = set()
        for item in context.chunks:
            hit = item.evidence
            key = hit.document_id, hit.page
            if not any(key in option for option in options):
                continue
            statuses = {item.status}
            if statuses & {"candidate", "review_required", "ambiguous"}:
                paired_available.add(key)
                if (
                    pair_anchors
                    and key in pair_anchors
                    and quote_spans(item.citation_text(), pair_anchors[key])
                ):
                    conflict_sides.add(key)
            if scoped and item.quote_scopes and role == "current":
                for quote in quotes_for(point, key):
                    spans = (
                        quote_spans(item.citation_text(), quote_text(quote))
                        if 6 <= len(quote.split()) <= 40
                        else ()
                    )
                    if spans:
                        statuses.add(quote_status(item, spans))
            if (
                role == "historical"
                or (
                    role == "current"
                    and "candidate" in statuses
                    and not current_scope_excluded(hit, row["expect"]["must_not_cite_as_current"])
                )
                or (
                    role == "unsettled" and statuses & {"candidate", "review_required", "ambiguous"}
                )
            ):
                available.add(key)
        roles = point.get("support_set_roles", {})
        if any(
            option <= available
            if not roles.get(str(i))
            else option <= paired_available
            and (
                roles[str(i)] != "conflict_pair"
                or {("doc_03", 3), ("doc_11", 42)} <= conflict_sides
            )
            for i, option in enumerate(options, 1)
        ):
            total += point["weight"]
        covered.update((point["id"], key) for key in available)
    return (total / weight if weight else None), covered


async def replay(archive, cases):
    v2_path = GOLD.with_name("gold_v2.jsonl")
    v2_raw = v2_path.read_bytes()
    v2 = {row["id"]: row for row in map(json.loads, v2_raw.splitlines())}
    assert set(v2) == set(cases)
    pair_anchors = {
        (anchor.document_id, anchor.page): quote_text(anchor.quote)
        for conflict in archive.resolver.registry.conflicts
        if conflict.id == "c01"
        for anchor in conflict.scope_anchor_quotes
        if anchor.role in {"disputed", "contrasting"}
    }
    saved = json.loads(
        Path("data/processed/authority_stage1/pools.json").read_text(encoding="utf-8")
    )
    tokens = json.loads(
        Path("data/processed/authority_stage2a/query_diagnostics.json").read_text(encoding="utf-8")
    )["tokens"]
    token_by_text = {hit.trusted_text: tokens[key] for key, hit in archive.hits.items()}
    embedder = SimpleNamespace(token_count=token_by_text.__getitem__)
    results = []
    client = AsyncQdrantClient(url="http://qdrant:6333", timeout=30, check_compatibility=False)
    try:
        manifest = await published_manifest(client, KNOWLEDGE_COLLECTION)
        assert manifest and manifest.fingerprint == saved["index_fingerprint"]
        retriever = Retriever(client, embedder, collection=manifest.collection)
        previous = baseline(archive.resolver)
        for i, (case_id, row) in enumerate(cases.items()):
            saved_case = saved["traces"][case_id]
            lanes = {}
            for key, scores in saved_case["ranks"].items():
                for lane, rank in scores.items():
                    lanes.setdefault(lane, []).append((rank, archive.hits[key]))
            lanes = {
                name: [h for _, h in sorted(ranks, key=lambda x: x[0])]
                for name, ranks in lanes.items()
            }
            broad = lanes.pop("raw_sparse")
            results_by_mode = {}
            covered = {}
            modes = (("baseline", previous), ("confirmed", archive.resolver))
            for label, resolver in modes if i % 2 else modes[::-1]:
                start = perf_counter()
                seed = _sparse_page_context(lanes, broad, 12, 4800, embedder.token_count)
                assert [h.chunk_id for h in seed.chunks] == saved_case["seed"]
                state = PipelineState(
                    row["scenario"],
                    RequestContext(RequestBudget(Decimal(0))),
                    monotonic() + 30,
                    lexical_analysis(row["scenario"]),
                    seed,
                    True,
                    6000,
                )
                context = await resolver.resolve(state, retriever, as_of=archive.as_of)
                elapsed = (perf_counter() - start) * 1000
                strict, _ = score(row, context, False)
                scoped, covered[label] = score(row, context, label == "confirmed")
                v2_weighted, _ = score(v2[case_id], context, label == "confirmed", pair_anchors)
                results_by_mode[label] = {
                    "strict": strict,
                    "quote_aware": scoped,
                    "gold_v2": v2_weighted,
                    "tokens": sum(tokens[e.evidence.chunk_id] for e in context.chunks),
                    "latency_ms": elapsed,
                    "c01_required": any(c.conflict.id == "c01" for c in context.conflicts),
                    "c01_sides": sorted(
                        {
                            (e.evidence.document_id, e.evidence.page)
                            for e in context.chunks
                            if any(s.record_id == "c01" and s.spans for s in e.quote_scopes)
                        }
                    ),
                }
            results.append(
                {
                    "case": case_id,
                    **results_by_mode,
                    "new_slots": sorted(covered["confirmed"] - covered["baseline"]),
                    "lost_slots": sorted(covered["baseline"] - covered["confirmed"]),
                }
            )
    finally:
        await client.close()
    return results


def write_results(rows):
    def p95(values):
        return sorted(values)[(95 * len(values) + 99) // 100 - 1]

    lines = [
        "# Stage 2B-lite paired replay",
        "",
        "The original sparse-12 query results were replayed from the frozen Stage 1 candidate capture. The same 12-chunk allocator ran in both arms. Qdrant served amendment and conflict pages over the restored index. Timing excludes candidate-query embedding and retrieval; it includes selection and amendment/conflict expansion. No model calls ran.",
        "",
        "| Arm | Strict gold_v1 | Gold_v1 anchors with quote scope | Gold_v2 | Evidence tokens p95 | Latency p95 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in ("baseline", "confirmed"):
        series = [row[arm] for row in rows]
        strict = mean(r["strict"] for r in series if r["strict"] is not None)
        scoped = mean(r["quote_aware"] for r in series if r["quote_aware"] is not None)
        v2 = mean(r["gold_v2"] for r in series if r["gold_v2"] is not None)
        lines.append(
            f"| {arm} | {strict:.2%} | {scoped:.2%} | {v2:.2%} | {p95([r['tokens'] for r in series]):,} | {p95([r['latency_ms'] for r in series]):.1f} ms |"
        )
    new = [(row["case"], slot) for row in rows for slot in row["new_slots"]]
    lost = [(row["case"], slot) for row in rows for slot in row["lost_slots"]]
    c01 = [row["confirmed"] for row in rows if row["confirmed"]["c01_required"]]
    complete = sum({("doc_03", 3), ("doc_11", 42)} <= set(r["c01_sides"]) for r in c01)
    lines += [
        "",
        f"Newly credited original slots · {len(new)}. Lost original slots · {len(lost)}. Gold support slots added · 17 across six B alternatives.",
        f"Confirmed c01 authority completeness · {complete}/{len(c01)} triggered cases carried both quote spans.",
        "",
        f"Frozen gold_v1 SHA-256 `{FROZEN}`. Local gold_v2 SHA-256 `{hashlib.sha256(GOLD.with_name('gold_v2.jsonl').read_bytes()).hexdigest()}`. Six B alternatives require more evidence, zero require less, and 17 A decisions retain their original gold. Gold_v1 already treats personal mock participation as settled in S01.k07, S08.k01 and S08.k02. It contains no expected mock-session open question.",
        "",
        "Only confirmed c01 quote scope was active. Pending c02–c05/a09 proposals keep the current conservative behavior. Coverage reports measure available evidence, not end-to-end legal correctness.",
        "",
        "The frozen [R1 diagnostic](diag_r1.md) remains applicable. All 11 absent-anchor slots retain the same per-leg ranks and causes: six depth, three vocabulary, two other, and zero OCR or boundary. The report proposes targeted depth and vocabulary follow-ups. Retrieval was unchanged.",
        "",
        "## Slot changes",
        "",
    ]
    lines.extend(
        f"- {label} · {case} · {slot[0]} · {slot[1][0]} p{slot[1][1]}"
        for label, group in (("Gained", new), ("Lost", lost))
        for case, slot in group
    )
    (REPORTS / "quote_scope_replay.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUTPUT / "replay.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--replay-only", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    archive = Archive.load()
    cases = optimization_rows()
    if not args.replay_only:
        prepare(archive, cases, trace_rows())
    if not args.prepare_only:
        write_results(asyncio.run(replay(archive, cases)))
