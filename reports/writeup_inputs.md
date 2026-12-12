# Write-up inputs

Live assignment responses: 3/3 schema-valid; 2 include a plan.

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
| flashlite | 22/22 | 0.560 | 0.218 | 0.530 | 0.493 | 0.097 | 0.008824 | 180281/244244 |
| gemini38 | 22/22 | 0.922 | 0.680 | 0.545 | 0.801 | 0.015 | 0.017839 | 180061/244905 |
| flashlite-v2 | 22/22 | 0.605 | 0.360 | 0.629 | 0.567 | 0.107 | 0.011474 | 180209/450099 |
| gemini38-v2 (PARTIAL) | 0/22 | — | — | — | — | — | — | — |

Selection: gemini38. Measured Q: 0.801. All gates met: True.
List-price cost per answer: $0.008824 for v1 Flash-Lite to $0.017839 for gemini38. Provider tariffs and recorded input/output tokens (including repair) determine this estimate. Actual configured free-route fees were zero.

S17 asked about documents, approval timing and the evidence threshold for a second static-IP change. v1 Flash-Lite presented the request mechanism as a plan step using doc_11 p41. The passage permits contacting the broker in extraordinary circumstances, while the saved citation does not establish an SLA, an evidence threshold, or approval. The fixed judge marked the final claim unsupported. v3 directs the planner to separate a request from approval and name missing process details. Rerun open question: What are the exact documents, approval SLA, and evidence threshold required by NSE for a second static IP change within the same calendar week? The supplied sources establish that clients may reach out to the broker in extraordinary cases, but the rules omit the specific required documents, the approval service level agreement, and the precise evidence threshold. The rerun also retained a separate step advising the client to contact the broker. The fixed judge recorded supported for the final cited claim(s) using key2. Fixed-judge Q: 0.9. This is a PARTIAL targeted rerun. v2 S10 Q: 0.5; v2 S11 Q: 0.6.

25 parallel live API calls: 0/25 successful (0%); statuses {'504': 25}; p50/p95 601.89/601.95s; ledger token delta 33,298. Gateway log: 11 attempts, 0 failed attempts followed by retries, 0 stage model switches. Reported tokens were 28,926 input and 4,372 output. Confirmed free-route spend was USD 0.00. All 25 reached the 600-second deadline while sharing the configured one-request-per-minute Flash-Lite allowance. Even three model calls each require at least 75 admissions. The measured live configuration failed the 25-way completion requirement. After the 60-second per-attempt queue cap, the same live route returned 1/25 successful, 24 HTTP 429 and 0 HTTP 504. P50/p95 60.19/60.25s. Retry-After present on 24/24 HTTP 429 responses. Gateway retries: 0. Known tokens reconcile: True. Reserved balance afterward: USD 0.00.

Prompts and fixes were tuned on these same 22 cases. The holdout stayed sealed. Groq GPT-OSS 120B was fixed for judging; key labels and token counts are in final_results.md.
