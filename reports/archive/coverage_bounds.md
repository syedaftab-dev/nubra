# Sparse-12 authority sensitivity bounds

**Non-promotable sensitivity analysis.** Frozen gold_v1 weights, support sets, scenario denominator, 12-chunk retrieval and amendment-expanded evidence stay fixed. The bounds change only the offline credit assumptions below. Each scenario uses its weighted key-point coverage, and the report averages the 21 gold-bearing cases. S22 has no coverage denominator.

| Bound | Weighted coverage |
| --- | ---: |
| Lower · all rulings keep existing strict credit | **54.25%** |
| Fixed-context ceiling · credit all R8/R4 slots with their listed anchor actually in expanded context | **89.40%** |
| Requested unconditional upper · credit every R8/R4 slot, including absent anchors | **90.87%** |

The 75% target is mathematically reachable in this sensitivity analysis, even when hypothetical credit is limited to anchors already present. The upper bounds do not establish that a defensible set of human rulings will reach it. An anchor in context may still have a rejected quote, disputed role or unresolved companion requirement.

| Scenario | Strict lower | Context-present ceiling | All flagged slots upper |
| --- | ---: | ---: | ---: |
| S01 | 14.29% | 85.71% | 100.00% |
| S02 | 50.00% | 50.00% | 66.67% |
| S03 | 33.33% | 100.00% | 100.00% |
| S04 | 0.00% | 50.00% | 50.00% |
| S05 | 100.00% | 100.00% | 100.00% |
| S06 | 0.00% | 100.00% | 100.00% |
| S07 | 100.00% | 100.00% | 100.00% |
| S08 | 0.00% | 100.00% | 100.00% |
| S09 | 66.67% | 66.67% | 66.67% |
| S10 | 0.00% | 100.00% | 100.00% |
| S11 | 0.00% | 100.00% | 100.00% |
| S12 | 0.00% | 50.00% | 50.00% |
| S13 | 100.00% | 100.00% | 100.00% |
| S14 | 100.00% | 100.00% | 100.00% |
| S15 | 50.00% | 100.00% | 100.00% |
| S16 | 75.00% | 75.00% | 75.00% |
| S17 | 50.00% | 100.00% | 100.00% |
| S18 | 100.00% | 100.00% | 100.00% |
| S19 | 100.00% | 100.00% | 100.00% |
| S20 | 100.00% | 100.00% | 100.00% |
| S21 | 100.00% | 100.00% | 100.00% |

## Local corpus safety checks

- Doc 13 p21 / a07 call-recording text rejected for a current-rule citation.
- Doc 03 p3 retained the rendered OCR negative wording.
- Doc 11 p42 / c01 paired with Doc 03 p3 still produces an unsettled finding with two anchored quotes.
- The possible-scope a07 target stayed blocked for current citation and resolution supplied its Doc 14 p21 companion.

## Reproduce in the prepared local workspace

The packets use the earlier retrieval lab, Stage 1 trace and captured pool, frozen optimization JSONL, bootstrap artifact and OCR journal. Run `python -m scripts.authority_review_queries` in the existing API image with network disabled and those local query inputs mounted. Then run `.venv/Scripts/python.exe -m scripts.authority_review` from the workspace root. That command regenerates the PNG crops in ignored local storage and preserves filled ruling sheets. The crops and original files stay local.
