# Troubleshooting

| Symptom | What to check |
| --- | --- |
| `503 planning_disabled` | `PLAN_MODE` is still `disabled`. Set it to `mock` or an approved `live` mode, then recreate the API. |
| Authentication error / model unavailable | Confirm the environment variable named by `api_key_env` exists in `.env`, is valid for that provider, and the `MODEL_REGISTRY_PATH` / pipeline stage IDs match. Never paste the key into a report. |
| `429 rate_limited` | Wait for `Retry-After` when present. `MAX_RATE_QUEUE_WAIT_S` defaults to 60 seconds per admission. If the predicted wait exceeds the remaining allowance, the API returns 429 before dispatch. Check your provider quota and registry limits. |
| `504 timeout` | The standard retrieval gateway allows 20 seconds per provider attempt. Increasing `REQUEST_DEADLINE_S` raises the total request deadline only. The [saved live examples](../examples/README.md) describe the longer timeout used for their isolated run. |
| `402 budget_exceeded` | Check `GET /v1/usage`, `MAX_COST_PER_REQUEST_USD`, `TOTAL_BUDGET_USD`, and configured token prices. Do not reset the Redis ledger to bypass a spend limit. |
| `503` readiness/dependency error | Run `docker compose ps` and `docker compose logs --tail=100 api redis qdrant ingest`. Check that Redis and Qdrant are running, ingestion completed, and the required index and local model cache exist. |

A cold start can take longer than the measured 63.27-second startup if Docker needs to download or build layers. Inspect the `ingest` logs to see whether the provided artifact was restored or the index is being built from the local corpus. [Startup measurements](../reports/fast_start.md)
