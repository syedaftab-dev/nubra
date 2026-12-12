# ST diagnosis from saved judgments

Counts are failures / applicable checks. Section-scoped exclusions go to the judge under the existing scorer. Missing judgments are excluded.

| ST check | Flash-Lite | Gemini 3.8 (partial) |
|---|---:|---:|
| not_allowed expectation | 11/22 | 8/9 |
| open_questions expectation | 14/22 | 8/9 |
| judge scenario_correct | 8/22 | 2/9 |
| must_rely_on | 2/7 | 0/3 |
| must_not_cite | 0/0 | 0/0 |

Largest failure type: **open_questions expectation** (22 failures across these scored cases).

- gemini38 S01: 3 plan, 2 not_allowed, 2 open_question. Saved ST 0.250 and KP 0.286. An unexpected open question was present.
- flashlite S01: 1 plan, 1 not_allowed, 1 open_question. Saved ST 0.250 and KP 0.143. An unexpected open question was present.
- flashlite S02: 1 plan, 1 not_allowed, 1 open_question. Saved ST 0.000 and KP 0.000. An unexpected open question was present.

The stored judge provides a Boolean for scenario correctness without a narrative explanation. The counts reproduce each saved ST score.
