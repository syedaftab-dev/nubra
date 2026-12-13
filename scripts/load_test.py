"""25 parallel POST /v1/plan requests against a running Nubra service.
Usage: python scripts/load_test.py [base_url] [n] [out_json]
"""

import asyncio
import json
import statistics
import sys
import time

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 25
OUT = sys.argv[3] if len(sys.argv) > 3 else "load_25.json"
SCENARIOS = [
    "A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do?",
    "A fintech app wants to place orders for its users through a broker API using one shared API key. Is this allowed?",
    "A broker wants to offer a black-box algo strategy to retail clients. What registration is needed?",
]


async def one(client, i):
    body = {"scenario": SCENARIOS[i % len(SCENARIOS)]}
    t0 = time.monotonic()
    try:
        r = await client.post(f"{BASE}/v1/plan", json=body)
        dt = time.monotonic() - t0
        row = {
            "i": i,
            "status": r.status_code,
            "seconds": round(dt, 2),
            "retry_after": r.headers.get("retry-after"),
            "request_id": r.headers.get("x-request-id"),
            "mode": r.headers.get("x-nubra-mode"),
            "repair_skipped": r.headers.get("x-nubra-repair") == "skipped",
        }
        if r.status_code == 200:
            d = r.json()
            row["plan_steps"] = len(d.get("plan", []))
            row["planner_model"] = next(
                (m["model"] for m in d["usage"]["models"] if m["step"] == "planner"), None
            )
        else:
            try:
                error = r.json().get("error", {})
                row["error_type"] = error.get("type")
                row["error_stage"] = error.get("stage")
                row["error_cause"] = error.get("cause")
            except Exception:
                row["error_type"] = "non_json"
        return row
    except Exception as e:
        return {
            "i": i,
            "status": "client_error",
            "seconds": round(time.monotonic() - t0, 2),
            "error_type": type(e).__name__,
        }


async def main():
    limits = httpx.Limits(max_connections=N, max_keepalive_connections=N)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(900.0, connect=30.0), limits=limits, trust_env=False
    ) as c:
        start = time.monotonic()
        rows = await asyncio.gather(*[one(c, i) for i in range(N)])
        wall = time.monotonic() - start
    ok = [r for r in rows if r["status"] == 200]
    codes = {}
    for r in rows:
        codes[str(r["status"])] = codes.get(str(r["status"]), 0) + 1
    secs = sorted(r["seconds"] for r in rows)

    def pct(p):
        return secs[min(len(secs) - 1, int(round(p * (len(secs) - 1))))]

    models = {}
    for r in ok:
        models[r.get("planner_model")] = models.get(r.get("planner_model"), 0) + 1
    summary = {
        "requests": N,
        "successes": len(ok),
        "status_counts": codes,
        "p50_s": round(statistics.median(secs), 2),
        "p95_s": pct(0.95),
        "wall_clock_s": round(wall, 1),
        "planner_models": models,
        "with_plan_steps": sum(1 for r in ok if r.get("plan_steps", 0) > 0),
    }
    with open(OUT, "w", encoding="utf-8") as output:
        json.dump({"summary": summary, "rows": rows}, output, indent=2)
    print(json.dumps(summary, indent=2))


asyncio.run(main())
