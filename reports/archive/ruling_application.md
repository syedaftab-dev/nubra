# Stage 2B-lite ruling application

The refreshed sheets mark all 34 rows human_checked=yes. Reviewer, date and human_checked cells were preserved. The anchor proposals were written before gold_v2 was regenerated. New resolver scopes remain proposals pending confirmation of scope_anchors.md. Only c01 wording explicitly confirmed in the preceding request remains active.

| Decision | Reviewed rows | Applied result |
| --- | ---: | --- |
| A | 17 | 1 credited through existing c01 quote scope; 16 await scope confirmation or source/context eligibility |
| B | 6 | Six alternative support sets strengthened, adding 17 page slots across three key points |
| R4 clause_only | 2 | Zero activated; both describe the same pending a09 p41 clause boundary |
| R4 scope not applicable | 9 | Scope edits skipped as the reviewer requested |
| Unreviewed or incomplete rows | 0 | None skipped |

All A rulings preserve their gold text and anchors. Six B changes raise required coverage and zero lower it. Gold_v1 is untouched. Gold_v2 already has the same SHA-256 as the preceding B-application snapshot because the support requirements did not change. The audit sample now reflects the current reviewer text.

Gold_v1 SHA-256 ? 4f07fdc789e0c4d16474291a47f218d51be1dd832fa839dc98ac5794909dca74

Gold_v2 SHA-256 ? 85f3cce8402b4bb54b9e2eaa4c7d6d5a4ea91c756a03117732708e5b33d1f8a4

## Paired measurements

The existing replay remains valid for these inputs: the candidate capture, resolver configuration, scope anchors and derived gold_v2 hash are identical to those measured in the preceding run. [Paired replay](quote_scope_replay.md) records strict gold_v1 at 54.25% in both arms and gold_v2 at 54.93% baseline versus 57.31% with confirmed c01 scope. Three original anchor slots gained credit and none lost it. Evidence tokens p95 was 5,392 and c01 completeness was 10/10 triggered cases. Timing measured selection and amendment expansion, excluding candidate query work.

| Scenario | Baseline gold_v2 | Confirmed gold_v2 | Delta |
| --- | ---: | ---: | ---: |
| S01 | 28.57% | 28.57% | +0.00 pp |
| S02 | 50.00% | 50.00% | +0.00 pp |
| S03 | 33.33% | 33.33% | +0.00 pp |
| S04 | 0.00% | 0.00% | +0.00 pp |
| S05 | 100.00% | 100.00% | +0.00 pp |
| S06 | 0.00% | 0.00% | +0.00 pp |
| S07 | 100.00% | 100.00% | +0.00 pp |
| S08 | 0.00% | 0.00% | +0.00 pp |
| S09 | 66.67% | 66.67% | +0.00 pp |
| S10 | 0.00% | 0.00% | +0.00 pp |
| S11 | 0.00% | 0.00% | +0.00 pp |
| S12 | 0.00% | 50.00% | +50.00 pp |
| S13 | 100.00% | 100.00% | +0.00 pp |
| S14 | 100.00% | 100.00% | +0.00 pp |
| S15 | 50.00% | 50.00% | +0.00 pp |
| S16 | 75.00% | 75.00% | +0.00 pp |
| S17 | 50.00% | 50.00% | +0.00 pp |
| S18 | 100.00% | 100.00% | +0.00 pp |
| S19 | 100.00% | 100.00% | +0.00 pp |
| S20 | 100.00% | 100.00% | +0.00 pp |
| S21 | 100.00% | 100.00% | +0.00 pp |
| S22 | unscored | unscored | ? |

## Deferred work

Confirmation is required for c02-c05 and a09 before the remaining A rulings or clause_only boundaries alter resolver behavior. The nine R4 source/conflict-only rows explicitly request no amendment-scope edit. The pending a09 proposal is limited to p41; its p46/p52 targets retain conservative handling. The static-IP classification policy and unresolved registration wording retain their prior guards.

R1 ranks and causes remain in [diag_r1.md](diag_r1.md): six depth, three vocabulary and two other. The corpus safety checks and prior 197-test regression result remain valid because this follow-up changes only the offline audit script and reports. No serving function changed in this follow-up.
