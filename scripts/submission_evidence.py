"""Render submission evidence from live artifacts and published trial rows."""

import csv
import json
from pathlib import Path
from textwrap import wrap

import pymupdf
import yaml

from planner.saved_optimization import ROOT


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def render_pdf(sections, path):
    with pymupdf.open() as pdf:
        for section in sections:
            page = pdf.new_page(width=595, height=842)
            lines = [part for line in section for part in (wrap(line, 96) or [""])]
            rect = pymupdf.Rect(39, 45, 556, 795)
            plain = "\n".join(lines).encode("cp1252", errors="replace").decode("cp1252")
            if page.insert_textbox(rect, plain, fontsize=9.8, fontname="helv") < 0:
                raise ValueError("Write-up exceeds its two-page layout")
        pdf.save(path)


def main():
    reports = Path("reports")
    rows = []
    with (reports / "optimize.csv").open(encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["run_id"].startswith("rag-saved-")]
    selection_path = Path("config/selected.yaml")
    selection = (
        yaml.safe_load(selection_path.read_text(encoding="utf-8"))
        if selection_path.exists()
        else {}
    )
    optimization = read(ROOT / "optimization.json")
    accepted = optimization.get("selected")
    baseline = next((row for row in rows if row["run_id"] == "rag-saved-flashlite"), None)
    selected = next((row for row in rows if row["run_id"] == f"rag-saved-{accepted}"), None)
    live = [read(Path("examples") / f"scenario{i}.json") for i in range(1, 4)]
    example_count = sum(bool(row) for row in live)
    nonempty = sum(bool(row.get("plan")) for row in live)
    audit = read(Path("data/processed/rag-final/live_load.json"))
    startup = read(Path("data/processed/rag-final/startup.json"))
    v2s10 = read(ROOT / "flashlite-v2" / "S10-judged.json")
    v2s11 = read(ROOT / "flashlite-v2" / "S11-judged.json")
    quality = selection.get("measured_quality")
    real_concurrency = audit.get("status_counts", {})
    totals = (
        sum(
            audit["ledger_after"].get(f"known_{side}_tokens", 0)
            - audit["ledger_before"].get(f"known_{side}_tokens", 0)
            for side in ("input", "output")
        )
        if audit
        else 0
    )
    example_summary = (
        f"Live assignment responses: {example_count}/3 schema-valid; {nonempty} include a plan."
    )
    selection_summary = f"Selection: {accepted or 'none'}. Measured Q: {quality if quality is not None else 'unavailable'}. All gates met: {bool(selection.get('quality_bar_met'))}."
    cost = "The before/after cost comparison is pending."
    if baseline and selected:
        cost = (
            f"List-price cost per answer: ${baseline['cost_per_answer_usd']} for v1 Flash-Lite to "
            f"${selected['cost_per_answer_usd']} for {accepted}. Provider tariffs and recorded input/output "
            "tokens (including repair) determine this estimate. Actual configured free-route fees were zero."
        )
    concurrency = (
        f"25 parallel live API calls: {real_concurrency}; p50/p95 {audit['latency_p50_s']:.2f}/"
        f"{audit['latency_p95_s']:.2f}s; ledger token delta {totals:,}. See the machine-readable audit for retries and errors."
        if audit
        else "The live 25-request run has no saved measurement yet. Historical independent mock audit: 25/25, p95 7.55s; Redis outage: 12 HTTP 503 and zero provider receipts."
    )
    analysis = (
        "Saved v1 Flash-Lite retained the core prohibition in S10 (Q 0.500) and S11 (Q 0.600). "
        "The judge attributed a missed obligation in each to the planner. S22 had a generic reason. "
        "The regression test reproduces the separate bug where an unsupported alternative discarded a supported "
        "prohibition. v2 preserves the cited prohibition and reports the unresolved alternative and specific reasons. "
        f"v2 S10 Q: {v2s10.get('quality', 'pending')}; v2 S11 Q: {v2s11.get('quality', 'pending')}."
    )
    table = [
        "| Combination | Cases | KP | GC | ST | Q | Hallucination | USD/answer | p50/p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    plain = []
    for row in rows:
        label = row["run_id"].removeprefix("rag-saved-")
        if row["quality"]:
            metrics = [
                f"{float(row[key]):.3f}" for key in ("kp", "gc", "st", "quality", "hallucination")
            ]
            price = f"{float(row['cost_per_answer_usd']):.6f}"
            p50_p95 = "/".join(
                f"{float(row[key]):.0f}" for key in ("p50_latency_ms", "p95_latency_ms")
            )
        else:
            metrics, price, p50_p95 = ["—"] * 5, "—", "—"
        table.append(
            f"| {label} | {row['case_count']}/22 | {' | '.join(metrics)} | {price} | {p50_p95} |"
        )
        plain.append(
            f"{label}: {row['case_count']}/22, Q {metrics[3]}, hallucination {metrics[4]}, USD {price}, {p50_p95} ms"
        )
    steps = [
        "Analyzer breaks the scenario into concerns and bounded search queries.",
        "Qdrant retrieves local dense and sparse passages for each concern.",
        "Amendment resolution scopes changes and keeps unresolved conflicts visible.",
        "Planning proposes steps, prohibitions and questions tied to evidence.",
        "Citation binding verifies supplied IDs, quotations and current authority.",
        "The verifier checks claim support and probes gaps. One repair can fix rejected items.",
        "Response assembly uses trusted document and physical-page metadata and reports usage.",
    ]
    search = "Optimizer-lite evaluates a reference and stage substitutions, combines promising candidates and scores finalists. The submission selection reuses complete controlled runs, fixes the judge, separates prompt versions and excludes targeted partial runs."
    disclosure = "Prompts and fixes were tuned on these same 22 cases. The holdout stayed sealed. Groq GPT-OSS 120B was fixed for judging; key labels and token counts are in final_results.md."
    lines = [
        "# Write-up inputs",
        "",
        example_summary,
        "",
        *steps,
        "",
        search,
        "",
        *table,
        "",
        selection_summary,
        cost,
        "",
        analysis,
        "",
        concurrency,
        "",
        disclosure,
    ]
    (reports / "writeup_inputs.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    checklist = [
        (
            "Three real API answers",
            example_count == nonempty == 3,
            example_summary,
            "../examples/README.md",
        ),
        (
            "Correct, complete cited answers",
            bool(selection.get("quality_bar_met")),
            f"{selection_summary} {analysis}",
            "final_results.md",
        ),
        (
            "Real optimizer and Q ≥ 0.80",
            bool(selection.get("quality_bar_met")),
            selection_summary,
            "optimize.csv",
        ),
        (
            "Metrics for the served configuration",
            bool(selected and selected["case_count"] == "22"),
            selection_summary,
            "final_results.md",
        ),
        (
            "One-command live startup in a clean checkout",
            bool(startup.get("ready") and example_count),
            startup.get("detail", "Clean checkout verification pending."),
            "../README.md",
        ),
        (
            "Real search table and before/after cost",
            bool(selected and baseline),
            cost,
            "writeup_inputs.md",
        ),
        (
            "Pipeline rationale, real wrong answer and live load audit",
            bool(audit),
            concurrency,
            "writeup_inputs.md",
        ),
    ]
    text = ["# Company acceptance checklist", ""]
    text.extend(
        f"{i}. **{'DONE' if done else 'NOT MET'} · {title}.** {detail} [Evidence]({link})"
        for i, (title, done, detail, link) in enumerate(checklist, 1)
    )
    (reports / "checklist.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    render_pdf(
        [
            [
                "NUBRA COMPLIANCE PLANNER  |  Engineering write-up",
                "",
                "Pipeline and data",
                *steps,
                "",
                "Model search",
                search,
                *plain,
                "",
                selection_summary,
                cost,
                "",
                disclosure,
            ],
            [
                "NUBRA COMPLIANCE PLANNER  |  Verification",
                "",
                "Real examples",
                example_summary,
                "",
                "Observed answer defects",
                analysis,
                "",
                "Concurrency and failures",
                concurrency,
                "",
                "Next work",
                "Validate remaining missing obligations on fresh cases, measure a second allowed verifier on the frozen split, and lock a complete configuration before opening the holdout.",
            ],
        ],
        reports / "final_writeup.pdf",
    )


if __name__ == "__main__":
    main()
