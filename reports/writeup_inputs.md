# Write-up inputs

Selected live assignment responses: 3/3 schema-valid, with plan steps in 3/3. The earlier Flash-Lite run yielded 3/3 schema-valid responses, with plans in 2/3. [Example results](../examples/README.md)

Analyzer breaks the scenario into concerns and bounded search queries.
Qdrant retrieves local dense and sparse passages for each concern.
Amendment resolution scopes changes and keeps unresolved conflicts visible.
Planning proposes steps, prohibitions and questions tied to evidence.
Citation binding verifies supplied IDs, quotations and current authority.
The verifier checks claim support and probes gaps. One repair can fix rejected items.
Response assembly uses trusted document and physical-page metadata and reports usage.

Optimizer-lite evaluates a reference and stage substitutions, combines promising candidates and scores finalists. The submission selection reuses complete controlled runs, fixes the judge, separates prompt versions and excludes targeted partial runs.

| Combination | Cases | KP | GC | ST | Q | Hallucination | USD/answer | p50/p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Flash-Lite v1 | 22/22 | 0.560 | 0.218 | 0.530 | 0.493 | 0.097 | 0.008824 | 180281/244244 |
| Gemini 3.8 v1 | 22/22 | 0.922 | 0.680 | 0.545 | 0.8013 | 0.0154 | 0.017839 | 180061/244905 |
| flashlite-v2 | 22/22 | 0.605 | 0.360 | 0.629 | 0.567 | 0.107 | 0.011474 | 180209/450099 |
| gemini38-v2 (PARTIAL) | 0/22 | — | — | — | — | — | — | — |

Gemini 3.8 v1 was selected with **Q 0.8013**, **22/22 judged**, and `quality_bar_met: true`. Hallucination fell from **8.96% (6/67)** to **1.54% (1/65)** after verification and repair. The margin above 0.80 was **0.0013**. Prompts were tuned on these same 22 scenarios. Scenario-specific correctness was the weakest component at **ST 0.545**. [Final evaluation](final_results.md)

## Cost per answer

At list prices, Flash-Lite v1 averaged **$0.008824** per answer and Gemini 3.8 v1 averaged **$0.017839**, about **$0.009015 more**. Flash-Lite v1 was cheaper and scored Q 0.493. The 0.80 quality bar required switching to the stronger Gemini 3.8 planner. Estimates use recorded serving tokens, including repair, and exclude judging. Actual charges on the configured free routes were zero. [Optimizer results](optimize.csv)

S17 asked about documents, approval timing and the evidence threshold for a second static-IP change. v1 Flash-Lite presented the request mechanism as a plan step using doc_11 p41. The passage permits contacting the broker in extraordinary circumstances, while the saved citation does not establish an SLA, an evidence threshold, or approval. The fixed judge marked the final claim unsupported. v3 directs the planner to separate a request from approval and name missing process details. Rerun open question: What are the exact documents, approval SLA, and evidence threshold required by NSE for a second static IP change within the same calendar week? The supplied sources establish that clients may reach out to the broker in extraordinary cases, but the rules omit the specific required documents, the approval service level agreement, and the precise evidence threshold. The rerun also retained a separate step advising the client to contact the broker. The fixed judge recorded supported for the final cited claim(s) using key2. Fixed-judge Q: 0.9. This is a PARTIAL targeted rerun. v2 S10 Q: 0.5; v2 S11 Q: 0.6.

## Live load audit

Both 25-request bursts ran on the Flash-Lite route at its configured **1 RPM**. The selected Gemini 3.8 free planner has a separate **5 RPM** limit. [Model registry](../config/models.yaml)

| Live burst | Successful | HTTP 429 | HTTP 504 | P50 | P95 |
|---|---:|---:|---:|---:|---:|
| Before the queue cap | 0/25 | 0 | 25 | 601.89s | 601.95s |
| After the 60s queue cap | 1/25 | 24 | 0 | 60.19s | 60.25s |

All 24 rate-limit responses included `Retry-After`. The queue cap shortened time to rejection. The 25-way live completion requirement remains unmet. The first run reconciled 33,298 known tokens and $0.00 in confirmed charges. The retest also reconciled known tokens, recorded no gateway retries, and ended with a $0.00 reserved balance. [Original audit](live_load.json) · [Retest audit](live_load_retest.json)

Prompts and fixes were tuned on these same 22 cases. The holdout stayed sealed. Groq GPT-OSS 120B was fixed for judging; key labels and token counts are in final_results.md.

## Live Scenario 1 after the planner retry update

On December 13, 2026, the one-worker `nubra-retries-final` Compose stack started with fresh Redis and Qdrant volumes and reached readiness with HTTP 200. The request deadline was 600 seconds, with a 120-second Gemini 3.8 attempt limit.

| Run | API status | Analyzer | Planner | Verifier | Repair | End-to-end |
| --- | --- | --- | --- | --- | --- | ---: |
| Clean-stack request | 502 | Gemini 3.5 Flash-Lite | Gemini 3.8 Flash | Gemini 3.5 Flash-Lite | Gemini 3.8 Flash, upstream 503 | 69.68s |
| Recheck on the same stack | 200 | Gemini 3.5 Flash-Lite | Gemini 3.5 Flash-Lite fallback | Gemini 3.5 Flash-Lite | Gemini 3.5 Flash-Lite, invalid repair output | 204.82s |

The initial analyzer, planner and verifier each received upstream HTTP 200. Request-wide attempt 2 was logged as planner attempt 1. The repair call returned upstream HTTP 503 with the sanitized class `unavailable` after 6.87 seconds. The API named `repair` and `provider_error` in its 502 response. This confirms a provider-side failure on this request. The upstream cause of the older 502 is still unknown. [Earlier diagnosis](live_fallback.md)

On the recheck, Gemini 3.8 returned upstream HTTP 429 with class `resource_exhausted` on planner attempt 1. The gateway classified the response as a daily quota rejection and switched to Flash-Lite without retrying Gemini 3.8. Flash-Lite returned upstream HTTP 200 on planner attempt 2.

The schema-valid recheck response reported Flash-Lite for all four stages in `usage.models`. It returned zero plan steps and recorded 27,768 input tokens and 1,971 output tokens. The repair attempt returned HTTP 200 from the provider and failed schema validation. The HTTP 200 demonstrates live fallback and describes one smoke response. The measured Q 0.8013 is from the fixed Gemini 3.8 evaluation.

## 25-parallel live test, Flash-Lite pipeline

On December 13, 2026, a fresh two-worker Compose stack reached HTTP 200 on `/readyz`. An absent `MODEL_SELECTED_PATH` selected `config/pipeline.yaml` with Gemini 3.5 Flash-Lite for analyzer, planner, verifier, and repair. The stack used 14 RPM, 240,000 TPM, a 500-second rate-queue allowance, and a 600-second request deadline. The selected Gemini 3.8 configuration was outside this run.

`python scripts/load_test.py http://127.0.0.1:18031 25 reports/live_load_25.json` sent one simultaneous burst at 09:42:55 IST. Latencies cover all 25 requests.

| HTTP 200 | HTTP 429 | HTTP 504 | P50 | P95 | Wall clock | Responses with plan steps |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 25/25 | 0 | 0 | 245.47s | 368.28s | 372.0s | 20/25 |

Five of the 25 HTTP 200 responses had no plan steps. The 14 RPM pacing and attempt timings indicate that rate-limit queueing accounted for most of the latency. Gateway attempts totaled 194.10s across 5,461.52s of cumulative request latency. The run measures HTTP completion for the Flash-Lite-only pipeline. The selected Gemini 3.8 pipeline and answer quality were outside the test.

All 25 request IDs and statuses matched the API logs. Both workers handled gateway attempts. All 85 provider attempts returned HTTP 200, comprising 25 analyzer, 25 planner, 30 verifier, and five repair attempts. There were zero retries and zero model fallbacks. Gateway logs and `GET /v1/usage` both recorded 487,425 input tokens and 32,197 output tokens. Redis reserved, confirmed, and uncertain spend were each $0.00 at the end of the run. [Per-request results and ledger reconciliation](live_load_25.json)
