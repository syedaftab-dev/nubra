# Nubra submission status

The three-page original AI Engineer Intern Assignment (1).pdf is the acceptance checklist. Its section 2 refers to HR for the deadline, submission address and repository access. The user states that the deadline is today. Internal retrieval recall and context-coverage targets are excluded from submission gates.

The submission files and reproducible service are prepared locally. Actual regulatory accuracy, a completed real 22-case evaluation, and a qualifying real optimizer selection remain unverified. The tracked Git working tree is clean at the latest pushed commit; local untracked probes and restricted reports are preserved. No remote submission was sent.

## Assignment requirements

| PDF requirement | Verification and remaining gap |
| --- | --- |
| 3. Cited plan, prohibited activities and open questions | Existing pipeline validates source quotations, applies reviewed amendments, batches verification and allows one repair. The three exact assignment examples completed in mock mode with open questions and zero affirmative claims. Real correctness is unmeasured. |
| 4.1 Configuration-only OpenAI and Anthropic models | Both adapters have fixture coverage. The service now has an operator-approved generic live path. Model IDs, endpoints, credentials, limits and stage routes come from YAML and environment. Generic live retry test passes. |
| 4.2 Automatic model selection | The exact optimize entry point is installed. Reference, sweeps, combination, finalist and one backtrack exist. CSV now records per-answer cost and p50/p95. Six historical mock trials were infeasible. The real setup was rejected before dispatch. No selected.yaml was published. |
| 4.3 Parallel requests, failure recovery and cost caps | Reused independent mock-provider audit completed 25/25 and 100/100 with two workers. Redis outage prevented dispatch. Current Redis, gateway, retry and budget regression tests pass. Historical throughput is identified below. |
| 4.4 Exact service schema | Server and SDK usage.models now serialize a list of step/model objects. Three original examples passed response validation. Structured errors and the optional request cap are tested. |
| 4.5 Installable Python client | Exact pip install ./client succeeded in an isolated environment. Forty independent SDK tests pass. Installed sync and async clients exercised the rebuilt API. |
| 4.6 At least 20 evaluation scenarios | The original 22-case set has the required general, prohibition, unsettled, amended and adversarial coverage. Its hash is preserved. It is now eligible for repository inclusion at eval/scenarios.jsonl. Holdout stays ignored and unopened. Actual real-model accuracy and hallucination are unmeasured. |
| 4.7 One-command startup | docker compose config validates. The current API image builds with the locked dependencies. Compose startup with existing isolated volumes, metadata bootstrap and two workers passed health and readiness. Source and model cache requirements are documented. |
| 5. Maximum two-page PDF | reports/final_writeup.pdf contains two pages with pipeline, search table, synthetic before/after cost, injected citation failure, reliability findings and next-week work. It labels the real-quality gap. |
| 6. Keys and history | No matches for five current credential values in 139 candidate files or 255 historical blobs. No restricted raw/processed/private-environment history paths found. History remains intact. |

## Actual provider and quality status

Groq catalog authentication returned HTTP 200 and Qwen 3.8 was listed. No verified account data-controls record or Groq-specific regulatory excerpt permission was available. The existing authorization specifically allowed verified public excerpts through zero-priced OpenRouter routes. OpenRouter account authentication returned HTTP 401. The .env file predates that failed preflight and was not changed. No key values were printed.

The latest real-model attempt was one S01 planner call to the configured Gemini route with a 32,768-token output cap and high reasoning effort. The provider returned HTTP 503 for high demand before producing content or usage. No verifier or judge call ran, so zero real evaluation cases completed; Q, hallucination, and successful-answer latency are unavailable. The recorded provider-attempt latency is not answer latency. No automatic retry or paid billing was used. The machine-readable full-context run record preserves unknown usage rather than assuming that a rejected attempt incurred no provider-side usage.

## Local measurements

The installed SDK used the rebuilt two-worker API on 127.0.0.1:18016. Each of the three original assignment scenarios returned HTTP 200, zero plan items, zero prohibitions and one open question. They used 1,800 total input and 1,080 output mock tokens. Configured mock prices were zero. Their observed latencies were 508.263, 358.825 and 319.775 ms. The asynchronous client also completed a request. These historical mock measurements demonstrate schema and integration behavior, not regulatory quality. In a separate December 11 verification, Compose services were running; `/healthz`, `/readyz`, `/docs`, and `/openapi.json` returned 200, and one synthetic planning request returned HTTP 200 in mock mode with the required response fields and list-shaped `usage.models`.

The metadata bootstrap completed in 19.121 seconds over the restored 1,267-vector index. Prior fresh-volume bootstrap evidence measured 12.52 seconds versus 533.23 seconds for full ingestion. The current run preserved the original working index and volumes.

The preserved concurrency audit measured 25/25 at 3.23 requests/s, p50 6.39 s and p95 7.55 s. Its separate larger audit completed 100/100 at 3.43 requests/s with two workers versus 2.95 with one worker. Retry/fallback fault cases recovered, while twelve Redis-outage requests returned 503 with zero provider dispatch. Those figures come from earlier mock audits, and the current regression suite exercises the changed contract and gateway paths.

## Optimizer results

The following values are preserved deterministic mock observations. Zero affirmative claims make hallucination undefined. The old zero-claim ratios were corrected to null without changing quality scores, weights or selection decisions. Latency columns were recovered by exact phase, stage and model-combination identity from the original per-trial reports.

| Trial | Cases | Quality | Synthetic cost per answer | p50 ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| reference | 22 | 0.05985 | 0.00096 | 265.033 | 324.666 |
| sweep / analyzer | 5 | 0.04667 | 0.00072 | 229.333 | 516.516 |
| sweep / planner | 5 | 0.04667 | 0.00072 | 207.324 | 250.113 |
| sweep / verifier | 5 | 0.04667 | 0.00072 | 206.248 | 240.316 |
| combined | 22 | 0.05985 | 0.00048 | 327.791 | 950.152 |
| backtrack | 22 | 0.05985 | 0.00072 | 249.573 | 402.414 |

Synthetic search expenditure was $0.046080. None of these trials met 0.80 quality. The cheaper combined trial has no qualifying real-quality evidence and was not selected.

## Reproduce the verified startup

From the workspace root, the exact isolated verification used the existing Task 011 restored volumes and local model cache.

~~~powershell
docker compose --env-file .env.example -f docker-compose.yml -f data/processed/task011/compose.override.yaml -f data/processed/submission/compose.override.yaml -p nubra-task011-artifact up -d --no-build api
Invoke-RestMethod http://127.0.0.1:18016/readyz
pip install ./client
~~~

The ordinary repository startup is docker compose up --build after configuring .env and placing the supplied corpus and prepared local model cache as described in README. The evaluation, optimizer, tests and model configuration instructions are in README. The checked override and local response files are under data/processed/submission.

The frozen optimization dataset is eligible for version control because it is an explicit assignment deliverable. Its original contents are unchanged. Corpus originals, credentials, OCR crops and holdout remain ignored. A repository link alone will omit the current uncommitted changes until they are committed and pushed. AGENTS.md requires explicit instruction for commits.

## Remaining blockers

- Obtain a successful permitted free-provider response before claiming real regulatory performance. The latest Gemini S01 call stopped on provider HTTP 503, and no real answer or evaluation case completed.
- Complete and measure the three real examples, the real 22-case evaluation and a feasible optimizer run. No regulatory mock output establishes these results.
- Commit and push the prepared local changes when authorized, then send the repository link and two-page PDF using HR?s address and access instructions. Those external delivery details remain unavailable locally.
