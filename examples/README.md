# Assignment examples

These are the original assignment scenarios run against the live selected retrieval pipeline with an as-of date of December 9, 2026. Gemini 3.8 Flash v1 planned, Gemini Flash-Lite analyzed and verified, and the API returned usage with each response.

The isolated example server used the evaluation's 360-second provider timeout and disabled automatic gateway retries. The first attempt with the standard API's 20-second provider timeout returned HTTP 504 for Scenario 1. Scenario 3 used a 30-second Qdrant client timeout after the standard two-second limit returned HTTP 503 before planning. Its repair attempt produced invalid output, and the API returned the supported portions of the verified draft.

| Scenario | Response | Plan steps | Prohibitions | Open questions | Input tokens | Output tokens | Latency |
|---|---|---:|---:|---:|---:|---:|---:|
| [Scenario 1](scenario1.json) | Live selected | 4 | 3 | 2 | 23,936 | 3,260 | 64.78s |
| [Scenario 2](scenario2.json) | Live selected | 2 | 2 | 2 | 19,904 | 2,226 | 125.81s |
| [Scenario 3](scenario3.json) | Live selected | 2 | 2 | 2 | 29,585 | 2,967 | 166.37s |

**3/3** selected responses passed schema validation. **3/3** include a plan.

The response JSON includes the API results and recorded usage. Actual charges on the free routes were zero.

To submit the original scenarios against a running live API, use `python -m scripts.live_submission_examples --output path/to/new-results`.
