# Company acceptance checklist

1. **NOT MET · Three real API answers.** Live assignment responses: 0/3 schema-valid; 0 include a plan. [Evidence](../examples/README.md)
2. **NOT MET · Correct, complete cited answers.** Selection: flashlite. Measured Q: 0.493. All gates met: False. Saved v1 Flash-Lite retained the core prohibition in S10 (Q 0.500) and S11 (Q 0.600). The judge attributed a missed obligation in each to the planner. S22 had a generic reason. The regression test reproduces the separate bug where an unsupported alternative discarded a supported prohibition. v2 preserves the cited prohibition and reports the unresolved alternative and specific reasons. v2 S10 Q: pending; v2 S11 Q: pending. [Evidence](final_results.md)
3. **NOT MET · Real optimizer and Q ≥ 0.80.** Selection: flashlite. Measured Q: 0.493. All gates met: False. [Evidence](optimize.csv)
4. **DONE · Metrics for the served configuration.** Selection: flashlite. Measured Q: 0.493. All gates met: False. [Evidence](final_results.md)
5. **NOT MET · One-command live startup in a clean checkout.** Clean checkout verification pending. [Evidence](../README.md)
6. **DONE · Real search table and before/after cost.** List-price cost per answer: $0.008824 for v1 Flash-Lite to $0.008824 for flashlite. Provider tariffs and recorded input/output tokens (including repair) determine this estimate. Actual configured free-route fees were zero. [Evidence](writeup_inputs.md)
7. **NOT MET · Pipeline rationale, real wrong answer and live load audit.** The live 25-request run has no saved measurement yet. Historical independent mock audit: 25/25, p95 7.55s; Redis outage: 12 HTTP 503 and zero provider receipts. [Evidence](writeup_inputs.md)
