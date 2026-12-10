# Local concurrency and reliability audit

The harness launches the normal API graph with real Redis, the published Qdrant
index and a loopback HTTP mock. It uses synthetic inference, token counts and
prices. Provider logs contain request and attempt IDs, model and stage names,
timestamps and token counts. They exclude prompts, evidence, and credentials.

Run from the repository root in PowerShell using the existing Compose project
and API image.

```powershell
docker compose --env-file .env.example -p nubra-task002 start redis qdrant
docker run --rm --pull never --network nubra-task002_default `
  -e PYTHONPATH=/app -e HF_HUB_OFFLINE=1 `
  -e REDIS_URL=redis://redis:6379/0 -e QDRANT_URL=http://qdrant:6333 `
  --mount "type=bind,source=${PWD}/planner,target=/app/planner,readonly" `
  --mount "type=bind,source=${PWD}/config,target=/app/config,readonly" `
  --mount "type=bind,source=${PWD}/audit,target=/app/audit,readonly" `
  --mount "type=bind,source=${PWD}/data/processed,target=/app/data/processed" `
  nubra-task002-api:latest python -m audit.run --output data/processed/task010-audit
```

Choose a new output directory for each run. Use repeated `--profile` arguments
to select individual checks. `python -m audit.run --help` lists the synthetic
latency, token and price settings. The RPM rollover profile waits for the real
60-second window to expire. The Redis-unavailable profile uses an unreachable
loopback address while other services remain available.

The top-level `summary.json` groups results by profile. Each profile saves
`api.json`, `provider.jsonl`, the process logs, and its own `summary.json`.
The harness independently derives confirmed and uncertain expenditure from
provider receipts and compares it with Redis. Peak reservation and exposure
are sampled. API burst throughput includes only the initial simultaneous
requests. All dollar figures use synthetic tariffs.

For the focused regression tests, point `TEST_REDIS_URL` at a local Redis
instance and run the following from the repository root.

```sh
python -m pytest tests/test_concurrency_audit.py tests/test_redis_budget.py tests/test_redis_rate.py tests/test_gateway.py tests/test_plan_api.py
ruff check audit tests/test_concurrency_audit.py
```
