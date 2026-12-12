# Write-up inputs

Live assignment responses: 0/3 schema-valid; 0 include a plan.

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
| gemini38 | 9/22 | 0.847 | 0.569 | 0.380 | 0.698 | 0.000 | 0.020511 | 179189/294280 |
| flashlite-v2 | 0/22 | — | — | — | — | — | — | — |
| gemini38-v2 | 0/22 | — | — | — | — | — | — | — |

Selection: flashlite. Measured Q: 0.493. All gates met: False.
List-price cost per answer: $0.008824 for v1 Flash-Lite to $0.008824 for flashlite. Provider tariffs and recorded input/output tokens (including repair) determine this estimate. Actual configured free-route fees were zero.

Saved v1 Flash-Lite retained the core prohibition in S10 (Q 0.500) and S11 (Q 0.600). The judge attributed a missed obligation in each to the planner. S22 had a generic reason. The regression test reproduces the separate bug where an unsupported alternative discarded a supported prohibition. v2 preserves the cited prohibition and reports the unresolved alternative and specific reasons. v2 S10 Q: pending; v2 S11 Q: pending. A separate real error survived in v1 Flash-Lite S17: it advised requesting a static-IP update for extenuating circumstances, citing doc_11 p41. The fixed judge judged that claim unsupported. v2 S17 Q: pending.

The live 25-request run has no saved measurement yet. Historical independent mock audit: 25/25, p95 7.55s; Redis outage: 12 HTTP 503 and zero provider receipts.

Prompts and fixes were tuned on these same 22 cases. The holdout stayed sealed. Groq GPT-OSS 120B was fixed for judging; key labels and token counts are in final_results.md.
