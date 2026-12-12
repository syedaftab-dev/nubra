"""Run the exact public assignment examples through the live HTTP service."""

import argparse
import asyncio
import math
from collections import Counter
from pathlib import Path
from time import monotonic

import httpx

from planner.plan_api import PlanResponse
from scripts.full_context_demo import save
from scripts.rag_final_evaluation import time_left

SCENARIOS = (
    "A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do?",
    "A research analyst wants to sell a strategy whose logic is hidden from subscribers and that places orders for them automatically, through several brokers. How can this be done compliantly?",
    "A fintech app with no SEBI registration wants to place orders for its users through a broker's API using one shared API key. Is this possible, and if not, what is the nearest compliant setup?",
)


async def request(client, scenario):
    start = monotonic()
    if time_left() <= 625:
        return {
            "status": None,
            "error": "server deadline would cross the model cutoff",
            "wall_s": 0,
        }
    try:
        async with asyncio.timeout(time_left()):
            response = await client.post("/v1/plan", json={"scenario": scenario})
        row = {
            "status": response.status_code,
            "wall_s": monotonic() - start,
            "request_id": response.headers.get("X-Request-ID"),
            "mode": response.headers.get("X-Nubra-Mode"),
        }
        if retry_after := response.headers.get("Retry-After"):
            row["retry_after_s"] = retry_after
        if response.is_success and row["mode"] == "live":
            row["answer"] = PlanResponse.model_validate(response.json()).model_dump(mode="json")
        else:
            row["error"] = response.json().get("error", {}).get("type", "not_live")
        return row
    except (httpx.HTTPError, ValueError, TimeoutError) as error:
        return {"status": None, "error": type(error).__name__, "wall_s": monotonic() - start}


async def main(url, load, output):
    async with httpx.AsyncClient(base_url=url, timeout=650) as client:
        ready = await client.get("/readyz")
        if not ready.is_success:
            raise RuntimeError(f"Readiness returned HTTP {ready.status_code}")
        output.mkdir(parents=True, exist_ok=True)
        if load:
            before = (await client.get("/v1/usage")).json()
            started = monotonic()
            rows = await asyncio.gather(*(request(client, SCENARIOS[i % 3]) for i in range(25)))
            after = (await client.get("/v1/usage")).json()
            ordered = sorted(row["wall_s"] for row in rows)
            save(
                output / "live_load.json",
                {
                    "wall_s": monotonic() - started,
                    "latency_p50_s": ordered[math.ceil(25 * 0.50) - 1],
                    "latency_p95_s": ordered[math.ceil(25 * 0.95) - 1],
                    "status_counts": dict(Counter(str(row["status"]) for row in rows)),
                    "ledger_before": before,
                    "ledger_after": after,
                    "requests": [
                        {key: value for key, value in row.items() if key != "answer"}
                        for row in rows
                    ],
                },
            )
        else:
            rows = []
            for i, scenario in enumerate(SCENARIOS, 1):
                row = await request(client, scenario)
                if "answer" in row:
                    save(output / f"scenario{i}.json", row["answer"])
                rows.append({key: value for key, value in row.items() if key != "answer"})
            save(Path("data/processed/rag-final/live_examples.json"), rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--output", type=Path, default=Path("examples"))
    parser.add_argument("--load", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.url, args.load, args.output))
