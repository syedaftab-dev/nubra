# Troubleshooting

| Symptom | What to check |
| --- | --- |
| `503 planning_disabled` | `PLAN_MODE` is still `disabled`. Set it to `mock` or an approved `live` mode, then recreate the API. |
| Authentication error / model unavailable | Confirm the environment variable named by `api_key_env` exists in `.env`, is valid for that provider, and the `MODEL_REGISTRY_PATH` / pipeline stage IDs match. Never paste the key into a report. |
| `429 rate_limited` | Wait for `Retry-After`. The body identifies the stage and distinguishes quota from other rate limits. Docker Compose sets `MAX_RATE_QUEUE_WAIT_S` to 500 seconds per admission by default, within the overall request deadline. Check the applicable model and account limits. |
| `502 provider_error` or `504 timeout` | The body identifies the stage and cause. Each completed attempt is logged before retry or fallback, with the stage-local attempt number, upstream HTTP status when available, and a sanitized error class. The selected Gemini 3.8 planner allows up to 120 seconds per attempt and two retries with backoff. The gateway respects `Retry-After` and can switch routes immediately when a rate-limit wait exceeds its queue allowance. |
| `402 budget_exceeded` | Check `GET /v1/usage`, `MAX_COST_PER_REQUEST_USD`, `TOTAL_BUDGET_USD`, and configured token prices. Do not reset the Redis ledger to bypass a spend limit. |
| `503` readiness/dependency error | Run `docker compose ps` and `docker compose logs --tail=100 api redis qdrant ingest`. Check that Redis and Qdrant are running, ingestion completed, and the required index and local model cache exist. |
| Optimizer `quota_deferred` | Check the stage, model and reset time in optimizer progress. Retry the same command after the reset to reuse completed work and the existing Redis budget. |
| Optimizer has no feasible reference | Check registry credentials, shared quota groups and per-stage output caps. A reference needs all 22 cases and includes the fixed judge's calls. The optimizer reports budget infeasibility and completed quality failures separately. |

A cold start can take longer than the measured 63.27-second startup if Docker needs to download or build layers. Inspect the `ingest` logs to see whether the provided artifact was restored or the index is being built from the local corpus. [Startup measurements](../reports/fast_start.md)
