"""Run the authorized retrieval scenarios without judging or sending gold."""

import argparse
import asyncio
import json
import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import monotonic

import httpx
import yaml

from planner.config import Settings, load_model_registry
from planner.evaluation import answer_items, judge_evidence_record
from planner.full_context import _gemini_output_schema
from planner.gateway.accounting import RequestBudget
from planner.gateway.contracts import GatewayError, RequestContext
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.infrastructure import create_qdrant_client, create_redis_client
from planner.plan_api import PlanResponse, assemble_response
from planner.planning import _gemini_planner_schema
from planner.quote_matching import quote_spans, quote_text
from planner.runtime import build_live_runtime
from planner.verification import evidence_record
from scripts.full_context_demo import save

ROOT = Path("data/processed/rag-final/saved")
CUTOFF = datetime(2026, 12, 13, 4, 30, tzinfo=UTC)
GEMINI_RESET = datetime(2026, 12, 13, 8, tzinfo=UTC)
AS_OF_PATH = Path("eval/scenarios.jsonl")
GROQ_HOST = "https://api.groq.com/openai/v1"
GROQ_MODEL = "openai/gpt-oss-120b"
_RESERVE = """
local n=tonumber(redis.call('GET',KEYS[1]) or ARGV[3])
local amount=tonumber(ARGV[1])
if n+amount>tonumber(ARGV[2]) then return 0 end
redis.call('SET',KEYS[1],n+amount,'EX',172800)
return n+amount
"""


def time_left():
    return (CUTOFF - datetime.now(UTC)).total_seconds()


def quote_window(source, quote, surround=150):
    normalized = quote_text(source)
    spans = quote_spans(normalized, quote_text(quote))
    if not spans:
        return quote
    start, end = spans[0]
    return normalized[max(0, start - surround) : min(len(normalized), end + surround)]


def pack_answer(state, context, elapsed):
    result = state["result"]
    initial = {entry.evidence.chunk_id: entry for entry in state["resolved"].chunks}
    supplied = initial | result.evidence
    draft = state["draft"]
    raw = answer_items("raw", draft, initial)
    final = answer_items("final", result, result.evidence)
    quotes = {}
    for item in (*raw, *final):
        for key, quote in item.quote_texts:
            quotes.setdefault(key, set()).add(quote)
    sources = {}
    for key, snippets in quotes.items():
        record = judge_evidence_record(supplied[key], [])
        source_text = evidence_record(supplied[key])["text"]
        record["windows"] = {quote: quote_window(source_text, quote) for quote in sorted(snippets)}
        sources[key] = record
    response = assemble_response(result, context, latency_ms=elapsed)
    PlanResponse.model_validate_json(response.model_dump_json(), strict=True)
    return {
        "draft": draft.model_dump(mode="json"),
        "answer": response.model_dump(mode="json"),
        "raw": [{**asdict(item), "anchors": sorted(item.anchors)} for item in raw],
        "final": [{**asdict(item), "anchors": sorted(item.anchors)} for item in final],
        "evidence": sources,
        "context_anchors": sorted(
            {(entry.evidence.document_id, entry.evidence.page) for entry in initial.values()}
        ),
        "validation_issues": [vars(issue) for issue in result.validation_issues],
        "answer_latency_ms": elapsed,
    }


def quota_day():
    return (datetime.now(UTC) - timedelta(hours=8)).date().isoformat()


async def collect(
    runtime,
    settings,
    folder,
    redis,
    planner,
    scenarios,
    *,
    retry_connections=False,
    retry_provider=False,
    retry_after_reset=False,
    reserve_planner_requests=0,
    config_fingerprint="",
    second_gemini_project=False,
    retry_key2_503=False,
):
    gateway = runtime.gateway
    gateway._retries = 0
    gateway._timeout = 360
    gateway._connect_timeout = 30
    gateway._client.timeout = httpx.Timeout(360, connect=30)
    attempt = gateway._attempt
    execute = gateway._execute
    minute_rejection = False
    daily_limited = False
    last_planner = 0.0
    planned_before = sum(
        row["model_id"] == "gemini-rag-planner"
        for pattern in (
            "S*-result.json",
            "S*-connection-original.json",
            "S*-provider-original.json",
        )
        for path in folder.glob(pattern)
        for row in json.loads(path.read_text(encoding="utf-8")).get("attempts", ())
    )

    async def classify(response):
        nonlocal minute_rejection
        minute_rejection = False
        if response.status_code == 429:
            await response.aread()
            body = response.text.lower()
            minute_rejection = bool(
                re.search(r"per.?minute|/\s*min\b|\b[tr]pm\b", body)
            ) and not bool(re.search(r"per.?day|daily|\b[tr]pd\b", body))

    async def run_attempt(request, prepared, schema):
        nonlocal daily_limited, last_planner, planned_before
        max_attempts = (
            1 if retry_connections or retry_provider or retry_after_reset or retry_key2_503 else 3
        )
        for retry in range(max_attempts):
            if time_left() <= 0:
                raise GatewayError("deadline_exceeded")
            if request.stage == "planner":
                if delay := max(0, 10 - (monotonic() - last_planner)):
                    await asyncio.sleep(delay)
                last_planner = monotonic()
            if prepared.model.config.model == "gemini-3.8-flash":
                cap = prepared.model.limits.requests_per_day
                if cap is None:
                    raise GatewayError("invalid_request")
                # Four earlier reported dispatches belong to the previous
                # Pacific quota day. Each quota window has its own ledger.
                day = quota_day()
                prior = {
                    "2026-12-11": 4,
                    "2026-12-12": 15 if retry_provider else 9 if retry_connections else 0,
                }.get(day, 0)
                ledger_day = f"{day}:key2" if second_gemini_project else day
                if not await redis.eval(
                    _RESERVE,
                    1,
                    f"nubra:rag:saved:gemini38:{ledger_day}",
                    1,
                    cap if retry else max(0, cap - reserve_planner_requests),
                    0 if second_gemini_project else prior,
                ):
                    daily_limited = True
                    raise GatewayError("rate_limited")
                planned_before += 1
            try:
                return await attempt(request, prepared, schema)
            except GatewayError as exc:
                if exc.provider_hint == "requests_per_day" or (
                    exc.provider_status == 429 and not minute_rejection
                ):
                    daily_limited = True
                    raise
                temporary = exc.provider_status == 503 or (
                    exc.provider_status == 429 and minute_rejection
                )
                if (
                    retry + 1 == max_attempts
                    or not temporary
                    or request.stage == "repair"
                    or time_left() <= 180
                ):
                    raise
                await asyncio.sleep(180)

    async def execute_single(request, schema=None, **kwargs):
        model = gateway.registry.models[request.model_id]
        if (
            request.stage == "judge"
            or model.config.model not in {"gemini-3.8-flash", "gemini-3.5-flash-lite"}
            or not model.base_url.startswith("https://generativelanguage.googleapis.com/")
        ):
            raise GatewayError("invalid_request")
        update = {"single_attempt": True}
        if (
            schema is not None
            and request.response_format is None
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
    for case_id, scenario in scenarios.items():
        target = folder / f"{case_id}-result.json"
        row = json.loads(target.read_text(encoding="utf-8")) if target.exists() else None
        if retry_key2_503:
            original = folder / f"{case_id}-key2-503-original.json"
            if (
                not row
                or row["schema_valid"]
                or original.exists()
                or row.get("gemini_planner_project") != "key2"
                or not any(
                    a["stage"] == "planner" and a.get("provider_status") == 503
                    for a in row["attempts"]
                )
            ):
                continue
            elapsed = datetime.now(UTC).timestamp() - target.stat().st_mtime
            if time_left() <= max(0, 180 - elapsed):
                break
            await asyncio.sleep(max(0, 180 - elapsed))
            with original.open("x", encoding="utf-8") as stream:
                json.dump(row, stream, ensure_ascii=False)
            row = None
        elif retry_after_reset:
            original = (
                folder / f"{case_id}-{'key2' if second_gemini_project else 'reset'}-original.json"
            )
            if not row or row["schema_valid"] or original.exists():
                continue
            with original.open("x", encoding="utf-8") as stream:
                json.dump(row, stream, ensure_ascii=False)
            row = None
        elif retry_connections or retry_provider:
            kind = "provider" if retry_provider else "connection"
            original = folder / f"{case_id}-{kind}-original.json"
            if not row or row.get("error") != f"{kind}_error" or original.exists():
                continue
            if time_left() <= 0:
                break
            # Keep the original result in place until the authorized retry completes.
            # The marker also prevents duplicate dispatch after an interruption.
            with original.open("x", encoding="utf-8") as stream:
                json.dump(row, stream, ensure_ascii=False)
            row = None
        if row is None:
            remaining = min(settings.request_deadline_s, time_left())
            if remaining <= 0:
                break
            context = RequestContext(RequestBudget(settings.max_cost_per_request_usd))
            started = monotonic()
            state = {
                "scenario": scenario,
                "context": context,
                "deadline": started + remaining,
                "optimization": True,
            }
            row = {
                "id": case_id,
                "planner": folder.name,
                "prompt_version": gateway.pipeline.planner_prompt_version,
                "config_fingerprint": config_fingerprint,
                "gemini_planner_project": "key2" if second_gemini_project else "key1",
                "schema_valid": False,
            }
            try:
                async with asyncio.timeout(remaining):
                    async for update in runtime.graph.astream(
                        state, config={"recursion_limit": 8}, stream_mode="updates"
                    ):
                        for delta in update.values():
                            state.update(delta)
                row.update(pack_answer(state, context, round((monotonic() - started) * 1000, 3)))
                row["schema_valid"] = True
            except (GatewayError, TimeoutError) as error:
                row["error"] = (
                    error.code if isinstance(error, GatewayError) else "deadline_exceeded"
                )
            except Exception as error:
                row["error"] = type(error).__name__
            if "draft" in state and "draft" not in row:
                row["draft"] = state["draft"].model_dump(mode="json")
            row["attempts"] = [a.model_dump(mode="json") for a in context.attempts]
            row["input_tokens"] = sum(a.input_tokens or 0 for a in context.attempts)
            row["output_tokens"] = sum(a.output_tokens or 0 for a in context.attempts)
            row["cost_usd"] = float(context.usage().confirmed_cost)
            row["wall_ms"] = round((monotonic() - started) * 1000, 3)
            row["daily_limited"] = daily_limited
            row["quota_day"] = quota_day()
            save(target, row)
        rows = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in sorted(folder.glob("S*-result.json"))
        ]
        completed = [r["id"] for r in rows if r["schema_valid"]]
        save(
            folder / "summary.json",
            {
                "status": "COMPLETE" if len(completed) == 22 else "PARTIAL",
                "completed": completed,
                "attempted": [r["id"] for r in rows],
                "planner_requests_reserved": planned_before,
                "daily_limited": row.get("daily_limited", False),
            },
        )
        print(planner, case_id, row.get("error", "saved"), flush=True)
        if row.get("daily_limited"):
            break


async def main(
    planner: str,
    *,
    retry_connections=False,
    retry_provider=False,
    retry_after_reset=False,
    version="v1",
    case_ids=(),
    target_v1_failures=False,
    second_gemini_project=False,
    retry_key2_503=False,
):
    if retry_key2_503 and (
        not second_gemini_project or version != "v1" or tuple(case_ids) != ("S14",)
    ):
        raise ValueError("The 503 recovery is restricted to S14 on the secondary Gemini project")
    if second_gemini_project and planner != "gemini38":
        raise ValueError("The secondary Gemini project is authorized only for Gemini 3.8")
    if retry_after_reset and (planner != "gemini38" or version != "v1"):
        raise ValueError("The reset retry applies to Gemini 3.8 v1")
    if (
        planner == "gemini38"
        and (retry_after_reset or version == "v2")
        and not second_gemini_project
        and datetime.now(UTC) < GEMINI_RESET
    ):
        raise ValueError("The authorized Gemini 3.8 reset has not occurred")
    folder = ROOT / (planner if version == "v1" else f"{planner}-{version}")
    folder.mkdir(parents=True, exist_ok=True)
    rows = [
        json.loads(line) for line in AS_OF_PATH.read_text(encoding="utf-8").splitlines() if line
    ]
    scenarios = {row["id"]: row["scenario"] for row in sorted(rows, key=lambda row: row["id"])}
    if list(scenarios) != [f"S{i:02}" for i in range(1, 23)]:
        raise ValueError("Expected the frozen scenario IDs")
    if retry_after_reset:
        case_ids = ("S13", "S14")
    if target_v1_failures:
        if planner != "gemini38" or version != "v2":
            raise ValueError("Lowest-ST targeting is only for the partial Gemini 3.8 v2 run")
        recovery = ROOT / "s21-judge-recovery.active"
        while recovery.exists() and time_left() > 5:
            await asyncio.sleep(5)
        if time_left() <= 5:
            return
        rows_by_st = (
            json.loads(path.read_text(encoding="utf-8"))
            for path in (ROOT / "gemini38").glob("S*-judged.json")
        )
        case_ids = tuple(
            row["id"]
            for row in sorted(
                (row for row in rows_by_st if row["status"] == "judged" and row["st"] < 1),
                key=lambda row: (row["st"], row["id"]),
            )
        )
        if not case_ids:
            return
    if case_ids:
        scenarios = {case_id: scenarios[case_id] for case_id in dict.fromkeys(case_ids)}
    if retry_connections or retry_provider:
        if planner != "gemini38":
            raise ValueError("Only the specified Gemini 3.8 connection failures are authorized")
        scenarios = {
            f"S{i:02}": scenarios[f"S{i:02}"] for i in range(11 if retry_provider else 9, 15)
        }

    pipeline = "pipeline.yaml" if planner == "flashlite" else "pipeline-rag-free.yaml"
    settings = Settings.from_env().model_copy(
        update={
            "planner_mode": "retrieval",
            "live_billing_approved": False,
            "model_registry_path": Path("config/models.yaml"),
            "model_pipeline_path": Path("config") / pipeline,
            "model_selected_path": folder / "no-selection.yaml",
            "request_deadline_s": 1800,
            "as_of_date": datetime.fromisoformat(rows[0]["as_of_date"]).date(),
        }
    )
    redis, qdrant = create_redis_client(settings), create_qdrant_client(settings)
    runtime = None
    try:
        budget = RedisBudgetStore(redis, settings.total_budget_usd, namespace="rag-saved-plans")
        await budget.status()
        registry_override = None
        if second_gemini_project:
            project = yaml.safe_load(
                Path("config/gemini-projects.yaml").read_text(encoding="utf-8")
            )
            models = load_model_registry(settings.model_registry_path)
            registry_override = models.model_copy(
                update={
                    "models": [
                        entry.model_copy(update={"api_key_env": project["secondary_key_env"]})
                        if entry.model == project["planner_model"]
                        and entry.api_key_env == project["primary_key_env"]
                        else entry
                        for entry in models.models
                    ]
                }
            )
        runtime = build_live_runtime(
            settings,
            qdrant,
            budget,
            RedisRateLimiter(redis, namespace="rag-final"),
            registry_override=registry_override,
        )
        runtime.gateway.pipeline = runtime.gateway.pipeline.model_copy(
            update={"planner_prompt_version": version}
        )
        fingerprint = sha256(runtime.gateway.pipeline.model_dump_json().encode())
        if registry_override:
            fingerprint.update(registry_override.model_dump_json().encode())
        for path in (
            settings.model_registry_path,
            Path("planner/planning.py"),
            Path("planner/completion.py"),
        ):
            fingerprint.update(path.read_bytes())
        await collect(
            runtime,
            settings,
            folder,
            redis,
            planner,
            scenarios,
            retry_connections=retry_connections,
            retry_provider=retry_provider,
            retry_after_reset=retry_after_reset,
            reserve_planner_requests=3 if version == "v2" and planner == "gemini38" else 0,
            config_fingerprint=fingerprint.hexdigest(),
            second_gemini_project=second_gemini_project,
            retry_key2_503=retry_key2_503,
        )
    finally:
        if runtime:
            await runtime.gateway.aclose()
        await qdrant.close()
        await redis.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--planner", required=True, choices=("flashlite", "gemini38"))
    parser.add_argument("--retry-connections", action="store_true")
    parser.add_argument("--retry-provider", action="store_true")
    parser.add_argument("--retry-after-reset", action="store_true")
    parser.add_argument("--version", choices=("v1", "v2", "v3"), default="v1")
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--target-v1-failures", action="store_true")
    parser.add_argument("--second-gemini-project", action="store_true")
    parser.add_argument("--retry-key2-503", action="store_true")
    args = parser.parse_args()
    asyncio.run(
        main(
            args.planner,
            retry_connections=args.retry_connections,
            retry_provider=args.retry_provider,
            retry_after_reset=args.retry_after_reset,
            version=args.version,
            case_ids=args.case,
            target_v1_failures=args.target_v1_failures,
            second_gemini_project=args.second_gemini_project,
            retry_key2_503=args.retry_key2_503,
        )
    )
