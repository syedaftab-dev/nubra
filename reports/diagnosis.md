# Flash-Lite diagnosis (backup run at 3fd3638)

Final answers are summarized below. The original answers, quotes and judge objects are in `data/processed/full-context/run-flash-lite-obligations/`.

| Case | Final answer and judge mapping | First loss |
|---|---|---|
| S01 | Secure client keys and IP allowlisting, duplicate open-API prohibition, and a testing-documentation question. k03 mapped to plan 1, judged unsupported. k01–02 and k04–07 null. | Planner omitted undertakings, audit trail, mock sessions and complete order controls. Its narrower OAuth-only claim and static-IP prohibition also failed quote binding. The threshold item did not survive verification. |
| S04 | Prior exchange approval for changes, fresh registration for black-box changes, and an audit-documentation question. Both points mapped to plan 1, judged partial. | Planner omitted the unique identifier and pre-registration testing. Judge mapping alone gives no credit when the mapped claim is partial. |
| S10 | Only an open question about template adjustments. Both points null. | Verifier removed the directly quoted client static-IP prohibition. The planner's vendor route used a quote that did not establish all its conditions. Binder reported no issues. |
| S11 | Automated risk controls and a transition question. k01 null, k02 mapped to plan 1 and judged partial. | Verifier removed the directly quoted commodity market/IOC prohibition. Planner did not give the requested permitted order type. Binder reported no issues. |

| Case | Cited anchors vs acceptable anchors | What the cited quote establishes |
|---|---|---|
| S06 | doc_03 p2 for all three vs doc_11 p41, p41, and pp42/47 | Supports IP redundancy, multiple keys and daily logout respectively. The cited excerpts do not establish the predefined-key restriction or 2FA. |
| S13 | k01 doc_05 p11 vs doc_11 p52/doc_01 p5. k02 doc_01 p5 vs doc_11 p52 | Both quotes support fresh registration. Neither selected quote establishes the full report and exchange-confirmation duties. |
| S17 | k01 doc_03 p2 vs doc_11 p41. k02 uncited open question vs doc_11 pp41/46 | Quote supports the extenuating-circumstance route and references the weekly rule. The open question supplies no textual support for the procedural and traceability details. |
| S21 | doc_01 p3 vs doc_11 pp46/47 | Quote supports client-specific keys and refusing shared access. It ends before the whitelisted IP condition. |
| S22 | Only a food-safety open question. k01 null, scenario_correct true, no affirmative claims. | Completion discarded the draft's explicit securities-corpus scope explanation and substituted a generic insufficient-evidence reason. The judge did not map that generic explanation. |

| Primary cause across these nine cases | Count |
|---|---:|
| Planner omission or incomplete support | 2 |
| Supported core prohibition lost at verification | 2 |
| Anchor mismatch or partial supporting quote | 4 |
| Corpus scope explanation lost in completion | 1 |

S03 separately failed local admission at 8,198 estimated tokens against 8,000 TPM.
