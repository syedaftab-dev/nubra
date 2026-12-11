"""Run reproducible concurrency and accounting checks against real Redis and Qdrant."""

import argparse
import asyncio
import json
import math
import os
import socket
import sys
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from time import time_ns
from uuid import uuid4

import httpx

from planner.config import Settings
from planner.gateway.redis_budget import LedgerStatus, RedisBudgetStore
from planner.infrastructure import create_redis_client
from planner.plan_api import PlanResponse

WINDOW_NS = 60_000_000_000
GENERIC = "A hypothetical broker asks about client-generated trading algorithms."
EXAMPLE = "Broker enables retail Python strategies"


@dataclass(frozen=True)
class Profile:
    name: str
    requests: int
    workers: int = 2
    rpm: int = 2000
    tpm: int = 16_000_000
    budget: str = "5"
    deadline: int = 90
    faults: bool = False
    redis_down: bool = False
    zero_request_budget: bool = False
    rollover: bool = False


PROFILES = (
    Profile("single25", 25, workers=1),
    Profile("multi25", 25),
    Profile("single100", 100, workers=1),
    Profile("multi100", 100),
    Profile("request-budget", 25, zero_request_budget=True),
    Profile("global-budget", 25, budget="0.025", deadline=15),
    Profile("faults", 6, faults=True, deadline=25),
    Profile("redis-down", 12, redis_down=True, deadline=10),
    Profile("tpm", 18, tpm=9000, deadline=5),
    Profile("rpm", 18, rpm=6, deadline=5, rollover=True),
)


def port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@asynccontextmanager
async def process(
    target: str, listen_port: int, workers: int, env: dict[str, str], log: Path
) -> AsyncIterator[None]:
    with log.open("wb") as stream:
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "uvicorn",
            target,
            "--host",
            "127.0.0.1",
            "--port",
            str(listen_port),
            "--workers",
            str(workers),
            "--no-access-log",
            stdout=stream,
            stderr=asyncio.subprocess.STDOUT,
            env={**os.environ, **env},
        )
        try:
            yield
        finally:
            if child.returncode is None:
                child.terminate()
                try:
                    await asyncio.wait_for(child.wait(), 10)
                except TimeoutError:
                    child.kill()
                    await child.wait()


async def wait_ready(client: httpx.AsyncClient, path: str, expected: int) -> None:
    async with asyncio.timeout(75):
        while True:
            try:
                if (await client.get(path, timeout=3)).status_code == expected:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.25)


def attempt_tokens(row: dict) -> int:
    if row["status"] == 200 and row["fault"] is None:
        return row["input_tokens"] + row["output_tokens"]
    return row["wire_bytes"] + 96 + row["output_cap"]


def rolling_peaks(rows: list[dict]) -> dict:
    """Recompute half-open 60-second windows from provider receipt times."""
    ordered = sorted(rows, key=lambda row: row["received_ns"])
    peak_rpm = peak_tpm = peak_admission_tpm = 0
    left = 0
    for index, row in enumerate(ordered):
        now = row["received_ns"]
        while ordered[left]["received_ns"] <= now - WINDOW_NS:
            left += 1
        window = ordered[left : index + 1]
        peak_rpm = max(peak_rpm, len(window))
        peak_tpm = max(peak_tpm, sum(attempt_tokens(item) for item in window))
        peak_admission_tpm = max(
            peak_admission_tpm,
            sum(
                item["wire_bytes"] + 96 + item["output_cap"]
                if item["finished_ns"] > now
                else attempt_tokens(item)
                for item in window
            ),
        )
    return {"rpm": peak_rpm, "retained_tpm": peak_tpm, "admission_tpm": peak_admission_tpm}


def peak_overlap(rows: list[dict], start: str, end: str) -> int:
    events = [(row[start], 1) for row in rows] + [(row[end], -1) for row in rows]
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(peak, active)
    return peak


def expected_ledger(rows: list[dict], input_price: Decimal, output_price: Decimal) -> dict:
    """Compute independent integer micro-USD expectations from received wire data."""
    confirmed = uncertain = inputs = outputs = 0
    for row in rows:
        if row["fault"] in {"timeout", "500"}:
            amount = (row["wire_bytes"] + 96) * input_price + row["output_cap"] * output_price
            uncertain += math.ceil(amount)
        elif row["status"] == 200:
            inputs += row["input_tokens"]
            outputs += row["output_tokens"]
            amount = row["input_tokens"] * input_price + row["output_tokens"] * output_price
            confirmed += math.ceil(amount)
    return {
        "confirmed": Decimal(confirmed) / 1_000_000,
        "uncertain": Decimal(uncertain) / 1_000_000,
        "reserved": Decimal(0),
        "known_input_tokens": inputs,
        "known_output_tokens": outputs,
    }


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


async def burst(
    client: httpx.AsyncClient,
    count: int,
    *,
    zero_budget: bool = False,
    generic_only: bool = False,
) -> list[dict]:
    launch = asyncio.Event()

    async def submit(index: int) -> dict:
        await launch.wait()
        started_ns = time_ns()
        payload = {"scenario": EXAMPLE if not generic_only and index % 10 == 0 else GENERIC}
        if zero_budget and index % 2 == 0:
            payload["max_cost_usd"] = 0
        try:
            response = await client.post("v1/plan", json=payload)
            end_ns = time_ns()
            result = {
                "request_id": response.headers.get("X-Request-ID"),
                "status": response.status_code,
                "start_ns": started_ns,
                "end_ns": end_ns,
                "budget_zero": "max_cost_usd" in payload,
            }
            if response.is_success:
                plan = PlanResponse.model_validate_json(response.content, strict=True)
                result.update(
                    usage=plan.usage.model_dump(),
                    citations=sum(len(item.citations) for item in (*plan.plan, *plan.not_allowed)),
                )
            else:
                result["error"] = response.json()["error"]["type"]
            return result
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            return {
                "request_id": None,
                "status": 0,
                "error": type(exc).__name__,
                "start_ns": started_ns,
                "end_ns": time_ns(),
                "budget_zero": "max_cost_usd" in payload,
            }

    tasks = [asyncio.create_task(submit(index)) for index in range(count)]
    await asyncio.sleep(0)
    launch.set()
    return list(await asyncio.gather(*tasks))


def verify(
    profile: Profile,
    rows: list[dict],
    attempts: list[dict],
    expected: dict,
    ledger: LedgerStatus | None,
    peak_exposure: Decimal,
) -> list[str]:
    errors = []
    statuses = Counter(row["status"] for row in rows)
    ids = {row["request_id"] for row in rows}
    if None in ids or len(ids) != len(rows):
        errors.append("missing or duplicate API request IDs")
    if {row["request_id"] for row in attempts} - ids:
        errors.append("provider request missing from API results")
    if len({row["provider_attempt_id"] for row in attempts}) != len(attempts):
        errors.append("duplicate provider attempt IDs")
    if ledger is not None and any(getattr(ledger, key) != val for key, val in expected.items()):
        errors.append("provider/Redis ledger mismatch")
    if peak_exposure > Decimal(profile.budget):
        errors.append("sampled Redis exposure exceeded the global cap")
    peaks = rolling_peaks(attempts)
    if peaks["rpm"] > profile.rpm or peaks["admission_tpm"] > profile.tpm:
        errors.append("provider log violated a rolling quota")
    if profile.redis_down:
        if (
            attempts
            or statuses != {503: profile.requests}
            or any(row.get("error") != "accounting_unavailable" for row in rows)
        ):
            errors.append("Redis failure did not block every provider dispatch")
    elif profile.zero_request_budget:
        zero_ids = {row["request_id"] for row in rows if row["budget_zero"]}
        if any(row["request_id"] in zero_ids for row in attempts) or any(
            row["status"] != (402 if row["budget_zero"] else 200) for row in rows
        ):
            errors.append("per-request budget isolation or pre-dispatch rejection failed")
    elif profile.name == "global-budget":
        if not statuses[402] or set(statuses) - {200, 402}:
            errors.append("global budget exhaustion did not return typed rejections")
    elif profile.name in {"rpm", "tpm"}:
        if not attempts or not statuses[504] or set(statuses) - {200, 429, 504}:
            errors.append("restrictive quota did not exercise deadline-bound blocking")
        if profile.rollover and (
            rows[-1]["status"] != 200
            or peaks["rpm"] != profile.rpm
            or max(row["received_ns"] for row in attempts)
            - min(row["received_ns"] for row in attempts)
            < WINDOW_NS
        ):
            errors.append("RPM rolling-window rollover did not complete")
    elif statuses != {200: profile.requests}:
        errors.append("expected successful end-to-end requests")

    if profile.faults:
        per_request: dict[str, list[dict]] = {row["request_id"]: [] for row in rows}
        for row in attempts:
            per_request[row["request_id"]].append(row)
        expected_calls = [
            ("analyzer", "audit-primary", "429"),
            ("analyzer", "audit-primary", None),
            ("planner", "audit-primary", "500"),
            ("planner", "audit-primary", "500"),
            ("planner", "audit-backup", None),
            ("verifier", "audit-primary", "timeout"),
            ("verifier", "audit-primary", None),
        ]
        for sequence in per_request.values():
            observed = sorted(sequence, key=lambda row: row["received_ns"])
            if [(row["stage"], row["model"], row["fault"]) for row in observed] != expected_calls:
                errors.append("retry or fallback sequence did not match the injected faults")
                break
            if observed[1]["received_ns"] - observed[0]["finished_ns"] < 120_000_000:
                errors.append("analyzer retried before Retry-After elapsed")
                break
    if profile.name in {"single25", "multi25", "single100", "multi100"}:
        if peak_overlap(rows, "start_ns", "end_ns") != profile.requests:
            errors.append("API burst did not fully overlap")
        if len({row["worker_pid"] for row in attempts}) != profile.workers:
            errors.append("expected API workers did not all dispatch")
    return errors


async def run_profile(profile: Profile, output: Path, args: argparse.Namespace) -> dict:
    output.mkdir()
    provider_port, api_port = port(), port()
    namespace = f"audit:{profile.name}:{uuid4().hex[:12]}"
    provider_log = output / "provider.jsonl"
    provider_log.touch()
    env = {
        "PLAN_MODE": "mock",
        "AS_OF_DATE": "2026-12-10",
        "MOCK_RPM": str(profile.rpm),
        "MOCK_TPM": str(profile.tpm),
        "WORKERS": str(profile.workers),
        "MAX_INFLIGHT": "128",
        "TOTAL_BUDGET_USD": profile.budget,
        "MAX_COST_PER_REQUEST_USD": "0.25",
        "REQUEST_DEADLINE_S": str(profile.deadline),
        "BUDGET_LEDGER_NAMESPACE": namespace,
        "RATE_LIMIT_NAMESPACE": namespace,
        "AUDIT_PROVIDER_PORT": str(provider_port),
        "AUDIT_PROVIDER_LOG": str(provider_log.resolve()),
        "AUDIT_ATTEMPT_TIMEOUT": "0.6" if profile.faults else "10",
        "AUDIT_FAULTS": str(int(profile.faults)),
        "AUDIT_LATENCY": str(args.latency),
        "AUDIT_INPUT_TOKENS": str(args.input_tokens),
        "AUDIT_OUTPUT_TOKENS": str(args.output_tokens),
        "AUDIT_INPUT_PRICE": str(args.input_price),
        "AUDIT_OUTPUT_PRICE": str(args.output_price),
        "HF_HUB_OFFLINE": "1",
    }
    if profile.redis_down:
        env["REDIS_URL"] = "redis://127.0.0.1:1/0"
    redis = create_redis_client(Settings.from_env())
    store = RedisBudgetStore(redis, Decimal(profile.budget), namespace=namespace)
    peak_exposure = Decimal(0)
    peak_reserved = Decimal(0)
    samples = 0
    settled = None

    async def monitor() -> None:
        nonlocal peak_exposure, peak_reserved, samples
        while True:
            snapshot = await store.status()
            peak_reserved = max(peak_reserved, snapshot.reserved)
            peak_exposure = max(
                peak_exposure, snapshot.confirmed + snapshot.uncertain + snapshot.reserved
            )
            samples += 1
            await asyncio.sleep(0.025)

    try:
        async with (
            process("audit.provider:app", provider_port, 1, env, output / "provider-process.log"),
            httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{provider_port}/", trust_env=False
            ) as provider,
        ):
            await wait_ready(provider, "healthz", 200)
            async with (
                process(
                    "audit.api:app", api_port, profile.workers, env, output / "api-process.log"
                ),
                httpx.AsyncClient(
                    base_url=f"http://127.0.0.1:{api_port}/",
                    timeout=profile.deadline + 15,
                    limits=httpx.Limits(max_connections=128),
                    trust_env=False,
                ) as api,
            ):
                await wait_ready(api, "readyz", 503 if profile.redis_down else 200)
                # A single readiness answer can precede the second worker's warm-up.
                if profile.workers > 1:
                    await asyncio.sleep(2)
                watcher = asyncio.create_task(monitor()) if not profile.redis_down else None
                try:
                    rows = await burst(
                        api,
                        profile.requests,
                        zero_budget=profile.zero_request_budget,
                        generic_only=profile.faults or profile.rollover,
                    )
                    elapsed = (
                        max(row["end_ns"] for row in rows) - min(row["start_ns"] for row in rows)
                    ) / 1e9
                    if profile.rollover:
                        attempts = read_rows(provider_log)
                        if attempts:
                            boundary = max(row["received_ns"] for row in attempts) + WINDOW_NS
                            await asyncio.sleep(max(0, (boundary - time_ns()) / 1e9) + 0.15)
                        rows += await burst(api, 1, generic_only=True)
                    if profile.faults:
                        # The provider can finish a timed-out request after its HTTP client leaves.
                        await asyncio.sleep(1.4)
                finally:
                    if watcher is not None:
                        watcher.cancel()
                        await asyncio.gather(watcher, return_exceptions=True)
                if not profile.redis_down:
                    settled = await store.status()
    finally:
        await redis.aclose()
    attempts = read_rows(provider_log)
    expected = expected_ledger(attempts, args.input_price, args.output_price)
    errors = verify(profile, rows, attempts, expected, settled, peak_exposure)
    durations = sorted((row["end_ns"] - row["start_ns"]) / 1e6 for row in rows)
    status = Counter(row["status"] for row in rows)
    result = {
        "profile": asdict(profile),
        "namespace": namespace,
        "api_status": dict(status),
        "api_errors": dict(Counter(row["error"] for row in rows if "error" in row)),
        "initial_burst_requests_per_second": profile.requests / elapsed,
        "initial_burst_successes_per_second": sum(
            row["status"] == 200 for row in rows[: profile.requests]
        )
        / elapsed,
        "p50_ms": durations[math.ceil(0.50 * len(durations)) - 1],
        "p95_ms": durations[math.ceil(0.95 * len(durations)) - 1],
        "peak_api_concurrency": peak_overlap(rows, "start_ns", "end_ns"),
        "provider_peak_concurrency": peak_overlap(attempts, "received_ns", "finished_ns"),
        "provider_attempts": len(attempts),
        "provider_worker_attempts": dict(Counter(row["worker_pid"] for row in attempts)),
        "provider_faults": dict(Counter(row["fault"] for row in attempts if row["fault"])),
        "provider_input_tokens": sum(row["input_tokens"] for row in attempts),
        "provider_output_tokens": sum(row["output_tokens"] for row in attempts),
        "provider_rolling_peaks": rolling_peaks(attempts),
        "synthetic_expected_ledger": expected,
        "synthetic_redis_ledger": asdict(settled) if settled else None,
        "redis_samples": samples,
        "synthetic_peak_reserved_usd_sampled": peak_reserved,
        "synthetic_peak_exposure_usd_sampled": peak_exposure,
        "violations": errors,
    }
    write_json(output / "api.json", rows)
    write_json(output / "summary.json", result)
    return result


def write_json(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, indent=2, default=str, allow_nan=False) + "\n", encoding="utf-8"
    )


async def run(args: argparse.Namespace) -> bool:
    args.output.mkdir(parents=True)
    profiles = [profile for profile in PROFILES if not args.profile or profile.name in args.profile]
    results = []
    for profile in profiles:
        try:
            report = await run_profile(profile, args.output / profile.name, args)
        except (OSError, ValueError, TimeoutError, httpx.HTTPError) as exc:
            report = {
                "profile": asdict(profile),
                "violations": [f"audit runner error: {type(exc).__name__}"],
            }
        results.append(report)
        print(
            json.dumps(
                {
                    "profile": profile.name,
                    "statuses": report.get("api_status"),
                    "violations": report["violations"],
                }
            ),
            flush=True,
        )
    report = {
        "mode": "local_mock_synthetic_prices",
        "profiles": results,
        "fixture": {
            "latency_s": args.latency,
            "input_tokens": args.input_tokens,
            "output_tokens": args.output_tokens,
            "input_price_per_million_usd": args.input_price,
            "output_price_per_million_usd": args.output_price,
        },
    }
    write_json(args.output / "summary.json", report)
    return not any(result["violations"] for result in results)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--profile", action="append", choices=[profile.name for profile in PROFILES]
    )
    parser.add_argument("--latency", type=float, default=0.04)
    parser.add_argument("--input-tokens", type=int, default=200)
    parser.add_argument("--output-tokens", type=int, default=120)
    parser.add_argument("--input-price", type=Decimal, default=Decimal(1))
    parser.add_argument("--output-price", type=Decimal, default=Decimal(2))
    args = parser.parse_args()
    if (
        not 0 <= args.latency < 0.5
        or not 1 <= args.input_tokens <= 1024
        or not 1 <= args.output_tokens < 512
        or any(
            not price.is_finite() or price <= 0 for price in (args.input_price, args.output_price)
        )
    ):
        parser.error("Use finite positive prices and bounded synthetic token counts and latency")
    return 0 if asyncio.run(run(args)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
