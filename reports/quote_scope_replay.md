# Stage 2B-lite paired replay

The original sparse-12 query results were replayed from the frozen Stage 1 candidate capture. The same 12-chunk allocator ran in both arms. Qdrant served amendment and conflict pages over the restored index. Timing excludes candidate-query embedding and retrieval; it includes selection and amendment/conflict expansion. No model calls ran.

| Arm | Strict gold_v1 | Gold_v1 anchors with quote scope | Gold_v2 | Evidence tokens p95 | Latency p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| baseline | 54.25% | 54.25% | 54.93% | 5,391 | 286.7 ms |
| confirmed | 54.25% | 57.31% | 57.31% | 5,392 | 276.6 ms |

Newly credited original slots · 3. Lost original slots · 0. Gold support slots added · 17 across six B alternatives.
Confirmed c01 authority completeness · 10/10 triggered cases carried both quote spans.

Frozen gold_v1 SHA-256 `4f07fdc789e0c4d16474291a47f218d51be1dd832fa839dc98ac5794909dca74`. Local gold_v2 SHA-256 `85f3cce8402b4bb54b9e2eaa4c7d6d5a4ea91c756a03117732708e5b33d1f8a4`. Six B alternatives require more evidence, zero require less, and 17 A decisions retain their original gold. Gold_v1 already treats personal mock participation as settled in S01.k07, S08.k01 and S08.k02. It contains no expected mock-session open question.

Only confirmed c01 quote scope was active. Pending c02–c05/a09 proposals keep the current conservative behavior. Coverage reports measure available evidence, not end-to-end legal correctness.

The frozen [R1 diagnostic](diag_r1.md) remains applicable. All 11 absent-anchor slots retain the same per-leg ranks and causes: six depth, three vocabulary, two other, and zero OCR or boundary. The report proposes targeted depth and vocabulary follow-ups. Retrieval was unchanged.

## Slot changes

- Gained · S01 · S01.k04 · doc_11 p45
- Gained · S12 · S12.k01 · doc_01 p2
- Gained · S14 · S14.k01 · doc_11 p45

## Verification

197 regression tests passed with Redis. Ruff lint and formatting and the Git whitespace check passed.

- The actual doc 11 p42 and doc 03 p3 quotations retained both conflicting readings. The unresolved-response test names both source documents and quotes both readings.
- Doc 11 p42 daily logout was current under c01 alone and remained ambiguous in the combined c01/c05 view. Doc 03 p3 used trusted OCR and retained its negation.
- Doc 13 p21 stayed blocked as current under a07. The unresolved-scope target retained the doc 14 p21 companion.
- The reviewed c02 policy retained doc 12 precedence for client-end static IP and kept the mixed-development classification question open. This was a policy and source check, with no live model inference.
