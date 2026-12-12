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
| gemini38 (PARTIAL) | 9/22 | 0.847 | 0.569 | 0.380 | 0.698 | 0.000 | 0.020511 | 179189/294280 |
| flashlite-v2 (PARTIAL) | 0/22 | — | — | — | — | — | — | — |
| gemini38-v2 (PARTIAL) | 0/22 | — | — | — | — | — | — | — |

Selection: flashlite. Measured Q: 0.493. All gates met: False.
List-price cost per answer: $0.008824 for v1 Flash-Lite to $0.008824 for flashlite. Provider tariffs and recorded input/output tokens (including repair) determine this estimate. Actual configured free-route fees were zero.

S17 asked about documents, approval timing and the evidence threshold for a second static-IP change. v1 Flash-Lite presented the request mechanism as a plan step using doc_11 p41. The passage permits contacting the broker in extraordinary circumstances, while the saved citation does not establish an SLA, an evidence threshold, or approval. The fixed judge marked the final claim unsupported. v3 directs the planner to separate a request from approval and name missing process details. Rerun status: pending. Fixed-judge Q: pending. This is a PARTIAL targeted rerun. v2 S10 Q: pending; v2 S11 Q: pending.

The live 25-request run has no saved measurement yet.

Prompts and fixes were tuned on these same 22 cases. The holdout stayed sealed. Groq GPT-OSS 120B was fixed for judging; key labels and token counts are in final_results.md.
