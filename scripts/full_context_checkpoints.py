"""Run the revised Flash-Lite evaluation with checkpoints and saved results."""

import argparse
import asyncio
import json
from pathlib import Path
from time import monotonic

import yaml

from planner.config import Settings
from planner.evaluation import aggregate, evaluate_case, load_cases
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.infrastructure import create_qdrant_client, create_redis_client
from planner.runtime import build_live_runtime
from scripts.full_context_demo import save


async def run(gemini38: bool = False) -> None:
    checkpoints = ("S01",) if gemini38 else ("S05", "S19")
    planner_id = "gemini-planner" if gemini38 else "gemini-wiring"
    planner_model = "gemini-3.8-flash" if gemini38 else "gemini-3.5-flash-lite"
    run_name = "run-gemini38-frozen" if gemini38 else "run-flash-lite-obligations"
    folder = Path("data/processed/full-context") / run_name
    folder.mkdir(parents=True, exist_ok=True)
    selection_path = folder / "selected.yaml"
    selection_path.write_text(
        yaml.safe_dump(
            {
                "stages": {
                    "analyzer": "groq-verifier",
                    "planner": planner_id,
                    "verifier": "gemini-wiring",
                    "judge": "groq-judge",
                }
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    cases = {case.id: case for case in load_cases(Path("eval/scenarios.jsonl"))}
    case_ids = (*checkpoints, *(cid for cid in sorted(cases) if cid not in checkpoints))
    settings = Settings.from_env().model_copy(
        update={
            "planner_mode": "full_context",
            "live_processing_approved": True,
            "live_evaluation_approved": True,
            "model_registry_path": Path("config/models-full-context.yaml"),
            "model_pipeline_path": Path("config/pipeline-full-context.yaml"),
            "model_selected_path": selection_path,
            "full_context_cache": folder / "calls",
            "request_deadline_s": 7200,
            "as_of_date": cases[case_ids[0]].as_of_date,
        }
    )
    redis, qdrant = create_redis_client(settings), create_qdrant_client(settings)
    runtime = None
    rows = []
    try:
        budgets = RedisBudgetStore(redis, settings.total_budget_usd, namespace=run_name)
        await budgets.status()
        runtime = build_live_runtime(
            settings, qdrant, budgets, RedisRateLimiter(redis, namespace=run_name)
        )
        runtime.gateway.temporary_http_retries = 2
        runtime.gateway.gemini38_run = gemini38
        for case_id in case_ids:
            result_path = folder / f"{case_id}-result.json"
            failures_path = folder / f"{case_id}-previous-failures.json"
            previous_failures = (
                json.loads(failures_path.read_text(encoding="utf-8"))
                if failures_path.exists()
                else []
            )
            if result_path.exists():
                row = json.loads(result_path.read_text(encoding="utf-8"))
                if row.get("error") or not row.get("schema_valid"):
                    previous_failures.append(row)
                    save(failures_path, previous_failures)
                    result_path.unlink()
                    row = None
            else:
                row = None
            if row is None:
                case = cases[case_id]
                runtime.gateway.current_case = case_id
                started = monotonic()
                row = await evaluate_case(
                    runtime,
                    settings,
                    case,
                    checkpoint=lambda stage, value, cid=case_id: save(
                        folder / f"{cid}-{stage}.json", value
                    ),
                )
                row["planner_model_id"] = planner_id
                row["planner_model"] = planner_model
                row["case_wall_ms"] = round((monotonic() - started) * 1000, 3)
                if previous_failures:
                    row["previous_failures"] = previous_failures
                save(result_path, row)
            stages = {
                attempt["stage"]
                for attempt in row.get("attempts", [])
                if attempt.get("outcome") == "success"
            }
            print(
                json.dumps(
                    {
                        "id": case_id,
                        "error": row.get("error"),
                        "stages": sorted(stages),
                        "quality": row.get("quality"),
                        "kp": row.get("kp"),
                        "gc": row.get("gc"),
                        "st": row.get("st"),
                        "input_tokens": row.get("input_tokens"),
                        "output_tokens": row.get("output_tokens"),
                    }
                ),
                flush=True,
            )
            if (
                row.get("error")
                or not row.get("schema_valid")
                or not {"planner", "verifier", "judge"} <= stages
            ):
                quota_error = row.get("error") == "rate_limited" and (
                    runtime.gateway.daily_allowance_exhausted
                    or any(attempt.get("provider_status") == 429 for attempt in row["attempts"])
                )
                if case_id in checkpoints or quota_error:
                    save_summary(folder, case_ids, rows, stopped_at=case_id)
                    print(f"STOP: {case_id} did not complete.", flush=True)
                    return
                print(f"INCOMPLETE: {case_id}; continuing with the next case.", flush=True)
            else:
                rows.append(row)
            save_summary(folder, case_ids, rows)
    finally:
        if runtime:
            await runtime.gateway.aclose()
        await qdrant.close()
        await redis.aclose()


def save_summary(folder, case_ids, rows, stopped_at=None):
    completed = {row["id"] for row in rows}
    save(
        folder / "checkpoint-summary.json",
        {
            "status": "COMPLETE" if len(completed) == len(case_ids) else "PARTIAL",
            "completed_count": len(completed),
            "unfinished_ids": sorted(set(case_ids) - completed),
            "stopped_at": stopped_at,
            "metrics": aggregate(rows) if rows else None,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gemini38", action="store_true")
    asyncio.run(run(parser.parse_args().gemini38))
