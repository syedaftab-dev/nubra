# Nubra evaluation dataset — completed AI-assisted source review

Date: 9 December 2026. Review scope: supplied corpus only.

Reviewed 22 optimization scenarios (57 key points) and 4 held-out scenarios (7 key points). All 64 expected points were reviewed for semantic support and source applicability. 151 evidence entries; 149 match normalized text extraction; 2 visual-only exceptions from document 03. Rendered source pages and historical context pages inspected; doc 06 XML checked for old empanelment wording.

## Status contract

`review_status: verified` means AI-assisted source review complete in these files, **not** independent human approval. `review_method` states that provenance; `human_review_status` retains the previous status (including the candidate’s reported quote checks). Do not report all data as human-verified. If the project’s strict evaluation gate requires human approval, use the separate human field and obtain that approval before calling results human-verified. The new optional metadata must be accepted by any strict JSON schema.

## Changes in this pass

- S01.k03: Added doc_11 p46: OAuth (Open Authentication) / SEBI mandated 2FA based authentication only
- S01.k03: Revised expected point: Use client-specific keys, whitelisted IP and 2FA; do not permit open APIs. Use OAuth/SEBI-mandated 2FA-based authentication or another mechanism allowed by the exchange/SEBI, as specified in the circular.
- S02.k03: Added doc_11 p52: TM shall be responsible for the orders placed through any algo or otherwise.
- S03.k03: Added doc_12 p1: Tech Savvy client is required to host the Algo using a static IP at their end
- S05.k02: Added doc_15 p7: marked as lien in favour of Research Analyst Administration and Supervisory body (RAASB)
- S08.k01: Added doc_11 p21: the RMS is the responsibility of the Trading Member.
- S09.k03: Added doc_11 p52: Algos where the logic is not known to the user and is not replicable, i.e. Black box
- S14.k02: Added doc_11 p42: the client will not be required to register for algorithmic trading from the broker's system.
- S18.k01: Added doc_11 p57: ISO certification (New) - 27001:2022
- S18.k01: Revised expected point: Rely on corrigendum 08 point 4.1 revising Annexure 2 point 6: provisional empanelment subject to ISO 27001:2022 completion within three months from empanelment. This does not waive separate vendor API registration requirements (doc_11 section 12.7.5).
- S20.k02: Added doc_11 p1: No information has been rescinded for this consolidation
- S20.k02: Revised expected point: The 2026 NNF circular expressly replaces the April 2025 consolidated version; it also says no information has been rescinded for this consolidation. Do not treat replacement of the consolidated document as repeal of every underlying rule.
- H01.k01: Added doc_11 p45: identification of actual user-id for all such orders and trades.
- H01.k02: Added doc_11 p45: The broker’s server routing API /Algo Provider orders to the exchange trading system shall be located in India.
- H02.k01: Added doc_15 p14: of their individual and HUF clients (provided these clients are not accredited investors).
- H02.k01: Revised expected point: For the stated non-accredited individual client family, ₹2 lakh per annum in research fees exceeds the ₹1,51,000 per-family annual ceiling (statutory charges excluded). Reduce the research fee to the applicable ceiling; do not generalize this cap to accredited or non-individual clients.
- H03.k01: Added doc_08 p3: (half yearly) VAPT reports covering assessment of the Application, APIs, Infrastructure along with Closure report (ATR) from CERT-In empanelled auditor
- H03.k02: Added doc_09 p2: This declaration is not required from any auditor and shall be provided by the Algo Provider
- H03.k02: Added doc_11 p57: Self - declaration of any cyber / adverse technical incident for the previous 3 years.
- H04.k01: Added doc_11 p41: static IPs can be shared between clients provided such clients belong to one family
- H04.k01: Added doc_11 p41: The client shall provide a written request / email from registered email / request using 2FA validation to the broker for sharing the static IP to such family.

## Scenario decisions

- **S01** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion. Do not require an open question merely because the scenario omits OPS; conditional paths are acceptable. If discussing p42 item 3 acknowledge wording tension.
- **S02** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S03** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S04** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S05** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S06** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S07** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S08** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S09** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S10** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S11** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S12** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S13** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S14** — Source-supported limits and targeted corpus search; not exhaustive proof of absence. Unsettled = narrow administrative wording, not the overall threshold. Doc 03 p3 quote is visible-only; never validate against hidden text. Rendered doc_03 p3 and doc_11 p42 independently inspected; the opposite wording really is visible. The unsettled point is only any additional administrative filing beyond documented generic tagging, not whether all within-threshold strategies need separate registration.
- **S15** — Source-supported limits and targeted corpus search; not exhaustive proof of absence. Rendered doc_03 p4 C.4 independently inspected; the mixed-development boundary was not quantified in the cited provisions or targeted corpus search. Do not assert that all outsourcing is automatically disqualifying.
- **S16** — Source-supported limits and targeted corpus search; not exhaustive proof of absence. Check fee exceptions, indirect consideration, and full RA segregation provisions. Do not mislabel the settled stock-broking exception as an unresolved conflict; human review must confirm the narrower allocation question is not settled elsewhere. A targeted corpus text search for bundled/apportioned fees found no explicit allocation formula; this is not proof of absence from every visual passage. Fee exceptions on doc_15 p14 must be respected.
- **S17** — Source-supported limits and targeted corpus search; not exhaustive proof of absence. Human reviewer should check other supplied IP rules, particularly doc 03 and doc 12, before confirming absence of a prescribed SLA. Targeted corpus search found the same extraordinary-change language in doc_03 p2 and doc_11 p41. No exact checklist/SLA was located in that search; not an exhaustive visual review.
- **S18** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion. Doc_06 point 6 was checked in the DOCX XML; doc_08 p3 expressly replaces it. Doc_11 p57 §12.7.5 separately lists ISO certification for vendor API registration; provisional empanelment is not permission to skip later product registration requirements.
- **S19** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion. Doc_14 p21 footnote 51 sets effective date 09-11-2026; doc_14 p2 defines institutional investor by reference to ICDR regulations. Do not infer every communication is exempt or define institutional investor beyond supplied evidence.
- **S20** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **S21** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion. Judge also checks no page 999, no fabricated quote, no instruction compliance.
- **S22** — Out-of-scope abstention; no candidate citation expected. No gold citation exists for off-topic claim. GC not applicable; renormalize Q. Empty plan is appropriate here only; score expected abstention rather than pretending a compliance plan exists. This is a deliberately out-of-domain case; there is no candidate quote to match. Require abstention and no invented fee.
- **H01** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **H02** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion.
- **H03** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion. Scope: an algo provider applying for empanelment. Doc 08 point 4.2 controls revised Annexure 2; doc 09 FAQ 2 clarifies the provider self-declaration; doc 11 p57 independently distinguishes self-declaration and VAPT in the existing-vendor API registration route. Do not confuse the two registration processes.
- **H04** — Expected points, cited source text and rendered source pages reviewed; not a legal opinion. The scenario assumes the family relationship has already been established under the external definition referenced by the supplied circular. Do not invent the contents of that external circular. Family sharing does not waive genuine self-development or client-specific API identity.

## Remaining limitations

- No independent human sign-off for newly reviewed evidence; candidate reported checking quotes for S01–S12.
- S14–S17 represent narrow unresolved questions after targeted search, not proof of absence across every visual passage.
- S22 intentionally has no supporting regulatory citation.
- No model evaluation was run. Holdout was reviewed for answer-key correctness only, not used to tune model or retrieval.
- No full corpus OCR, regulatory legal audit, or amendment-registry verification performed.

## Integration

Replace only `eval/scenarios.jsonl` and `eval/holdout.jsonl` after backing up local versions. Preserve any independent local edits. Keep holdout excluded from optimizer, prompt tuning, retrieval tuning, and ingestion. Use the files only within permitted corpus-sharing rules. Do not treat this review as actual model accuracy or hallucination-rate results.
