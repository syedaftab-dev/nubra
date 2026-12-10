"""Local HTTP provider that records attempts independently of the gateway."""

import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from time import time_ns
from uuid import uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from planner.mock_models import mock_completion, mock_wire

app = FastAPI()
attempts: Counter[tuple[str, str, str]] = Counter()


@app.get("/healthz")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def complete(request: Request) -> JSONResponse:
    received_ns = time_ns()
    body = await request.json()
    model = body["model"]
    request_id = request.headers["x-audit-request"]
    stage = request.headers["x-audit-stage"]
    key = request_id, stage, model
    attempts[key] += 1
    first = attempts[key] == 1
    fault = None
    if os.environ.get("AUDIT_FAULTS") == "1" and model == "audit-primary":
        if stage == "analyzer" and first:
            fault = "429"
        elif stage == "planner":
            fault = "500"
        elif stage == "verifier" and first:
            fault = "timeout"
    latency = float(os.environ["AUDIT_LATENCY"])
    delay = max(latency, 1.3) if fault == "timeout" else latency
    inputs = 0 if fault == "429" else int(os.environ["AUDIT_INPUT_TOKENS"])
    outputs = 0 if fault == "429" else int(os.environ["AUDIT_OUTPUT_TOKENS"])
    record = {
        "provider_attempt_id": uuid4().hex,
        "request_id": request_id,
        "stage": stage,
        "worker_pid": int(request.headers["x-audit-worker"]),
        "received_ns": received_ns,
        "model": model,
        "fault": fault,
        "input_tokens": inputs,
        "output_tokens": outputs,
        "wire_bytes": len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()),
        "output_cap": body["max_tokens"],
    }
    await asyncio.sleep(delay)
    headers = {"X-Provider-Attempt-ID": record["provider_attempt_id"]}
    status = 200
    if fault in {"429", "500"}:
        status = int(fault)
        payload = {"error": {"message": "Injected local provider failure"}}
        if status == 429:
            headers["Retry-After"] = "0.12"
    else:
        wire = httpx.Request("POST", str(request.url), json=body)
        mocked = mock_wire(wire, mock_completion)
        payload = mocked.json()
        status = mocked.status_code
        if status == 200:
            payload["usage"] = {"prompt_tokens": inputs, "completion_tokens": outputs}
    record.update(status=status, finished_ns=time_ns())
    with Path(os.environ["AUDIT_PROVIDER_LOG"]).open("a", encoding="utf-8") as log:
        log.write(json.dumps(record, separators=(",", ":")) + "\n")
    return JSONResponse(payload, status_code=status, headers=headers)
