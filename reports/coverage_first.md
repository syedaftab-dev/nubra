# Coverage-first regulatory RAG verification

The experimental adaptive profile **tied the existing 12-chunk profile at 54.25%** weighted evidence coverage over the frozen optimization split. Cards without adaptive retrieval reached **56.63%**, a **2.38-point** gain concentrated in one scenario, with a paired 95% interval of **0.00 to 7.14 points**. Both outcomes fall short of the 75–80% target. Analyzer RRF remains the default, sparse page diversity remains available, and coverage-first is opt-in for local evaluation.

## Oracle diagnostics

The diagnostic held query inputs and candidate retrieval fixed. For each scenario, it took the top 32 merged hybrid results per lexical concern and top 60 sparse results for the raw scenario. The union covered **93.47% of expected gold pages** but only **69.50% of weighted support sets** after applicability checks. Showing every eligible candidate gives a proven upper bound for this pool under the benchmark scoring rules. The greedy oracle selected complete support bundles and reached that bound with eight chunks and 6,000 tokens on this split. That result establishes feasibility for this particular pool, without relying on the greedy heuristic as a general proof.

| Initial chunks | Actual weighted coverage at 6k / 9k / 12k tokens | Feasible oracle at 6k / 9k / 12k tokens |
| --- | ---: | ---: |
| 8 | 38.89% / 38.89% / 38.89% | 69.50% / 69.50% / 69.50% |
| 12 | 54.25% / 54.25% / 54.25% | 69.50% / 69.50% / 69.50% |
| 16 | 57.99% / 57.99% / 57.99% | 69.50% / 69.50% / 69.50% |
| 24 | 57.99% / 62.76% / 62.76% | 69.50% / 69.50% / 69.50% |

At 12 initial chunks, the 28 missing supported key points classified as **17 authority or applicability**, **9 context selection** and **2 candidate retrieval**. No additional missing points were uniquely assigned to absent indexed anchors or jointly required slots by this diagnostic. Quotation mismatches are tracked separately below. The authority classification is a benchmark eligibility result, including exclusions and statuses, and gives no basis to loosen the resolver. Even perfect selection from the fixed pool would miss the target.

The 22-case dataset SHA-256 and Qdrant fingerprint are saved with the [machine-readable summary](coverage_first_summary.json). Metrics exclude the no-gold scenario from scored denominators. Oracle evidence and gold answers stayed local and outside serving. No oracle-context planner calls were dispatched.

## Qdrant comparison

All profiles received the same deterministic lexical analyzer fixture. Evidence metrics below include retrieved and amendment-expanded passages. They measure support availability and page-level precision, independent of LLM answer quality. Latency includes retrieval and amendment resolution with base query embeddings warmed, plus any extra query work needed for adaptive retrieval.

| Profile | Weighted coverage | Expanded page recall | Evidence precision | Mean / p95 tokens | p95 latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Analyzer RRF · 8 | 41.27% | 56.51% | 7.14% | 3,500 / 4,515 | 245 ms |
| Sparse page diversity · 12 | 54.25% | 72.00% | 6.92% | 4,898 / 5,391 | 480 ms |
| Marginal selector · full chunks | 54.25% | 68.38% | 7.38% | 5,360 / 5,399 | 548 ms |
| Marginal selector · cards | 56.63% | 66.40% | 7.65% | 5,348 / 5,396 | 713 ms |
| Coverage-first · cards and adaptive | 54.25% | 70.81% | 7.27% | 5,362 / 5,398 | 1,270 ms |
| Coverage-first · CPU reranker control | 54.25% | 69.70% | 7.30% | 5,374 / 5,400 | 839 ms |

The adaptive profile averaged **20.14 distinct physical pages**, versus **17.91** for the 12-chunk baseline. Six cards avoided **636 local BGE tokens** relative to displaying those same parent chunks in full, about 106 tokens per card. The selector used the capacity for more evidence, so the complete context grew. All 74 matched benchmark quotations present in the selected parents remained visible. Cards without adaptive retrieval shortened seven passages and saved 692 tokens, retaining all 71 matched quotations from their selected parents. This is a quote-retention check on the measured split.

Joint coverage of required authority documents stayed at **42.86%**. The adaptive profile had zero scenario-level changes in weighted coverage versus sparse 12. The CPU control reranked the first 16 hybrid results per concern by lexical term coverage with local inverse document frequency, blended with incoming rank. It tied weighted coverage, lowered expanded page recall by 1.11 points relative to adaptive coverage-first, and stays in the diagnostic script.

The strongest independent Qdrant raw ranking in the preceding study remains **61.48% strict and equivalence-aware recall@10**, with **88.96% pooled recall@40** in a separate depth trial. The frozen mapping contains zero approved cross-source aliases. [Prior retrieval report](retrieval_improvement.md)

| Serving replay | Strict / equivalence-aware recall in first ten selected passages | Strict / weighted support in exposed pool |
| --- | ---: | ---: |
| Analyzer RRF · 8 | 43.81% / 43.81% | 55.84% / 55.84% |
| Sparse page diversity · 12 | 59.10% / 59.10% | 69.50% / 69.50% |
| Coverage-first · cards and adaptive | 53.81% / 53.81% | 70.29% / 70.29% |

Adaptive retrieval added **0.79 points** of weighted candidate support, ending at 70.29% with an average pool of 127.73 passages versus 106.27 for sparse-12. The extra candidate support did not carry through to the final context. The first-ten figures rank the initial serving selections, including all eight for analyzer RRF. The independent 61.48% figure ranks raw retrieval candidates.

## Implementation and safeguards

- `planner/evidence_cards.py` stores exact character spans against their parent trusted chunks. It preserves complete numbered sibling clauses or independently bounded paragraphs where safe. Tables, visibly dependent wording and amendment or conflict evidence retain their original text. Citation checks require the quotation in both the supplied excerpt and its original trusted source.
- `planner/coverage.py` reserves initial evidence for relevant concerns, then ranks remaining passages by marginal relevance, complementarity, page diversity, authority and cost. Only exact duplicate text at the same source anchor and status is deduplicated. Weak concerns get at most one additional retrieval round with up to three searches, using deeper retrieval or a corpus glossary expansion. Returned candidates are annotated and the final selection passes through the existing amendment resolver.
- The optional analyzer prompt checks eligibility, registration, obligations, restrictions, exceptions, operational controls, amendments and uncertainty. It retains the existing three-query per-element and eight-query overall limits. Live analyzer completeness has not been measured.
- The experimental default admits up to 24 initial passages and caps evidence text at 6,000 local BGE tokens. The seed stage reserves 600 for amendments and 600 for the existing gap probe. Planner, verifier and repair all see the same card text and cite the stable parent ID. Provider prompt and completion costs remain governed by the gateway and Redis. The workflow retains one batched verifier and at most one repair.

## Real-model status and OCR

| Requested real check | Outcome |
| --- | --- |
| Broker enables retail Python strategies | Zero live regulatory requests. |
| Research analyst offers black-box strategies through multiple brokers | Zero live regulatory requests. |
| Fintech attempts to use one shared API key | Zero live regulatory requests. |
| Real Q, hallucination, oracle-vs-retrieved answer comparison and live cost | Unmeasured. Optimizer skipped and no real model selection published. |

Groq lists Qwen 3.8 27B free-tier limits of 30 RPM, 1,000 RPD, 8,000 TPM and 200,000 TPD, with account-specific limits in the dashboard. Chat completions are eligible for organization-controlled Zero Data Retention. The prior Groq fictional fixture verified structured JSON. Account-level retention settings and explicit Groq permission for regulatory excerpts were unavailable, so the fixture did not authorize regulatory inference. [Groq limits](https://console.groq.com/docs/rate-limits) · [Groq data controls](https://console.groq.com/docs/your-data)

Cloudflare's Free plan includes 10,000 daily neurons subject to model eligibility. Explicit authorization for regulatory text and a verified suitable route were unavailable. Mistral's Free mode excludes API inference. The previously authorized zero-price OpenRouter route was blocked by HTTP 401 at account preflight, and there was no configured local generation model. No provider was required by the offline evaluation. [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) · [Mistral usage and limits](https://docs.mistral.ai/admin/billing-usage/usage-limits/)

The offline OCR job finished with **595 of 600 pages compared**, including 12 prior checks and 583 new ones. The report includes five page errors and 60 negative-count differences, 406 numeric differences and three table candidates as review flags. For `S05.k01` at `doc_15` page 7, the seven-word quote matched the archived text layer and remained absent from indexed and OCR text. The OCR page also had a table discrepancy flag. For `S06.k02` at `doc_11` page 41, the 22-word quote remained absent across the checked streams. Both pages had numeric differences. These results warrant targeted visual source review. No trusted-text or anchor correction was applied.

## Tests and reproduction

**54 focused tests**, **203 full regression tests with real Redis**, Ruff lint, Ruff formatting and `git diff --check` passed. The isolated SDK smoke returned three HTTP 200 responses, each with one cited item and two open questions. The mock provider reported 1,800 input and 1,080 output tokens and **$0.002880 synthetic confirmed** with no reserved or uncertain spend. Request latencies were **1.14 s**, **0.97 s** and **1.90 s**. The smoke validates plumbing only.

Use the existing image, local embedding cache and restored Qdrant project. From the root, the Docker variables in the [prior retrieval report](retrieval_improvement.md#reproduce) mount only the allowed optimization JSONL and local files. Run:

```powershell
$out = 'data/processed/coverage-first'
docker run @dockerArgs --network $network $image python -u -m scripts.coverage_replay --output $out --qdrant-url $qdrant
docker run @dockerArgs --network $network $image python -u -m scripts.coverage_replay --output "$out/final" --qdrant-url $qdrant --replay
docker run @dockerArgs --network $network $image python -u -m scripts.coverage_replay --output "$out/final" --qdrant-url $qdrant --ranks
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_coverage_first.py tests/test_retrieval_lab.py tests/test_analyzer_retrieval.py tests/test_amendment_planner.py tests/test_verification.py
```
