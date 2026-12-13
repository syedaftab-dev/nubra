# Retrieval accuracy improvement

The optional Qdrant-backed sparse profile increased weighted evidence coverage after amendment expansion from **41.27% to 54.25%**, a gain of **12.98 percentage points** on the same lexical analyzer fixture. Six scenarios improved and zero lost measured support. The paired 95% bootstrap interval was **+3.57 to +25.79 points** across 21 gold-bearing scenarios. The existing analyzer RRF profile remains the default until live analyzer quality can be measured. The 80% recall@10, 90% pooled recall@40 and 75% context coverage targets remain open.

## Frozen inputs and measurement

The local bootstrap artifact contains 16 documents, 600 pages and 1,267 chunks. The study used 22 optimization scenarios. S22 has no gold page targets and contributes to context occupancy, outside the recall denominator. Holdout data stayed outside the lab. The [machine-readable summary](retrieval_improvement_summary.json) records the frozen optimization and duplicate mapping SHA-256 hashes, the artifact and serving fingerprints, and per-scenario counts. The isolated serving collection used the same vectors, with synchronized review metadata.

Strict page recall counts distinct eligible gold pages. The grouped score gives full credit if every page in one acceptable support set is present. Different support sets are alternatives. Legacy page alternatives are singleton sets. Soft coverage grants fractional credit for partially fulfilled sets. Current-rule coverage excludes inactive passages and applies amendment scope and effective dates. Joint authority checks whether every required source document is present on cases with named authorities. Precision counts selected chunks on eligible gold pages. These are evidence availability measurements and do not establish semantic entailment or answer quality.

## D0–D5 diagnostics

| Check | Findings |
| --- | --- |
| D0 · Self-retrieval | 131 quotation queries. Exact passage top three was 34.35% dense, 85.50% sparse and 74.81% hybrid. Source-page top three was 41.22%, 91.60% and 77.86%. Hybrid retrieved 98 exact passages, ranked 31 below third and had two quotations absent as contiguous indexed text. The 95% goal remains open. |
| D1 · Duplicates | 22 exact-text clusters and 29 near-duplicate candidates at five-word-shingle Jaccard ≥0.85. All 29 were flagged for review of scope or material differences. Zero exact aliases met the conservative same-document, page, section and status rule. Zero cross-source legal equivalents have approval. The raw RRF lab baseline averaged 0.091 redundant top-10 slots and 0.045 redundant context slots per scenario. Filtered sparse controls measured zero in both. |
| D2 · Miss taxonomy | Of 57 key points, 47 had a source page selected by the diagnostic ranker. Of the remaining nine with gold, eight were classified as fusion or candidate depth and one as query formulation. One key point had no gold support. Raw, lexical analyzer and oracle dense/sparse/hybrid page and exact passage ranks are saved locally. Oracle queries were used only for diagnosis. |
| D3 · Chunking | Chunk lengths ranged from 6 to 322 BGE tokens, mean 239.58 and p95 321. None reached the 512-token dense limit. The overlap check found one same-page pair and zero cross-page pairs. One quotation is present in archived page text but absent from the indexed chunks and checked adjacent pairs. Evidence for a corpus-wide boundary problem was insufficient to justify rechunking. |
| D4 · Scoring and parsing | Verified Qdrant sparse IDF, dense cosine and the BGE query instruction. Exact rank order matched Qdrant on 22/24 initial checks and top-10 membership on 24/24. At depth 100, exact order matched 18/24 and mean hybrid top-10 overlap was 98.75%. An independent BM25 control scored 58.56% recall@10 and 79.48% pooled@40 in memory, versus 60.29% and 86.36% for filtered sparse. Identifier boosts gave no measured improvement over their matched control. |
| D5 · Context selection | The in-memory raw RRF candidate pool held 85.62% of gold pages across both legs and 79.91% in the first 40 fused positions. Eight selected chunks held 47.32%. More candidates helped pooled recall, while concern allocation and chunk count limited what reached planning. Page diversity, exact duplicate removal, neighboring chunks and token budget variants are in the experiment table. |

The two quotation mismatches are `S05.k01` on `doc_15` physical page 7 and `S06.k02` on `doc_11` page 41. The archived text layer supports the first exact string. The second exact string was absent from the compared text streams and checked adjacent chunks. Both pages have indexed chunks. Review is still required before changing trusted text or anchors. The independent OCR journal had 376 new page records at the recorded checkpoint, including 371 comparisons and five errors. Twelve prior comparisons are tracked separately. OCR differences are review flags.

## E1–E7 experiment results

The [complete comparison CSV](retrieval_experiments.csv) has 37 rows. It includes every trial, Qdrant replays, the embedding pilot and the paired serving comparisons. It records rank and pool recall, grouped support, precision, token occupancy, duplicate slots and latency when measured. Blank cells indicate unavailable measurements.

| Experiment | Result and decision |
| --- | --- |
| E1 · Duplicate votes | Verified-alias voting tied its matched control at 61.48% recall@10 and 54.25% context coverage in memory. Similarity candidates received no legal equivalence credit. |
| E2 · Weighted fusion | In memory, sparse weights 0.50, 0.65, 0.80 and 1.00 produced 54.22%, 59.33%, 61.48% and 60.29% recall@10 in their base trials. At 80% sparse weight, increasing RRF k from 20 to 60 reduced recall@10 to 59.33%. Raw sparse with page diversity had the stronger Qdrant first-page ranking among the tested controls. |
| E3 · Depth | Sparse-heavy depth 30, 60 and 100 gave 84.67%, 84.56% and 87.31% pooled recall@40 in memory. At depth 100 with diversity applied to the candidate pool, sparse and weighted variants reached 90.64% and 90.96% in memory. Qdrant returned 86.58% and 88.96% respectively, leaving the pooled target open. |
| E4 · Status and topic priors | The soft Document 16 prior left raw recall@10 at 58.03% and raised weighted context coverage from 41.67% to 51.19% in memory. Serving kept operative passage filters and scoped annotation. The prior was not integrated. |
| E5 · Query pooling | Lexical pooling raised pooled@40 from 62.61% to 82.26% in memory while recall@10 fell from 49.41% to 41.48%. Raw plus concern queries pooled 86.62% with 50.53% recall@10. The serving profile reserves concern evidence and uses sparse ranking to fill extra context slots. |
| E6 · Context | In-memory filtered sparse at 8/10/12/14 chunks covered 55.44%/55.44%/57.82%/59.18% of weighted evidence. Relaxing the page policy tied the eight-chunk result. Bounded neighboring expansion matched the 12-chunk result. The integrated replay below measures actual concern links and amendment expansion. |
| E7 · Vocabulary | The corpus glossary expansion lowered weighted context coverage from 54.25% to 49.49% in memory. Literal identifier boosts tied the matched control. Both stayed out of serving. |

The bounded dense pilot reranked the same fixed candidate pool using existing vectors and 136 new vectors for title, date and section prefixes. Original, prefixed and combined variants all reached **57.08% recall@10** and **52.66% weighted evidence coverage**. No repeated text qualified for the conservative boilerplate removal rule. The existing artifact and collection were retained.

## Qdrant serving comparison

Each profile used the same 22 lexical analyses and the deployed retrieval and amendment functions. Timing includes those functions with cached query embeddings. It excludes provider calls and runs alongside the independent OCR job, so operational latency will vary.

| Metric | Analyzer RRF · 8 chunks | Sparse page-diverse · 12 chunks | Sparse page-diverse · 14 chunks |
| --- | ---: | ---: | ---: |
| Initial weighted coverage | 38.89% | 54.25% | 57.99% |
| Weighted coverage after amendment expansion | 41.27% | 54.25% | 57.99% |
| Strict gold page recall in expanded context | 56.51% | 72.59% | 73.70% |
| Evidence precision in expanded context | 7.02% | 6.96% | 7.01% |
| Joint authority document coverage | 42.86% | 42.86% | 42.86% |
| Mean / p95 expanded evidence tokens | 3,505 / 4,429 | 4,887 / 5,391 | 5,137 / 5,384 |
| Mean / p95 cached retrieval and amendment time | 308 / 444 ms | 598 / 1,307 ms | 554 / 914 ms |
| Gold-bearing scenarios improved / regressed | 0 / 0 | 6 / 0 | 7 / 0 |

The 12-chunk profile improved S01, S02, S09, S14, S16 and S21. The lab's per-scenario reports retain remaining page and passage misses. The 14-chunk option gave a further 3.74-point gain at a higher mean token count. One run showed a lower p95 at 14 chunks under shared CPU load. The opt-in preset uses 12 chunks to limit evidence volume while live analyzer and provider behavior remain unmeasured. The same measured Qdrant sparse controls reached **61.48% recall@10** versus the historical 58.03% native hybrid baseline. The historical page-diverse hybrid result was **61.7%**. Original and equivalence-aware page recall coincide because the frozen mapping grants no cross-source equivalences.

The profile preserves at least one ranked seed per concern where available and within budget, fills remaining slots from raw sparse results linked to an analyzer ranking, and prefers new physical pages. The first stage allows 4,800 local BGE trusted-text tokens, and amendment expansion leaves 600 within the 6,000-token combined allowance for gap probing. These caps govern evidence text. The gateway separately governs full prompts, provider quotas and spending. Whole passages retain their metadata and trusted quotation text. Gap evidence stays inside the existing batched verifier and single-repair workflow.

## Verification

- **46 focused tests** covered retrieval, amendment resolution and verification. The full suite passed **195 tests** with real Redis. Ruff lint passed, Ruff format checked **70 files**, and `git diff --check` passed.
- The installed SDK sent the three example scenarios to an isolated mock API with real Qdrant and Redis. Health and readiness passed, with three HTTP 200 responses. Each returned one cited item and two open questions. Redis recorded 1,800 input tokens and 1,080 output tokens for **$0.002880 synthetic confirmed**, with zero reserved or uncertain. These outputs demonstrate integration.
- No regulatory model calls were dispatched. The previous authorized OpenRouter preflight returned HTTP 401. Groq passed a fictional analyzer probe previously, and regulatory data-processing scope for that route remains unverified. Live answer quality and possible regulatory interpretation regressions remain unmeasured.

## Reproduce

From the project root, use the existing local image, model cache and restored Task #011 Qdrant project. All detailed inputs and generated traces remain local. The evaluation bind mount exposes only the optimization dataset.

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f data/processed/task011/compose.override.yaml -p nubra-task011-artifact start qdrant
$binds = @(
  '--mount', "type=bind,source=${PWD}/planner,target=/app/planner,readonly",
  '--mount', "type=bind,source=${PWD}/scripts,target=/app/scripts,readonly",
  '--mount', "type=bind,source=${PWD}/config,target=/app/config,readonly",
  '--mount', "type=bind,source=${PWD}/eval/scenarios.jsonl,target=/app/eval/scenarios.jsonl,readonly",
  '--mount', "type=bind,source=${PWD}/data/processed,target=/app/data/processed"
)
$dockerArgs = @('--rm', '--pull', 'never', '-e', 'PYTHONPATH=/app', '-e', 'HF_HUB_OFFLINE=1', '-e', 'OPENBLAS_NUM_THREADS=1') + $binds
$image = 'nubra-task002-api:latest'
$out = 'data/processed/retrieval-improvement'
$ocr = 'data/processed/final-validation/ocr-pages.jsonl'
$network = 'nubra-task011-artifact_default'
$qdrant = 'http://qdrant:6333'
docker run @dockerArgs --network $network $image python -u -m scripts.retrieval_lab --output $out --qdrant-url $qdrant --ocr $ocr
docker run @dockerArgs --network $network $image python -u -m scripts.retrieval_lab --output $out --qdrant-url $qdrant --depth-followup
docker run @dockerArgs --network $network $image python -u -m scripts.retrieval_lab --output "$out/budgeted" --qdrant-url $qdrant --serving-replay
docker run @dockerArgs --network none $image python -u -m scripts.retrieval_lab --output $out --pilot
```

Inspect `frozen_inputs.json`, `self_retrieval.json`, `duplicates.json`, `chunks.json`, `miss_taxonomy.json`, `parity.json`, `experiments.json` and `budgeted/serving_replay.json` under the output directory. Set the following in the API environment to enable the opt-in profile. Compose reads the local `.env` through its API service.

```dotenv
RETRIEVAL_PROFILE=sparse_page_diverse
SPARSE_CONTEXT_CHUNKS=12
SPARSE_CONTEXT_TOKENS=4800
SPARSE_TOTAL_EVIDENCE_TOKENS=6000
```

```powershell
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval_lab.py tests/test_analyzer_retrieval.py tests/test_amendment_planner.py tests/test_verification.py
docker run --rm -d --pull never --name nubra-retrieval-test-redis -p 127.0.0.1:16393:6379 redis:7.4.12-alpine
$env:TEST_REDIS_URL='redis://127.0.0.1:16393/0'
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp data/processed/pytest-retrieval-improvement
.venv/Scripts/ruff.exe check planner scripts tests client audit
.venv/Scripts/ruff.exe format --check planner scripts tests client audit
git diff --check
docker stop nubra-retrieval-test-redis
```

With the same variables, start the isolated mock API and submit the example scenarios. The mock token price produces synthetic ledger entries.

```powershell
docker compose --env-file .env.example -f docker-compose.yml -f data/processed/task011/compose.override.yaml -p nubra-task011-artifact start redis qdrant
docker run --rm -d --pull never --name nubra-retrieval-profile-api --network $network -p 127.0.0.1:18014:8000 `
  -e PLAN_MODE=mock -e RETRIEVAL_PROFILE=sparse_page_diverse -e SPARSE_CONTEXT_CHUNKS=12 `
  -e AS_OF_DATE=2026-12-10 -e WORKERS=1 -e MOCK_TOKEN_PRICE=1 -e BUDGET_LEDGER_NAMESPACE=retrieval-lab-smoke `
  -e QDRANT_URL=http://qdrant:6333 -e REDIS_URL=redis://redis:6379/0 -e HF_HUB_OFFLINE=1 `
  --mount "type=bind,source=${PWD}/planner,target=/app/planner,readonly" `
  --mount "type=bind,source=${PWD}/config,target=/app/config,readonly" `
  --mount "type=bind,source=${PWD}/data/processed/models,target=/app/data/processed/models,readonly" $image
Invoke-RestMethod http://127.0.0.1:18014/readyz
@(
  'Broker enables retail Python strategies.',
  'Research analyst offers black-box strategies through multiple brokers.',
  'Fintech attempts to use one shared API key.'
) | ForEach-Object {
  $body = @{scenario = $_; max_cost_usd = 0.25} | ConvertTo-Json -Compress
  Invoke-RestMethod http://127.0.0.1:18014/v1/plan -Method Post -ContentType application/json -Body $body
}
Invoke-RestMethod http://127.0.0.1:18014/v1/usage
docker stop nubra-retrieval-profile-api
```
