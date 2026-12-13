"""Select the cheapest qualifying configuration from already judged retrieval cases."""

import csv
import hashlib
import io
import json
from decimal import Decimal
from pathlib import Path

import yaml

from planner.evaluation import aggregate, load_cases
from planner.gateway.routing import SelectedConfig
from planner.optimizer import atomic_text

ROOT = Path("data/processed/rag-final/saved")
CONFIGS = {
    "flashlite": "gemini-rag-lite",
    "gemini38": "gemini-rag-planner",
    "flashlite-v2": "gemini-rag-lite",
    "gemini38-v2": "gemini-rag-planner",
}
PROVIDER_MODELS = {
    "gemini-rag-lite": "gemini-3.5-flash-lite",
    "gemini-rag-planner": "gemini-3.8-flash",
}
RUN_PREFIX = "rag-saved-"


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


def notional_cost(attempts, prices, *, include_judge):
    total = Decimal(0)
    for attempt in attempts:
        if attempt["stage"] == "judge" and not include_judge:
            continue
        if attempt["outcome"] == "rejected" and all(
            attempt[f"{field}_tokens"] is None for field in ("input", "output")
        ):
            continue
        rate = prices[attempt["model_id"]]
        for field in ("input", "output"):
            used = attempt[f"{field}_tokens"]
            if used is None:
                used = attempt[f"reserved_{field}_tokens"]
            total += Decimal(str(rate[field])) * used
    return total / 1_000_000


def candidate(name, planner, case_ids, prices, config_fingerprint):
    folder = ROOT / name
    plans = [json_file(path) for path in sorted(folder.glob("S*-result.json"))]
    archived = [json_file(path) for path in sorted(folder.glob("S*-*-original.json"))]
    judgments = [json_file(path) for path in sorted(folder.glob("S*-judged.json"))]
    pending = [json_file(path) for path in sorted(folder.glob("S*-judge-pending.json"))]
    all_judged = {row["id"]: row for row in judgments}
    scored = [row for row in judgments if row["status"] == "judged" and row["schema_valid"]]
    if any(row.get("planner") != name for row in (*scored, *plans)):
        raise ValueError("Saved results use a different planner")
    for row in scored:
        model_ids = {
            a["model_id"]
            for a in row["attempts"]
            if a["stage"] == "planner" and a["outcome"] == "success"
        }
        judge_ids = {
            a["actual_provider_model"] for a in row["judge_attempts"] if a["outcome"] == "success"
        }
        if model_ids != {planner} or judge_ids != {"openai/gpt-oss-120b"}:
            raise ValueError("Saved attempt models do not match the controlled configuration")
    complete = len(scored) == len(case_ids) and {row["id"] for row in scored} == case_ids
    metrics = aggregate(scored) if scored else {}
    # Judged records include previous pending usage. Only count pending for cases
    # without a final judged row, and serving attempts are already in plan files.
    spend = sum(
        (notional_cost(row["attempts"], prices, include_judge=True) for row in (*plans, *archived)),
        Decimal(0),
    ) + sum(
        (
            notional_cost(row["judge_attempts"], prices, include_judge=True)
            for row in [*judgments, *(row for row in pending if row["id"] not in all_judged)]
        ),
        Decimal(0),
    )
    mean_cost = (
        sum(
            (notional_cost(row["attempts"], prices, include_judge=False) for row in scored),
            Decimal(0),
        )
        / len(scored)
        if scored
        else None
    )
    row = {
        "mode": "retrieval",
        "run_id": RUN_PREFIX + name,
        "phase": "targeted v2" if name == "gemini38-v2" and not complete else "full split",
        "prompt_version": "v2" if name.endswith("-v2") else "v1",
        "analyzer": "gemini-3.5-flash-lite",
        "planner": PROVIDER_MODELS[planner],
        "verifier": "gemini-3.5-flash-lite",
        "judge": "Groq openai/gpt-oss-120b",
        "status": "completed" if complete else "partial" if scored else "not evaluated",
        "trial_error": ""
        if complete
        else "Targeted only"
        if name == "gemini38-v2"
        else "Incomplete 22-case judged split",
        "case_count": len(scored),
        "final_completed": len(scored),
        "quality": metrics.get("quality"),
        "kp": metrics.get("kp"),
        "gc": metrics.get("gc"),
        "st": metrics.get("st"),
        "hallucination": metrics.get("final_hallucination_rate"),
        "raw_hallucination_rate": metrics.get("raw_hallucination_rate"),
        "final_hallucination_rate": metrics.get("final_hallucination_rate"),
        "cost_per_answer_usd": mean_cost,
        "notional_cost_per_answer_usd": mean_cost,
        "search_cost_usd": spend,
        "optimizer_search_spend_usd": spend,
        "p50_latency_ms": metrics.get("p50_latency_ms"),
        "p95_latency_ms": metrics.get("p95_latency_ms"),
        "fingerprint": config_fingerprint,
        "reason": "" if complete else "Partial metrics are descriptive only",
        "failures": json.dumps(
            {r["id"]: r.get("error") for r in [*plans, *judgments] if r.get("error")},
            sort_keys=True,
        ),
    }
    return row, metrics, complete, mean_cost, spend


def run_saved_optimization(args):
    demo = getattr(args, "demo", False)
    if args.selected is not None:
        raise ValueError("Historical replay writes its comparison to --output. Omit --selected.")
    label = "demo: bars chosen after seeing results; below the 0.80 target"
    if demo and args.min_quality not in (0.45, 0.60):
        raise ValueError("Demo bars are 0.45 and 0.60")
    if (
        not args.budget_usd.is_finite()
        or args.budget_usd <= 0
        or (not demo and not 0.8 <= args.min_quality <= 1)
    ):
        raise ValueError("Use a positive budget and a quality gate from 0.80 to 1.00")
    ids = {case.id for case in load_cases(args.eval)}
    tariffs = Path("config/rag-notional-prices.yaml")
    pricing = yaml.safe_load(tariffs.read_text(encoding="utf-8"))
    if pricing.get("notional_pricing") is not True:
        raise ValueError("Expected list prices marked notional")
    tag = f"{round(args.min_quality * 100):03d}"
    prefix = f"demo-{tag}-" if demo else RUN_PREFIX
    path = args.output / ("optimize_demo.csv" if demo else "optimize_saved.csv")
    rows = []
    fields = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames or []
            for row in reader:
                if not row["run_id"].startswith(prefix):
                    rows.append(row)
    if not demo:
        mock = [row for row in rows if "mock" in f"{row.get('mode')} {row.get('run_id')}".lower()]
        if mock:
            rows = [row for row in rows if row not in mock]
            mock_output = io.StringIO()
            writer = csv.DictWriter(mock_output, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(mock)
            atomic_text(args.output / "optimize_mock.csv", mock_output.getvalue())
    total = Decimal(0)
    feasible = []
    full_candidates = []
    trials = []
    for name, planner in CONFIGS.items():
        version = "v2" if name.endswith("-v2") else "v1"
        digest = hashlib.sha256(f"retrieval\0{version}".encode())
        path_pipeline = (
            "pipeline.yaml" if name.startswith("flashlite") else "pipeline-rag-free.yaml"
        )
        for source in (
            args.eval,
            tariffs,
            Path("config") / path_pipeline,
            Path("config/models.yaml"),
            Path("scripts/rag_final_evaluation.py"),
            Path("scripts/rag_saved_judge.py"),
            Path("planner/evaluation.py"),
        ):
            digest.update(hashlib.sha256(source.read_bytes()).digest())
        row, metrics, complete, mean_cost, spend = candidate(
            name, planner, ids, pricing["prices"], digest.hexdigest()
        )
        total += spend
        qualifies = (
            complete
            and metrics["quality"] >= args.min_quality
            and all(passed for gate, passed in metrics["gates"].items() if gate != "quality")
        )
        if demo:
            row["run_id"] = prefix + name
            row["phase"] = label
            row["demo_bar"] = args.min_quality
        trials.append(row)
        if complete:
            full_candidates.append((-metrics["quality"], mean_cost, planner, name))
        if qualifies:
            feasible.append((mean_cost, planner, name))
    funded = total <= args.budget_usd
    winner = min(feasible) if feasible and funded else None
    eligible_names = {entry[2] for entry in feasible} if funded else set()
    for row in trials:
        row["passed"] = row["run_id"][len(prefix) :] in eligible_names
        rows.append(row)
        fields = list(dict.fromkeys([*fields, *row.keys()]))
    args.output.mkdir(parents=True, exist_ok=True)
    result = io.StringIO()
    writer = csv.DictWriter(result, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_text(path, result.getvalue())
    selected_path = args.output / (f"demo_selected_{tag}.yaml" if demo else "saved_selection.yaml")
    baseline = min(full_candidates) if full_candidates and funded and not demo else None
    if winner or baseline:
        planner = winner[1] if winner else baseline[2]
        name = winner[2] if winner else baseline[3]
        details = next(row for row in trials if row["run_id"] == prefix + name)
        selected = SelectedConfig.model_validate(
            {
                "planner_prompt_version": details["prompt_version"],
                "quality_bar_met": bool(winner),
                "measured_quality": details["quality"],
                "quality_bar": args.min_quality,
                "reason": "Cheapest fully judged combination through all gates"
                if winner
                else "No combination passed all gates; highest measured quality on the complete split",
                "stages": {
                    "analyzer": "gemini-rag-lite",
                    "planner": planner,
                    "verifier": "gemini-rag-lite",
                    "judge": "groq-rag-judge",
                },
            }
        )
        header = f"# {label}\n" if demo else "# Historical replay. No new model calls.\n"
        values = selected.model_dump(exclude_none=True)
        fields_first = {
            key: values[key]
            for key in ("quality_bar_met", "measured_quality", "quality_bar", "reason")
        }
        atomic_text(selected_path, header + yaml.safe_dump(fields_first | values, sort_keys=False))
    elif demo:
        atomic_text(
            selected_path, chr(10).join((f"# {label}", "status: infeasible", "selected: null", ""))
        )
    return {
        "status": "selected" if winner else "fallback_selected" if baseline else "infeasible",
        "source": "saved retrieval judgments",
        "new_model_calls": 0,
        "serving_selection_written": False,
        "selected": winner[2] if winner else baseline[3] if baseline else None,
        "quality_bar_met": bool(winner),
        "notional_spend_usd": str(total),
        "within_budget": funded,
        "completed": {row["run_id"]: row["case_count"] for row in trials},
    }
