"""Run the approved retrieval-only baseline and checkpoint each case locally."""

import argparse
import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from planner.config import Settings
from planner.evaluation import aggregate, answer_items, evaluate_case, load_cases
from planner.full_context import _gemini_output_schema
from planner.gateway.contracts import GatewayError
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.infrastructure import create_qdrant_client, create_redis_client
from planner.planning import _gemini_planner_schema
from planner.runtime import build_live_runtime, require_judge_permission
from scripts.full_context_demo import save

GROQ_HOST = "https://api.groq.com/openai/v1"
GROQ_MODEL = "openai/gpt-oss-120b"
_RESERVE = """
local now=tonumber(redis.call('TIME')[1])
local key=KEYS[1]
local n=tonumber(redis.call('GET',key) or '0')
local amount=tonumber(ARGV[1])
if n+amount>tonumber(ARGV[2]) then return 0 end
redis.call('SET',key,n+amount,'EXAT',now+172800)
return n+amount
"""


def missed_points(case, state, judgment, raw, final):
    resolved = state["resolved"].chunks
    context = {(e.evidence.document_id, e.evidence.page) for e in resolved}
    issues = {issue.item_id for issue in state["result"].validation_issues}
    counts = {}
    for point in case.key_points:
        mapped = judgment.key_points[point.id]
        item = next((item for item in final if item.id == mapped), None)
        if (
            item
            and item.kind == point.type
            and item.valid
            and (item.kind == "open_question" or judgment.claims[item.id] == "supported")
        ):
            continue
        anchors = set(point.acceptable_citations)
        cited_raw = [item for item in raw if item.kind == point.type and item.anchors & anchors]
        cited_final = [item for item in final if item.kind == point.type and item.anchors & anchors]
        if anchors and not context & anchors:
            cause = "evidence not in context"
        elif mapped or cited_final:
            cause = "judge mismatch"
        elif cited_raw:
            prefix = {"plan": "p", "not_allowed": "n", "open_question": "q"}[point.type]
            if all(prefix + item.id.rsplit(":", 1)[1] in issues for item in cited_raw):
                cause = "binder rejected"
            else:
                cause = "verifier rejected"
        else:
            cause = "planner omitted"
        counts[point.id] = cause
    return {"missed_key_points": counts}


async def main(planner: str, *, resume_after_reset: bool = False):
    flashlite = planner == "flashlite"
    root = Path("data/processed/rag-final") / (
        "flashlite-schema" if flashlite else "gemini38-medium"
    )
    checkpoints = ("S05", "S19") if flashlite else ("S05",)
    pipeline_path = Path("config") / (
        "pipeline-rag-flashlite.yaml" if flashlite else "pipeline-rag-free.yaml"
    )
    cases = {case.id: case for case in load_cases(Path("eval/scenarios.jsonl"))}
    order = (*checkpoints, *(case_id for case_id in sorted(cases) if case_id not in checkpoints))
    root.mkdir(parents=True, exist_ok=True)
    settings = Settings.from_env().model_copy(
        update={
            "planner_mode": "retrieval",
            "live_billing_approved": False,
            "model_registry_path": Path("config/models-rag-free.yaml"),
            "model_pipeline_path": pipeline_path,
            "model_selected_path": root / "no-selection.yaml",
            "request_deadline_s": 1800,
            "as_of_date": cases[order[0]].as_of_date,
        }
    )
    redis, qdrant = create_redis_client(settings), create_qdrant_client(settings)
    runtime = None
    rows = []
    stopped = None
    daily_limited = False
    minute_rejection = False
    try:
        budgets = RedisBudgetStore(redis, settings.total_budget_usd, namespace="rag-final")
        await budgets.status()
        limiter = RedisRateLimiter(redis, namespace="rag-final")
        runtime = build_live_runtime(settings, qdrant, budgets, limiter)
        gateway = runtime.gateway
        judge = gateway.pipeline.route("judge")
        model = gateway.registry.models[judge.model]
        if model.base_url != GROQ_HOST or model.config.model != GROQ_MODEL or judge.fallback:
            raise ValueError("Only the authorized fixed Groq judge may receive gold.")
        require_judge_permission(settings, gateway.registry, gateway.pipeline)
        gateway._retries = 0
        gateway._timeout = 360
        gateway._connect_timeout = 30
        gateway._client.timeout = httpx.Timeout(360, connect=30)
        attempt = gateway._attempt
        execute = gateway._execute

        async def classify(response):
            nonlocal minute_rejection
            minute_rejection = False
            if response.status_code != 429:
                return
            await response.aread()
            body = response.text.lower()
            minute_rejection = bool(
                re.search(r"per.?minute|/\s*min\b|\b[tr]pm\b", body)
            ) and not bool(re.search(r"per.?day|daily|\b[tr]pd\b", body))

        last_planner_attempt = 0.0

        async def run_attempt(request, prepared, schema):
            nonlocal daily_limited, last_planner_attempt
            max_attempts = 1 if not flashlite and case_id == "S05" else 3
            for retry in range(max_attempts):
                if request.stage == "planner":
                    clock = asyncio.get_running_loop().time
                    delay = 10 - (clock() - last_planner_attempt)
                    if delay > 0:
                        await asyncio.sleep(delay)
                    last_planner_attempt = clock()
                now = datetime.now(UTC)
                if request.stage == "judge":
                    tokens = prepared.input_tokens + prepared.output_tokens
                    if tokens > 8000:
                        raise GatewayError("rate_limited")
                    # Leave space for the synthetic gate and avoid using the published ceiling.
                    count = await redis.eval(
                        _RESERVE, 1, f"nubra:rag:judge:{now.date()}", tokens, 195000
                    )
                elif prepared.model.config.model == "gemini-3.8-flash":
                    day = (now - timedelta(hours=8)).date()
                    # The one synthetic call also consumes this model's daily quota.
                    initial = 19 if str(day) == "2026-12-12" else 20
                    count = await redis.eval(_RESERVE, 1, f"nubra:rag:gemini38:{day}", 1, initial)
                else:
                    count = 1
                if not count:
                    daily_limited = True
                    raise GatewayError("rate_limited")
                try:
                    return await attempt(request, prepared, schema)
                except GatewayError as exc:
                    if exc.provider_status == 429 and not minute_rejection:
                        daily_limited = True
                        raise
                    retry_status = exc.provider_status == 503 or (
                        exc.provider_status == 429 and minute_rejection
                    )
                    if retry + 1 == max_attempts or not retry_status or request.stage == "repair":
                        raise
                    print(
                        f"Retry {request.stage} after HTTP {exc.provider_status}; waiting 180s",
                        flush=True,
                    )
                    await asyncio.sleep(180)

        async def execute_single(request, schema=None, **kwargs):
            update = {"single_attempt": True}
            provider_model = gateway.registry.models[request.model_id]
            if (
                schema is not None
                and provider_model.base_url.startswith("https://generativelanguage.googleapis.com/")
                and request.stage in {"planner", "repair", "verifier"}
            ):
                wire_schema = (
                    _gemini_output_schema(schema)
                    if request.stage == "verifier"
                    else _gemini_planner_schema()
                )
                update["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": f"rag_{request.stage}", "schema": wire_schema},
                }
            return await execute(request.model_copy(update=update), schema, **kwargs)

        gateway._client.event_hooks["response"].append(classify)
        gateway._attempt = run_attempt
        gateway._execute = execute_single
        for case_id in order:
            target = root / f"{case_id}-result.json"
            row = json.loads(target.read_text(encoding="utf-8")) if target.exists() else None
            quota_day = (datetime.now(UTC) - timedelta(hours=8)).date().isoformat()
            if (
                row
                and row.get("daily_limited")
                and resume_after_reset
                and row.get("quota_day", quota_day) < quota_day
            ):
                failures = root / f"{case_id}-failures.json"
                previous = (
                    json.loads(failures.read_text(encoding="utf-8")) if failures.exists() else []
                )
                save(failures, [*previous, row])
                row = None
            if row is None:
                case = cases[case_id]
                row = await evaluate_case(
                    runtime,
                    settings,
                    case,
                    observe=lambda state, judgment, raw: missed_points(
                        case,
                        state,
                        judgment,
                        raw,
                        answer_items("final", state["result"], state["result"].evidence),
                    ),
                    checkpoint=lambda stage, value: save(root / f"{case_id}-{stage}.json", value),
                )
                row["daily_limited"] = daily_limited
                row["quota_day"] = quota_day
                save(target, row)
            rows.append(row)
            print(
                case_id,
                {k: row[k] for k in ("kp", "gc", "st", "quality", "error") if k in row},
                flush=True,
            )
            if row.get("daily_limited") or (case_id in checkpoints and "error" in row):
                stopped = case_id
                break
            write_summary(root, cases, rows, stopped)
    finally:
        write_summary(root, cases, rows, stopped)
        if runtime:
            await runtime.gateway.aclose()
        await qdrant.close()
        await redis.aclose()


def write_summary(root, cases, rows, stopped):
    completed = [row for row in rows if "error" not in row and row["schema_valid"]]
    ids = {row["id"] for row in completed}
    save(
        root / "summary.json",
        {
            "status": "COMPLETE" if len(ids) == len(cases) else "PARTIAL",
            "completed": sorted(ids),
            "unfinished": sorted(cases.keys() - ids),
            "stopped": stopped,
            "metrics": aggregate(completed) if completed else None,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--planner", required=True, choices=("flashlite", "gemini38"))
    parser.add_argument("--resume-after-reset", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.planner, resume_after_reset=args.resume_after_reset))
