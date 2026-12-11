"""Sequential frozen-split run, stopping on the first failed case without retries."""

import asyncio
import json
from pathlib import Path
from time import monotonic

from planner.config import Settings
from planner.evaluation import aggregate, evaluate_case, load_cases
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.infrastructure import create_qdrant_client, create_redis_client
from planner.runtime import build_live_runtime
from scripts.full_context_demo import save


def progress_report(cases, rows, elapsed, cache):
    complete = [row for row in rows if "error" not in row and row.get("schema_valid")]
    ids = {row["id"] for row in complete}
    usage = []
    for path in cache.glob("*.wire.json"):
        wire = json.loads(path.read_text(encoding="utf-8"))
        if wire.get("case_id") not in {case.id for case in cases}:
            continue
        try:
            parsed = json.loads(wire["body"])
        except (ValueError, TypeError):
            parsed = None
        body = parsed if isinstance(parsed, dict) else {}
        errors = parsed if isinstance(parsed, list) else [body]
        provider_errors = [
            entry.get("error") for entry in errors if isinstance(entry, dict) and entry.get("error")
        ]
        usage.append(
            {
                "id": wire["case_id"],
                "model": body.get("model"),
                "status": wire["status"],
                "usage": body.get("usage"),
                "provider_errors": provider_errors,
                "artifact": str(path),
            }
        )
    return {
        "status": "complete" if len(complete) == len(cases) else "partial",
        "completed": len(complete),
        "total": len(cases),
        "completed_ids": sorted(ids),
        "unfinished_ids": [case.id for case in cases if case.id not in ids],
        "unfinished_questions": [
            {"id": case.id, "scenario": getattr(case, "scenario", None)}
            for case in cases
            if case.id not in ids
        ],
        "attempted": len(rows),
        "failed": [{"id": row["id"], "error": row["error"]} for row in rows if "error" in row],
        "metrics_on_completed_cases_only": aggregate(complete) if complete else None,
        "provider_usage": usage,
        "elapsed_seconds": round(elapsed, 3),
        "repair": "Disabled in full_context mode; no repair inference",
        "retry_policy": "Single attempt per uncached call, no fallback or automatic reask",
    }


async def run():
    folder = Path("data/processed/full-context/run-32768")
    folder.mkdir(parents=True, exist_ok=True)
    cases = sorted(load_cases(Path("eval/scenarios.jsonl")), key=lambda case: case.id)
    assert len({case.as_of_date for case in cases}) == 1
    settings = Settings.from_env().model_copy(
        update={
            "planner_mode": "full_context",
            "live_processing_approved": True,
            "model_registry_path": Path("config/models-full-context.yaml"),
            "model_pipeline_path": Path("config/pipeline-full-context.yaml"),
            "model_selected_path": folder / "no-selection.yaml",
            "request_deadline_s": 7200,
            "as_of_date": cases[0].as_of_date,
        }
    )
    redis, qdrant = create_redis_client(settings), create_qdrant_client(settings)
    runtime, rows, started = None, [], monotonic()
    try:
        budgets = RedisBudgetStore(redis, settings.total_budget_usd, namespace="full-context-32768")
        await budgets.status()
        runtime = build_live_runtime(
            settings, qdrant, budgets, RedisRateLimiter(redis, namespace="full-context")
        )
        for case in cases:
            result_path = folder / f"{case.id}-result.json"
            if result_path.exists():
                row = json.loads(result_path.read_text(encoding="utf-8"))
                print(case.id, "saved result reused", flush=True)
            else:
                runtime.gateway.current_case = case.id
                print(case.id, "starting single-attempt pipeline", flush=True)
                row = await evaluate_case(
                    runtime,
                    settings,
                    case,
                    checkpoint=lambda stage, value: save(folder / f"{case.id}-{stage}.json", value),
                )
                save(result_path, row)
            rows.append(row)
            save(
                folder / "summary.json",
                progress_report(cases, rows, monotonic() - started, settings.full_context_cache),
            )
            print(
                case.id,
                json.dumps(
                    {
                        k: row.get(k)
                        for k in (
                            "error",
                            "quality",
                            "kp",
                            "gc",
                            "st",
                            "input_tokens",
                            "output_tokens",
                            "evaluation_latency_ms",
                        )
                    }
                ),
                flush=True,
            )
            if "error" in row or not row.get("schema_valid"):
                print("STOP: no subsequent question or automatic retry.", flush=True)
                break
    finally:
        save(
            folder / "summary.json",
            progress_report(cases, rows, monotonic() - started, settings.full_context_cache),
        )
        if runtime:
            await runtime.gateway.aclose()
        await qdrant.close()
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(run())
