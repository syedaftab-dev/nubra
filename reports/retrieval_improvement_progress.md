# Retrieval improvement checkpoint

Scope follows HLD v3 and the retrieval brief. The optimization dataset and published corpus are read-only inputs. Experimental data and gold-derived diagnostics stay under ignored local storage.

- Phases 1–3 complete. The lab reused the existing vectors. Initial Qdrant parity matched top-10 membership on 24/24 checks and rank order on 22/24. The nine outstanding gold-bearing key points in the diagnostic had eight fusion or depth misses and one query formulation miss.
- Phases 4–5 complete. The full experiment table has 37 rows. Qdrant pooled recall@40 reached 88.96%. The 136-vector dense pilot tied its baseline, so the current collection and artifact were retained.
- Phases 6–7 complete for local verification. The optional 12-chunk sparse profile raised paired Qdrant weighted context coverage from 41.27% to 54.25%. Six scenarios improved with zero measured regressions. All 195 tests and Ruff passed. Three mock SDK requests succeeded.
- The coverage-first follow-up measured a **69.50%** weighted ceiling for the fixed pool. Cards alone reached **56.63%**, and cards plus adaptive retrieval tied sparse-12 at **54.25%**. The experimental candidate stays opt-in. The CPU reranker remains lab-only. [Coverage-first report](coverage_first.md)
- Live analyzer retrieval and regulatory answer correctness remain unmeasured. The previous authorized OpenRouter preflight returned HTTP 401, and sending excerpts to Groq still needs explicit provider-specific authorization and verified data controls. The OCR job finished with **595 comparisons and five page errors**. Two quotation mismatches remain pending visual source review.

The [consolidated report](retrieval_improvement.md) includes reproduction commands, limits and outstanding measurement targets. Per-scenario ranks and page misses are under `data/processed/retrieval-improvement/`. The [experiment table](retrieval_experiments.csv) and [summary](retrieval_improvement_summary.json) contain aggregated results without quotations or gold answers.
