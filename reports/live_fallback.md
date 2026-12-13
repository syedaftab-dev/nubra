# Selected planner failure and fallback check

The original API request returned HTTP 502. The analyzer logged success as request-wide attempt 1. The planner was logged as attempts 2 and 3, with unknown tokens and durations of 20.01s and 6.47s. The old logs omitted upstream status and error class, so the original 502's upstream code and error body are unavailable.

The current request deadline is 600 seconds and the current Gemini 3.8 attempt timeout is 120 seconds. The two original durations do not establish a timeout or an upstream HTTP 503 or 429. The older reproduction below captured timeouts under the then-effective 20-second limit and is a separate observation.

Assignment Scenario 1 was replayed against the unmodified API runtime inside the Compose API container. The replay returned HTTP 504 and showed the following planner outcomes.

| Request attempt | Planner attempt | HTTP from provider | Error body class | Failure | Duration |
| --- | ---: | --- | --- | --- | ---: |
| 2 | 1 | None received | None received | Local attempt timeout canceled the HTTP call | 20.06s |
| 3 | 2 | None received | None received | Local attempt timeout canceled the HTTP call | 20.11s |

`GEMINI_API_KEY_2` was present inside the container. Redis recorded 2 of 20 local daily dispatches before the replay and 4 of 20 afterward. The replay received no upstream quota rejection. These counts cover this Redis namespace, so they do not measure all provider-side project usage.

The selected Gemini 3.8 model now has a 120-second attempt limit, bounded by the request deadline. Live planner fallback uses Gemini Flash-Lite. Analyzer and verifier can fall back in the other direction. The measured quality remains the fixed-model result, and evaluation still disables fallback.

## Verification

All 304 tests passed, including the real Redis integration tests. The HTTP transport tests exercised planner fallback after 429, 503, and timeout, and checked the responding model in `usage.models`. Ruff passed.

After recovering Docker Desktop, `docker compose -p nubra-fallback-final up -d --build` started a one-worker stack with fresh Redis and Qdrant volumes. Readiness returned HTTP 200. The single live Scenario 1 request returned HTTP 200 in 63.44s with three plan steps, 21,429 input tokens, and 3,635 output tokens.

The API reported `gemini-3.8-flash` for the planner and `gemini-3.5-flash-lite` for the analyzer and verifier. All three provider attempts returned HTTP 200. The primary planner answered on its first attempt in 43.75s, so fallback was not used and the key's provider quota was available for this request.
