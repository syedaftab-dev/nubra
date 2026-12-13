# Gemini 3.8 full-context evaluation — partial run, 0/22 completed

December 11, 2026. Configuration and runner were committed and pushed as `def5104` **before** inference. The planner output cap is 32,768 tokens and `reasoning_effort` remains high. The registry's configured input/output tariff is zero; required monetary reservation was **$0.000000**, so the existing **$0.25** per-request cap did not block this attempt. Paid billing was not enabled.

## Actual execution

Exactly one new Gemini 3.8 call was dispatched, for **S01**. It returned **HTTP 503 UNAVAILABLE**, with the provider message that the model was experiencing high demand. No generated answer or token-usage object was returned. The call was **not retried**. The saved started marker prevents automatic repetition. S02–S22 were not attempted because S01 did not produce a valid answer and complete verification/judging.

This was not a daily-quota error, truncated answer or schema failure. It was a provider availability failure before S01 could satisfy the explicit condition for proceeding. No claim is made that a 22-case evaluation completed.

| Requested metric | Actual result |
| --- | --- |
| Completed and judged | **0 / 22** |
| Attempted | **1 / 22**, S01 |
| Valid generated answer | None |
| Verifier / judge calls | **0 / 0** |
| Q / KP / GC / ST | **UNAVAILABLE**; no completed cases to score |
| Hallucination before / after repair | **UNAVAILABLE / UNAVAILABLE**; no affirmative-claim denominator, repair disabled |
| Actual input/output/total tokens | **Not reported by provider**; one unknown-usage attempt |
| Conservative reserved input/output | 696,337 / 32,768; these are estimates, not actual usage |
| Failed provider-attempt latency | **4,095.120 ms** |
| Failed case elapsed time | **7,640.693 ms** |
| Successful-answer p50 / p95 | **UNAVAILABLE / UNAVAILABLE** |
| Configured confirmed/uncertain monetary amounts | Zero at zero configured tariff; actual invoice not independently measured |

## Saved results

All source-derived artifacts remain local under `data/processed/full-context/`:

- `run-32768/S01-result.json`: error, elapsed time and complete attempt-accounting record.
- `run-32768/summary.json`: explicit partial status, unavailable scores, provider error, usage uncertainty and every unfinished scenario's ID/text.
- `calls/ce484e2ca54266c9fc699231d448c1cea87713121214194600140db2bf60d39f.wire.json`: actual HTTP 503 body.
- `calls/5c4d6c97f71b614c2656ce20c63c03319fc9f762454736b5edb3a2becfd0b2b4.started`: retained no-repeat marker for this attempt.

The report writer initially assumed the JSON error body was an object; Google returned an array containing an error object. The actual failed-case result had already been saved. The parser was fixed and the summary regenerated **offline**, without rerunning inference. Two regressions cover array-shaped and non-JSON errors; all nine focused full-context tests passed. Before the live run, the full suite passed **228 tests**, with Ruff passing.

## Unfinished questions

**S01** failed with provider HTTP 503. **S02, S03, S04, S05, S06, S07, S08, S09, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22** were not attempted. All 22 remain unfinished. The machine-readable summary includes their actual scenario text rather than invented titles.

No further 3.8 calls were made after this failure. A new S01 dispatch requires explicit authorization; increasing the output cap solved no provider-availability issue in this attempt.
