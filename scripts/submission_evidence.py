"""Render submission evidence from live artifacts and published trial rows."""

import csv
import json
from collections import Counter, defaultdict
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


def audit_attempts(audit, path=Path("data/processed/rag-final/clean_api.log")):
    ids = {row.get("request_id") for row in audit["requests"] if row.get("request_id")}
    attempts = []
    for line in path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else ():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("event") == "model_attempt" and event.get("request_id") in ids:
            attempts.append(event)
    by_stage = defaultdict(list)
    for attempt in attempts:
        by_stage[attempt["request_id"], attempt["stage"]].append(attempt)
    retries = sum(
        sum(
            row["outcome"] != "success"
            for row in sorted(stage, key=lambda row: row["attempt"])[:-1]
        )
        for stage in by_stage.values()
    )
    return {
        "model_attempts": len(attempts),
        "attempt_outcomes": dict(Counter(row["outcome"] for row in attempts)),
        "retried_failed_attempts": retries,
        "stages_with_model_switch": sum(
            len({row["model_id"] for row in stage}) > 1 for stage in by_stage.values()
        ),
        "reported_input_tokens": sum(row["input_tokens"] or 0 for row in attempts),
        "reported_output_tokens": sum(row["output_tokens"] or 0 for row in attempts),
    }


def write_example_index(live):
    base = Path("examples")
    if not any(live):
        return
    lines = [
        "# Assignment examples",
        "",
        "The files record the live API responses to the original assignment scenarios. The test used the v2 Flash-Lite retrieval configuration with a December 9, 2026 as-of date.",
        "",
        "| Scenario | Plan steps | Prohibitions | Open questions |",
        "|---|---:|---:|---:|",
    ]
    for i, answer in enumerate(live, 1):
        if answer:
            lines.append(
                f"| [Scenario {i}](scenario{i}.json) | {len(answer['plan'])} | {len(answer['not_allowed'])} | {len(answer['open_questions'])} |"
            )
        else:
            lines.append(f"| Scenario {i} (no saved answer) | — | — | — |")
    lines += [
        "",
        "Reproduce against the ready live API with `python -m scripts.live_submission_examples`.",
    ]
    (base / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    first_plan = next((answer["plan"][0] for answer in live if answer.get("plan")), None)
    if first_plan:
        readme = Path("README.md")
        text = readme.read_text(encoding="utf-8")
        start, end = "<!-- live-response-example -->", "<!-- /live-response-example -->"
        block = f"{start}\n\nA plan step returned by the live API (excerpt):\n\n```json\n{json.dumps(first_plan, ensure_ascii=False, indent=2)}\n```\n\n{end}"
        if start in text:
            left = text.index(start)
            right = text.index(end, left) + len(end)
            text = text[:left] + block + text[right:]
        else:
            text = text.replace(
                "For infrastructure-only testing,",
                block + "\n\nFor infrastructure-only testing,",
                1,
            )
        readme.write_text(text, encoding="utf-8")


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
    write_example_index(live)
    example_count = sum(bool(row) for row in live)
    nonempty = sum(bool(row.get("plan")) for row in live)
    audit = read(Path("data/processed/rag-final/live_load.json"))
    if audit:
        audit["attempts"] = audit_attempts(audit)
        (reports / "live_load.json").write_text(
            json.dumps(audit, indent=2) + "\n", encoding="utf-8"
        )
    retest_root = Path("data/processed/rag-final/load-retest")
    retest = read(retest_root / "live_load.json")
    if retest:
        retest["attempts"] = audit_attempts(retest, retest_root / "api.log")
        retest["known_token_totals_agree"] = all(
            retest["ledger_after"][f"known_{side}_tokens"]
            - retest["ledger_before"][f"known_{side}_tokens"]
            == retest["attempts"][f"reported_{side}_tokens"]
            for side in ("input", "output")
        )
        (reports / "live_load_retest.json").write_text(
            json.dumps(retest, indent=2) + "\n", encoding="utf-8"
        )
    startup = read(Path("data/processed/rag-final/startup.json"))
    v2s10 = read(ROOT / "flashlite-v2" / "S10-judged.json")
    v2s11 = read(ROOT / "flashlite-v2" / "S11-judged.json")
    s17 = read(ROOT / "flashlite-v3" / "S17-result.json")
    judged_s17 = read(ROOT / "flashlite-v3" / "S17-judged.json")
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
    shown_quality = f"{quality:.3f}" if quality is not None else "unavailable"
    selection_summary = f"Selection: {accepted or 'none'}. Measured Q: {shown_quality}. All gates met: {bool(selection.get('quality_bar_met'))}."
    cost = "The before/after cost comparison is pending."
    if baseline and selected:
        cost = (
            f"List-price cost per answer: ${float(baseline['cost_per_answer_usd']):.6f} for v1 Flash-Lite to "
            f"${float(selected['cost_per_answer_usd']):.6f} for {accepted}. Provider tariffs and recorded input/output "
            "tokens (including repair) determine this estimate. Actual configured free-route fees were zero."
        )
    concurrency = (
        f"25 parallel live API calls: {int(real_concurrency.get('200', 0))}/25 successful "
        f"({int(real_concurrency.get('200', 0)) / 25:.0%}); statuses {real_concurrency}; p50/p95 {audit['latency_p50_s']:.2f}/"
        f"{audit['latency_p95_s']:.2f}s; ledger token delta {totals:,}. "
        f"Gateway log: {audit['attempts']['model_attempts']} attempts, {audit['attempts']['retried_failed_attempts']} failed attempts followed by retries, {audit['attempts']['stages_with_model_switch']} stage model switches. "
        f"Reported tokens were {audit['attempts']['reported_input_tokens']:,} input and {audit['attempts']['reported_output_tokens']:,} output. "
        f"Confirmed free-route spend was USD {audit['ledger_after']['confirmed_usd'] - audit['ledger_before']['confirmed_usd']:.2f}."
        if audit
        else "The live 25-request run has no saved measurement yet."
    )
    if real_concurrency.get("504") == 25:
        concurrency += (
            " All 25 reached the 600-second deadline while sharing the configured one-request-per-minute Flash-Lite allowance. "
            "Even three model calls each require at least 75 admissions. The measured live configuration failed the 25-way completion requirement."
        )
    if retest:
        statuses = retest["status_counts"]
        retry_headers = sum(
            "retry_after_s" in row for row in retest["requests"] if row["status"] == 429
        )
        concurrency += (
            f" After the 60-second per-attempt queue cap, the same live route returned {statuses.get('200', 0)}/25 successful, "
            f"{statuses.get('429', 0)} HTTP 429 and {statuses.get('504', 0)} HTTP 504. "
            f"P50/p95 {retest['latency_p50_s']:.2f}/{retest['latency_p95_s']:.2f}s. "
            f"Retry-After present on {retry_headers}/{statuses.get('429', 0)} HTTP 429 responses. "
            f"Gateway retries: {retest['attempts']['retried_failed_attempts']}. "
            f"Known tokens reconcile: {retest['known_token_totals_agree']}. "
            f"Reserved balance afterward: USD {retest['ledger_after']['reserved_usd']:.2f}."
        )
    questions = s17.get("answer", {}).get("open_questions", [])
    outcome = (
        "Rerun open question: " + questions[0]["question"] + " " + questions[0]["why_unclear"]
        if questions
        else f"Rerun status: {s17.get('error', 'saved without an open question' if s17 else 'pending')}."
    )
    if questions and s17["answer"].get("plan"):
        outcome += (
            " The rerun also retained a separate step advising the client to contact the broker."
        )
    s17_claims = judged_s17.get("judgment", {}).get("claims", {})
    if s17_claims:
        final_verdicts = [
            verdict for item, verdict in s17_claims.items() if item.startswith("final:")
        ]
        outcome += f" The fixed judge recorded {', '.join(final_verdicts)} for the final cited claim(s) using {'+'.join(judged_s17['judge_keys'])}."
    analysis = (
        "S17 asked about documents, approval timing and the evidence threshold for a second static-IP change. "
        "v1 Flash-Lite presented the request mechanism as a plan step using doc_11 p41. The passage permits contacting "
        "the broker in extraordinary circumstances, while the saved citation does not establish an SLA, an evidence threshold, "
        "or approval. The fixed judge marked the final claim unsupported. v3 directs the planner to separate a request from "
        "approval and name missing process details. "
        f"{outcome} Fixed-judge Q: {judged_s17.get('quality', 'pending')}. This is a PARTIAL targeted rerun. "
        f"v2 S10 Q: {v2s10.get('quality', 'pending')}; v2 S11 Q: {v2s11.get('quality', 'pending')}."
    )
    table = [
        "| Combination | Cases | KP | GC | ST | Q | Hallucination | USD/answer | p50/p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    plain = []
    for row in rows:
        label = row["run_id"].removeprefix("rag-saved-")
        if row["case_count"] != "22" or row["status"] != "completed":
            label += " (PARTIAL)"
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
            bool(startup.get("ready") and startup.get("target_met") and example_count),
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
            retest.get("status_counts", real_concurrency).get("200") == 25
            and judged_s17.get("status") == "judged",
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
