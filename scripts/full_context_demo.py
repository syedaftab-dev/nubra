"""One explicitly selected full-context demonstration; never loops over scenarios."""

import argparse
import asyncio
import json
from pathlib import Path
from time import monotonic

from planner.config import Settings, load_model_registry
from planner.evaluation import evaluate_case, load_cases
from planner.full_context import FullContextGateway
from planner.gateway import Message, RequestContext
from planner.gateway.accounting import RequestBudget
from planner.gateway.redis_budget import RedisBudgetStore
from planner.gateway.redis_rate import RedisRateLimiter
from planner.gateway.routing import load_pipeline
from planner.infrastructure import create_qdrant_client, create_redis_client
from planner.plan_api import assemble_response
from planner.planning import UnverifiedPlanDraft
from planner.runtime import approved_live_registry, build_live_runtime


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    temporary.replace(path)


async def run(phase):
    folder = Path("data/processed/full-context")
    folder.mkdir(exist_ok=True, parents=True)
    settings = Settings.from_env().model_copy(
        update={
            "planner_mode": "full_context",
            "live_processing_approved": True,
            "model_registry_path": Path("config/models-full-context.yaml"),
            "model_pipeline_path": Path("config/pipeline-full-context.yaml"),
            "model_selected_path": folder / "no-selection.yaml",
            "request_deadline_s": 7200,
        }
    )
    redis = create_redis_client(settings)
    qdrant = create_qdrant_client(settings)
    runtime = None
    try:
        await redis.ping()
        if phase == "wiring":
            output = folder / "wiring.json"
            if output.exists():
                print("Wiring already saved; no repeat.", flush=True)
                return
            models = load_model_registry(settings.model_registry_path)
            registry = approved_live_registry(settings, models)
            pipeline = load_pipeline(settings.model_pipeline_path, models)
            async with FullContextGateway(
                registry,
                RedisBudgetStore(redis, settings.total_budget_usd, namespace="full-context"),
                RedisRateLimiter(redis, namespace="full-context"),
                pipeline=pipeline,
                configured_live_models=frozenset(registry.models),
                cache=settings.full_context_cache,
                spacing_redis=redis,
                retries_per_model=0,
                attempt_timeout_s=600,
            ) as gateway:
                context = RequestContext(RequestBudget(settings.max_cost_per_request_usd))
                request = gateway.request_for(
                    "planner",
                    (
                        Message(
                            role="system",
                            content='Synthetic wiring test version 2. Return exactly this shape: {"plan":[{"step":"Log visitor arrivals.","why":"The toy rule requires an arrival record.","element_ids":["e1"],"citations":[{"evidence_id":"E1","quote":"Every visitor shall record the arrival time."}]}],"not_allowed":[],"open_questions":[]}. This is a fictional format test, not a regulatory question.',
                        ),
                        Message(
                            role="user",
                            content="Fictional library rule E1 p1: Every visitor shall record the arrival time.",
                        ),
                    ),
                    context,
                    deadline=monotonic() + 900,
                )
                request = request.model_copy(update={"model_id": "gemini-wiring"})
                draft, response = await gateway.generate_json_with_response(
                    request, UnverifiedPlanDraft
                )
                save(
                    output,
                    {
                        "model": response.actual_provider_model,
                        "draft": draft.model_dump(),
                        "response": response.model_dump(mode="json"),
                        "attempts": [a.model_dump(mode="json") for a in context.attempts],
                    },
                )
                print("Synthetic Gemini 3.5 wiring saved.", flush=True)
            return
        case = next(c for c in load_cases(Path("eval/scenarios.jsonl")) if c.id == "S01")
        settings = settings.model_copy(update={"as_of_date": case.as_of_date})
        runtime = build_live_runtime(
            settings,
            qdrant,
            RedisBudgetStore(redis, settings.total_budget_usd, namespace="full-context"),
            RedisRateLimiter(redis, namespace="full-context"),
        )
        context = RequestContext(RequestBudget(settings.max_cost_per_request_usd))
        started = monotonic()
        state = await runtime.graph.ainvoke(
            {
                "scenario": case.scenario,
                "context": context,
                "deadline": started + 7200,
                "optimization": True,
            }
        )
        save(
            folder / "S01-answer.json",
            {
                "draft": state["draft"].model_dump(mode="json"),
                "answer": assemble_response(
                    state["result"], context, latency_ms=(monotonic() - started) * 1000
                ).model_dump(mode="json"),
                "validation_issues": [vars(x) for x in state["result"].validation_issues],
                "attempts": [a.model_dump(mode="json") for a in context.attempts],
                "chunk_count": len(state["resolved"].chunks),
            },
        )
        print("S01 answer saved; judging with fixed Groq judge.", flush=True)
        row = await evaluate_case(runtime, settings, case)
        save(folder / "S01-judge.json", row)
        print(
            json.dumps(
                {
                    k: row.get(k)
                    for k in ("error", "quality", "kp", "gc", "st", "input_tokens", "output_tokens")
                }
            ),
            flush=True,
        )
    finally:
        if runtime:
            await runtime.gateway.aclose()
        await qdrant.close()
        await redis.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["wiring", "one"], required=True)
    args = parser.parse_args()
    try:
        asyncio.run(run(args.phase))
    except Exception as exc:
        folder = Path("data/processed/full-context")
        save(
            folder / (args.phase + "-error.json"),
            {"error": getattr(exc, "code", type(exc).__name__)},
        )
        print("Stopped:", getattr(exc, "code", type(exc).__name__), flush=True)
        raise SystemExit(1) from None
