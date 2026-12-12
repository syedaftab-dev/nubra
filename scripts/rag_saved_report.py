"""Render the saved retrieval run as a short, submission-facing report."""

import csv
import json
import math
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from planner.evaluation import aggregate, load_cases
from planner.saved_optimization import CONFIGS, ROOT, notional_cost
from scripts.rag_saved_judge import saved_judge_tokens

REPORT = Path("reports/final_results.md")
BACKUP = Path("data/processed/full-context/run-flash-lite-obligations")
ABBR = {
    "evidence not in context": "context",
    "planner omitted": "planner",
    "binder rejected": "binder",
    "verifier rejected": "verifier",
    "judge mismatch": "judge",
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def by_id(folder, suffix):
    return {row["id"]: row for row in map(load, sorted(folder.glob(f"S*-{suffix}.json")))}


def num(value):
    return "—" if value is None else f"{value:.3f}"


def rate(row, label):
    count = row.get(f"{label}_claims", 0)
    return f"{row[f'{label}_unsupported'] / count:.0%}" if count else "—"


def render_cell(plan, judgment):
    if judgment:
        if judgment["status"] != "judged":
            return f"{judgment['status']} ({judgment['error']})"
        values = "/".join(num(judgment[key]) for key in ("kp", "gc", "st", "quality"))
        misses = Counter(ABBR[v] for v in judgment.get("missed_key_points", {}).values())
        counts = ", ".join(f"{k} {v}" for k, v in sorted(misses.items()))
        keys = "+".join(judgment.get("judge_keys", ["key1"]))
        return f"{values}; {rate(judgment, 'raw')}→{rate(judgment, 'final')}; {keys}" + (
            f"; {counts}" if counts else ""
        )
    if plan:
        if "error" in plan:
            failed = next(
                (
                    attempt
                    for attempt in reversed(plan["attempts"])
                    if attempt["error_type"] == plan["error"]
                ),
                None,
            )
            stage = f"{failed['stage']}: " if failed else ""
            status = failed.get("provider_status") if failed else None
            detail = f", HTTP {status}" if status else ""
            if plan.get("daily_limited"):
                detail += ", Gemini daily cap"
            return f"plan_failed ({stage}{plan['error']}{detail})"
        return "answer saved; judge pending"
    return "not attempted"


def sample_claims(plans, judgments):
    items = []
    for model in CONFIGS:
        for case_id, row in judgments[model].items():
            if row["status"] != "judged":
                continue
            for item in plans[model][case_id]["final"]:
                if item["kind"] == "open_question" or not item["quote_texts"]:
                    continue
                cite, quote = item["quote_texts"][0]
                source = plans[model][case_id]["evidence"][cite]
                items.append(
                    (
                        model,
                        case_id,
                        item["text"][0],
                        quote,
                        source["document"],
                        source["page"],
                        row["judgment"]["claims"][item["id"]],
                    )
                )
    if len(items) >= 15:
        return items, "live retrieval answers"
    # Keep the requested audit sample available even if live judging is blocked.
    items = []
    for path in sorted(BACKUP.glob("S*-answer.json")):
        case = path.name.split("-")[0]
        mark = BACKUP / f"{case}-judge.json"
        if not mark.exists():
            continue
        answer, labels = load(path)["answer"], load(mark)["claims"]
        for collection, field in (("plan", "step"), ("not_allowed", "what")):
            for i, item in enumerate(answer[collection], 1):
                item_id = f"final:{collection}:{i}"
                if item_id not in labels or not item["citations"]:
                    continue
                cite = item["citations"][0]
                items.append(
                    (
                        "reference",
                        case,
                        item[field],
                        cite["quote"],
                        cite["document"],
                        cite["page"],
                        labels[item_id],
                    )
                )
    return items, "saved Flash-Lite full-context reference"


def excerpt(text, limit):
    words = text.split()
    return " ".join(words[:limit]).replace("|", "\\|") + ("…" if len(words) > limit else "")


def write_item_diagnosis(plans, judged):
    cases = {case.id: case for case in load_cases(Path("eval/scenarios.jsonl"))}
    lines = [
        "# Extra-item provenance",
        "",
        "Saved scored v1 cases only.",
        "",
        "| Planner | Field | Failed cases | Draft extras | Pipeline placeholders | Other (repair/changed) | Missing item |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    details = []
    for model in ("flashlite", "gemini38"):
        for field, kind in (("not_allowed", "not_allowed"), ("open_questions", "open_question")):
            counts = Counter()
            for cid, judgment in sorted(judged[model].items()):
                if judgment["status"] != "judged":
                    continue
                record = plans[model][cid]
                final = [item["text"][0] for item in record["final"] if item["kind"] == kind]
                if bool(final) == getattr(cases[cid].expect, field):
                    continue
                raw = {item["text"][0] for item in record["raw"] if item["kind"] == kind}
                labels = []
                for wording in final:
                    if wording in raw:
                        labels.append("draft")
                    elif kind == "open_question" and wording.startswith(
                        "What requirements apply to this concern:"
                    ):
                        labels.append("placeholder")
                    else:
                        labels.append("other")
                if not final:
                    labels.append("missing")
                counts.update(labels)
                counts["failed"] += 1
                details.append(f"- {model} {cid} {field}: {', '.join(labels)}")
            cells = " | ".join(
                str(counts[key]) for key in ("failed", "draft", "placeholder", "other", "missing")
            )
            lines.append(f"| {model} | {field} | {cells} |")
    lines += [
        "",
        "Draft open questions are captured in planner/verification.py:88. Missing-coverage placeholders are built at planner/verification.py:105 and suppressed for covered elements at planner/completion.py:307. Prohibitions come from verified draft or repair items at planner/completion.py:341.",
        "",
        *details,
    ]
    Path("reports/extra_item_diagnosis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    tariffs = yaml.safe_load(Path("config/rag-notional-prices.yaml").read_text(encoding="utf-8"))[
        "prices"
    ]
    plans = {name: by_id(ROOT / name, "result") for name in CONFIGS}
    judged = {}
    for name in CONFIGS:
        judged[name] = by_id(ROOT / name, "judge-pending") | by_id(ROOT / name, "judged")
    write_item_diagnosis(plans, judged)
    case_records = []
    for name, plan_rows in plans.items():
        for case_id, plan in plan_rows.items():
            verdict = judged[name].get(case_id, {})
            case_records.append(
                {
                    "run": name,
                    "case_id": case_id,
                    "config_fingerprint": plan.get("config_fingerprint"),
                    "status": verdict.get(
                        "status", "pending" if plan["schema_valid"] else "plan_failed"
                    ),
                    "error": verdict.get("error", plan.get("error")),
                    **{
                        key: verdict.get(key)
                        for key in (
                            "kp",
                            "gc",
                            "st",
                            "quality",
                            "raw_hallucination_rate",
                            "final_hallucination_rate",
                            "judge_input_tokens",
                            "judge_output_tokens",
                        )
                    },
                    "judge_keys": "+".join(verdict.get("judge_keys", ["key1"] if verdict else [])),
                    "gemini_planner_project": plan.get("gemini_planner_project", "key1"),
                    "input_tokens": plan["input_tokens"],
                    "output_tokens": plan["output_tokens"],
                    "provider_latency_ms": round(
                        sum(attempt["latency_ms"] for attempt in plan["attempts"]), 3
                    ),
                    "end_to_end_latency_ms": plan.get("answer_latency_ms", plan.get("wall_ms")),
                    "usd_per_answer_list": notional_cost(
                        plan["attempts"], tariffs, include_judge=False
                    ),
                }
            )
    if case_records:
        with Path("reports/evaluation_cases.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(case_records[0]))
            writer.writeheader()
            writer.writerows(case_records)
    optimizer_path = ROOT / "optimization.json"
    optimization = load(optimizer_path) if optimizer_path.exists() else {}
    lines = [
        "# Nubra retrieval evaluation",
        "",
        "Gold went only to the fixed Groq GPT-OSS 120B judge. Retrieval collection ran without judging. Models and judgments are reported separately.",
        "",
    ]
    retries = sorted((ROOT / "gemini38").glob("S*-*-original.json"))
    if retries:
        recovered = sorted(
            p.name[:3] for p in retries if plans["gemini38"][p.name[:3]]["schema_valid"]
        )
        lines += [
            f"Authorized retries recovered {', '.join(sorted(set(recovered))) or 'none'} among archived failures.",
            "",
        ]
    case_counts = Counter(
        key
        for rows in judged.values()
        for row in rows.values()
        if row["status"] == "judged"
        for key in row.get("judge_keys", ["key1"])
    )
    key_tokens = saved_judge_tokens()
    lines += [
        "Fixed Groq judge: "
        + "; ".join(
            f"{key} {case_counts[key]} scored cases, {key_tokens[key]:,} used or conservatively reserved tokens"
            for key in ("key1", "key2")
        )
        + ". Each account has its own 150,000-token rolling quota ledger. A case can use both keys. Token totals also include the targeted S17 rerun, agreement when available, and synthetic probes.",
    ]
    probe_path = ROOT / "key2-header-probe.json"
    if probe_path.exists():
        probe = load(probe_path)
        headers = probe.get("headers", {})
        lines.append(
            f"Key2 quota probe returned HTTP {probe.get('status')} with {headers.get('x-ratelimit-remaining-requests', 'unknown')} daily requests and {headers.get('x-ratelimit-remaining-tokens', 'unknown')} minute tokens remaining. Account separation was confirmed by the operator."
        )
    agreement = ROOT / "agreement.json"
    agreed = (
        [row for row in load(agreement) if row["status"] == "judged"] if agreement.exists() else []
    )
    lines += [
        f"Cross-key agreement: {len(agreed)}/3 completed. "
        + "; ".join(
            f"{row['id']} {row['verdict_matches']}/{row['verdict_total']} claim verdicts, "
            f"{row['point_matches']}/{row['point_total']} key-point mappings, "
            f"scenario verdict {'agreed' if row['scenario_correct_match'] else 'differed'}"
            for row in agreed
        )
        + ("." if agreed else "No agreement measurements yet."),
    ]
    rejected = list(ROOT.glob("*/S*-judge-native-rejected.json"))
    if rejected:
        lines += [
            f"Groq rejected {len(rejected)} native strict-schema packets with HTTP 400. "
            "The single format recovery used Groq JSON mode with the same exact local ID checks and unchanged rubric. The rejected records are preserved.",
            "",
        ]
    for name in CONFIGS:
        plan = plans[name]
        evaluated = judged[name]
        scored = [r for r in evaluated.values() if r["status"] == "judged"]
        successful_plans = [r for r in plan.values() if r["schema_valid"]]
        judge_input = sum(r["judge_input_tokens"] for r in evaluated.values())
        judge_output = sum(r["judge_output_tokens"] for r in evaluated.values())
        serving_input = sum(r["input_tokens"] for r in plan.values())
        serving_output = sum(r["output_tokens"] for r in plan.values())
        cost = (
            sum(
                notional_cost(r["attempts"], tariffs, include_judge=False) for r in successful_plans
            )
            / len(successful_plans)
            if successful_plans
            else None
        )
        label = "COMPLETE" if len(scored) == 22 else "PARTIAL"
        version = "v2" if name.endswith("-v2") else "v1"
        lines += [
            f"- **{name.removesuffix('-v2')} {version} {label}**. {len(successful_plans)}/22 verified answers saved, {len(scored)}/22 scored. Serving tokens {serving_input:,} input / {serving_output:,} output. Groq judge tokens {judge_input:,} input / {judge_output:,} output."
        ]
        if cost is not None:
            lines[-1] += f" Mean serving list-price estimate USD {cost:.6f} per saved answer."
        if scored:
            m = aggregate(scored)
            counts = Counter(
                cause for r in scored for cause in r.get("missed_key_points", {}).values()
            )
            shown = ", ".join(f"{key} {value}" for key, value in counts.most_common()) or "none"
            provider = sorted(
                sum(attempt["latency_ms"] for attempt in plan[row["id"]]["attempts"])
                for row in scored
            )
            provider_p50 = provider[math.ceil(len(provider) * 0.50) - 1] / 1000
            provider_p95 = provider[math.ceil(len(provider) * 0.95) - 1] / 1000
            lines += [
                f"  KP {num(m['kp'])}, GC {num(m['gc'])}, ST {num(m['st'])}, Q {num(m['quality'])}. "
                f"Hallucination {rate(m, 'raw')}→{rate(m, 'final')} ({m['raw_unsupported']}/{m['raw_claims']}→{m['final_unsupported']}/{m['final_claims']}). End-to-end serving p50/p95 {m['p50_latency_ms'] / 1000:.1f}s/{m['p95_latency_ms'] / 1000:.1f}s. Provider calls p50/p95 {provider_p50:.1f}s/{provider_p95:.1f}s, excluding quota waits.",
                f"  Missed key-point cause estimates: {shown}.",
            ]
    pending = [
        (name, row)
        for name in CONFIGS
        for row in judged[name].values()
        if row["status"] == "pending_quota"
    ]
    if pending:
        name, row = pending[0]
        path = ROOT / name / f"{row['id']}-judge-pending.json"
        delay = row.get("retry_after_s")
        if delay:
            ist = timezone(timedelta(hours=5, minutes=30))
            resume = datetime.fromtimestamp(path.stat().st_mtime, ist) + timedelta(seconds=delay)
            lines += [
                f"- The judge paused at {name} {row['id']} under the rolling quota guard. Next local quota release estimate: {resume:%d %b %H:%M} IST."
            ]
    summary = ROOT / "gemini38/summary.json"
    reserved = load(summary).get("planner_requests_reserved", 0) if summary.exists() else 0
    dispatched = Counter(
        (row.get("quota_day", "unknown"), row.get("gemini_planner_project", "key1"))
        for row in [
            *plans["gemini38"].values(),
            *plans["gemini38-v2"].values(),
            *map(load, retries),
        ]
        for attempt in row["attempts"]
        if attempt["model_id"] == "gemini-rag-planner"
    )
    per_window = ", ".join(
        f"{day} {key}: {count}" for (day, key), count in sorted(dispatched.items())
    )
    lines += [
        "",
        f"Gemini 3.8 recorded {sum(dispatched.values())} new attempted dispatches "
        f"(v1 recorded {reserved} reservations), after four previously reported requests. "
        f"Case-completion quota windows (Pacific date): {per_window or 'none'}. "
        "Completed verified IDs: "
        + (", ".join(k for k, r in plans["gemini38"].items() if r["schema_valid"]) or "none")
        + ".",
        "Hallucination is measured before and after verifier/repair processing using the unchanged scorer. Cause labels use saved context anchors and citation issues; they are diagnostic estimates.",
        "",
        "Per case: KP/GC/ST/Q, hallucination before→after, judge key and missed-point causes.",
        "| Case | Flash-Lite v1 | Gemini 3.8 v1 | Flash-Lite v2 | Gemini 3.8 v2 targeted |",
        "|---|---|---|---|---|",
    ]
    for i in range(1, 23):
        cid = f"S{i:02d}"
        lines += [
            "| "
            + cid
            + " | "
            + " | ".join(
                render_cell(plans[name].get(cid), judged[name].get(cid)) for name in CONFIGS
            )
            + " |"
        ]
    lines += ["", "## Selection", ""]
    if optimization:
        lines += [
            f"Saved-results optimizer returned **{optimization['status']}**. Total notional search expenditure USD {optimization['notional_spend_usd']}, budget USD 5, provider calls during selection 0.",
            f"Selected combination: {optimization.get('selected') or 'none'}. Quality and hallucination gates met: {optimization.get('quality_bar_met', False)}. A fallback is a measured complete configuration below one or more gates. [Optimizer table](optimize.csv).",
        ]
    else:
        lines += ["Saved-results optimizer did not complete. See [optimizer table](optimize.csv)."]

    def csv_rows(path):
        if not path.exists():
            return []
        with path.open(encoding="utf8", newline="") as handle:
            return list(csv.DictReader(handle))

    baseline = max(
        (
            r
            for r in csv_rows(Path("reports/optimize.csv"))
            if r["run_id"].startswith("rag-saved-")
            and not r["run_id"].endswith("-v2")
            and r["case_count"] == "22"
        ),
        key=lambda r: float(r["quality"]),
        default=None,
    )
    demo_rows = csv_rows(Path("reports/optimize_demo.csv"))
    lines += [
        "",
        "Demo: bars chosen after seeing results; below the 0.80 target. Other gates remain unchanged.",
        "",
        "| Comparison | Model | Q | Hallucination | USD/answer |",
        "|---|---|---:|---:|---:|",
    ]
    for title, row in (
        ("Before (strongest complete)", baseline),
        (
            "After (service selection)",
            next(
                (
                    r
                    for r in csv_rows(Path("reports/optimize.csv"))
                    if r["run_id"] == "rag-saved-" + (optimization.get("selected") or "")
                ),
                None,
            ),
        ),
        *(
            (
                f"After demo {bar}",
                next(
                    (
                        r
                        for r in demo_rows
                        if r.get("demo_bar") == str(float(bar)) and r["passed"] == "True"
                    ),
                    None,
                ),
            )
            for bar in ("0.45", "0.60")
        ),
    ):
        if row:
            lines.append(
                f"| {title} | {row['planner']} | {float(row['quality']):.3f} | {float(row['hallucination']):.1%} | {float(row['cost_per_answer_usd']):.6f} |"
            )
        else:
            lines.append(f"| {title} | No qualifying selection | N/A | N/A | N/A |")
    lines += [
        "",
        "Gemini 3.8 v2 is a targeted run and is excluded from selection. See [Flash-Lite prompt pilot](v2_pilot.md), [v1 item provenance](extra_item_diagnosis.md), and [demo optimizer trials](optimize_demo.csv).",
        "",
    ]
    lines += [
        "Serving cost uses dated list prices and recorded usage, excluding judging. Unreported reasoning may increase this estimate. Unknown attempt usage uses the reserved amount. Actual free-route cost recorded by the gateway was USD 0.",
        "",
        "## Reference and manual check",
        "",
        "Earlier full-context Flash-Lite is a separate **PARTIAL 21/22** reference, mean Q 0.496 and hallucination 25%→25%. S03 exceeded the original Groq limit. No new full-context inference ran. See [diagnosis](diagnosis.md).",
        "Prompt choices were previously tuned against these same 22 scenarios. The runs are optimization-split measurements.",
        "",
    ]
    sample, description = sample_claims(plans, judged)
    lines += [
        f"Seed 42 sampled {min(15, len(sample))} affirmative claims from {description}. Displayed quotes are excerpts.",
        "",
        "| Run / case | Claim excerpt | Quote excerpt | Judge |",
        "|---|---|---|---|",
    ]
    for model, case, claim, quote, doc, page, label in random.Random(42).sample(
        sample, min(15, len(sample))
    ):
        lines += [
            f"| {model} {case} | {excerpt(claim, 14)} | “{excerpt(quote, 12)}” (doc_{doc[:2]} p{page}) | {label} |"
        ]
    lines += [
        "",
        "Missing or failed judgments remain outside the averages. See [per-case usage, cost and latency](evaluation_cases.csv).",
    ]
    if len(lines) >= 100:
        lines = [line for line in lines if line]
    assert len(lines) < 100
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} lines to {REPORT}")


if __name__ == "__main__":
    main()
