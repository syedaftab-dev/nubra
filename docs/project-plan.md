# Nubra Compliance Planner project plan

Nubra is designed as a cost-aware, fault-tolerant, amendment-aware compliance planner. It takes a business scenario and returns a cited compliance plan, prohibited activities with compliant alternatives, unresolved regulatory questions, and model, token, cost, and latency measurements. Regulatory conclusions must rely solely on the supplied regulatory corpus. The revised [high-level design](HLD.md) governs delivery priorities.

## Delivery priorities and deadline

Submission is due **Sunday, December 13, 2026**, at the time and in the timezone specified in HR's email.

| Tier | Delivery scope |
| --- | --- |
| Tier 1 | Cited end-to-end pipeline and both HTTPX adapter contracts. Redis global ledger and sliding-window RPM/TPM with multi-worker mock audits. Fixed-judge evaluation and budget-capped optimizer-lite. REST API, sync and async SDK, Compose, README, and a two-page PDF. |
| Tier 2 | Dedicated worker-crash expiry and Redis-restart integration tests, analyzer corpus map, and optimizer skip candidates, only if Tier 1 is green by Saturday evening. |
| Tier 3 | FlashRank, `/metrics`, shared cooldown machinery, optimizer diversity candidates, and GitHub Actions. These features are outside this submission. |

Drop Tier 2 entirely if Tier 1 is not green by **Saturday evening, December 12**. Tier 1 requires a working end-to-end plan, measured evaluation and optimizer artifacts, at least 25 overlapping multi-worker mock requests with audited budget and quota behavior, tested API and SDK contracts, and reproducible submission materials. Reserve Sunday for mandatory fixes, verification, and submission. Advanced daily quotas, provider reset policies, and shared cooldown machinery are deferred; do not make them prerequisites for submission.

## Approved stack

Task #002 adopted the frozen architecture retained in the revised [high-level design](HLD.md). See the [engineering decisions](engineering-decisions.md) for the operating model.

| Area | Technologies |
| --- | --- |
| Runtime and packaging | Python 3.11, uv |
| API and configuration | FastAPI, Uvicorn with two workers by default, Pydantic v2, HTTPX, PyYAML |
| Extraction and retrieval | PyMuPDF, LangChain Core Documents and Text Splitters, FastEmbed BGE-small-en-v1.5, Qdrant dense and BM25 sparse vectors, Qdrant hybrid Query API with RRF |
| Execution and tooling | Thin LangGraph, asyncio, Redis async client and Lua, Structlog, argparse, pytest, pytest-asyncio, Ruff, Docker Compose |

FlashRank is outside this submission. Exclude Portkey, LiteLLM, LangChain model wrappers, RAGAS, Locust, PostgreSQL, Kubernetes, Celery, and mandatory paid services.

Target zero external service fees during development. Groq, Gemini, and OpenRouter are possible free-tier providers, subject to verified availability and permissions. Ollama is optional for local inference. Configure provider models through the model registry and routing configuration. The embedding model above is the approved local retrieval model.

## Mandatory requirements and acceptance criteria

These criteria apply to the completed system. Quality and performance numbers are engineering targets.

### Knowledge engine and retrieval

- Extract documents with page anchors and preserve original and normalized text. Use stable document and chunk IDs, source hashes, and a versioned index manifest.
- Store chunk metadata and named dense and BM25 sparse vectors in Qdrant. Compute dense embeddings locally with FastEmbed and fuse rankings through Qdrant's hybrid Query API with Reciprocal Rank Fusion.
- Represent manually verified amendment relationships as whole-document supersession, partial amendment, or clarification. Anchor each relationship to source pages and record affected sections where applicable. Document recency alone is insufficient evidence of supersession.
- Require stable source anchors and scope-aware expansion of reviewed amendment relationships. Track independent retrieval recall@10 as an engineering diagnostic; it is not an assignment submission gate.

### Compliance pipeline and citations

- Orchestrate scenario analysis, hybrid retrieval, amendment-aware evidence expansion, planning, citation validation, claim verification, and response building with thin LangGraph around testable async functions. Keep model stages independently configurable. Allow at most one bounded repair attempt.
- Require the planner to return evidence IDs and short verbatim quotes. Validate that the ID exists and was supplied to the planner, that the quote exists in the source, and that explicitly superseded clauses are excluded from current guidance. Use the verifier to assess semantic support.
- Build document names and page references from trusted source metadata. Require coverage of every scenario element. Retrieve up to three candidate passages per unresolved question and include them in the same batched verifier call that checks claim support. Use trusted OCR or corrected text for quote validation on flagged pages. Exclude historical footnotes and revision-marked passages from operative evidence, and use draft amendment edges only as advisory context.

### Model gateway, spend, and concurrency

- Implement a custom HTTPX gateway for OpenAI-compatible Chat Completions and Anthropic Messages. Use one shared asynchronous client where appropriate. Normalize provider responses and add models through configuration. Basic compatibility must work without provider-specific JSON mode or tool calling.
- Route every model call through the gateway, including the evaluation judge. Enforce explicit attempt-level retries and usage accounting, attempt timeouts, absolute deadlines, configurable fallback, Redis sliding-window RPM and TPM limits, and request and global budget caps. Defer advanced daily quotas, provider reset policies, and shared cooldown machinery.
- Use reserve → execute → reconcile with Decimal or integer monetary units. Check the request and global caps atomically. Track confirmed spend, uncertain spend, and active reservations separately. Charge ambiguous post-dispatch failures conservatively against their reservations. Document the pricing and tokenizer assumptions behind spend bounds and distinguish estimates from confirmed usage.
- Use asynchronous I/O across Uvicorn workers. Keep per-request budget state in-process and global budget state and sliding-window RPM/TPM in Redis. Use Redis server time in Lua scripts, move expired reservations to uncertain expenditure, and fail closed on Redis accounting failures. The dedicated worker-crash and Redis-restart integration tests are Tier 2. Release locks before network operations or sleep and move blocking local inference outside the event loop.
- Accept the runtime when tests cover cancellation, timeouts, retries, fallback, and the accounting invariants. Audit at least 25 overlapping requests across multiple workers from the mock-provider log under feasible configured quotas.

### Evaluation

- Maintain 22 optimization scenarios and 4 held-out scenarios. Track AI-assisted review separately from human approval. Keep holdout cases outside prompt and retrieval tuning and model selection.
- Evaluate retrieval independently before tuning the pipeline. Keep the evaluation judge fixed throughout each optimization run. Record cost per answer, p50 and p95 latency, and raw and final hallucination rates. Use verified gold citations and report actual measurements.
- Calculate initial quality as `Q = 0.6 × key-point recall + 0.2 × relevant gold citation coverage + 0.2 × scenario-specific correctness`.

| Initial acceptance target | Threshold |
| --- | --- |
| Quality | ≥ 0.80 |
| Final hallucination rate | ≤ 0.05 |
| Valid response schemas | 100% |
| Successful full-set evaluation requests | 100% |

Retrieval recall@10 remains a retrieval diagnostic, not a submission quality gate. The original assignment's acceptance checklist governs submission.

### Optimizer-lite

1. Evaluate a configurable reference combination after budget and quota preflight.
2. Try single-stage substitutions with stage-local proxy metrics on a representative subset.
3. Combine the cheapest passing substitutions and retain the reference for comparison.
4. Evaluate finalists on the full optimization set. Allow at most one corrective backtracking pass if the combined candidate fails and budget remains.
5. Select the cheapest fully evaluated configuration that satisfies the quality gates.

Use versioned stage-level caching and disable fallback during optimization. Skip candidates are Tier 2, and diversity candidates are out of scope. Include judge expenditure in the search budget and report actual search expenditure separately from projected deployment costs. Write `reports/optimize.csv` and `before_after.json` with actual results. Write `config/selected.yaml` only for a feasible selection and preserve an existing selection if the search finds none.

Use the required CLI invocation below.

```text
optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

### HTTP API and Python SDK

| Endpoint | Contract |
| --- | --- |
| `POST /v1/plan` | Request contains `scenario` and optional `max_cost_usd`. Response contains `plan`, `not_allowed`, `open_questions`, and `usage`. |
| `GET /healthz` | Reports API liveness. |
| `GET /readyz` | Checks Redis, Qdrant, and the required knowledge index. |
| `GET /v1/usage` | Exposes budget and usage accounting for audit. |

| Object | Required fields |
| --- | --- |
| Plan item | `step`, `why`, `citations` |
| Not-allowed item | `what`, `alternative`, `citations` |
| Citation | `document`, `page`, `quote` |
| Open-question item | `question`, `why_unclear` |
| Usage | `cost_usd`, `input_tokens`, `output_tokens`, `latency_ms`, and `models` by step |
| Error | Structured JSON with `error.type` and `error.message`. Retryability metadata is permitted. |

The SDK must install independently with `pip install ./client`. Provide sync and async clients, typed request and response models, typed exceptions, and independent tests. Apply conservative retries. Budget-exceeded errors must fail immediately. Avoid replaying ambiguous requests that could duplicate spend. Acceptance requires API contract tests and an independently installed SDK that passes its own tests.

### Deployment and repository safety

- Start the API, Redis, and Qdrant with `docker compose up`. Run ingestion in a separate job and use an optional Compose test profile for the mock provider.
- Package the local index and embedding artifacts only where redistribution is permitted. Preserve the original documents and keep raw, processed, reference, and restricted evaluation files local. Use the ignored `eval/` directory for local evaluation data and `drafts/` or `reports/restricted/` for restricted drafts. Review any proposed ignore exception after permission is established.
- Accept deployment when a reproducible Compose startup can pass the readiness check and integration tests with the approved local artifacts and provider configuration.

## Implementation phases

| Phase | Deliverable |
| --- | --- |
| 0 | Regulatory corpus intelligence, document inventory, extraction assessment, amendment discovery, and initial manually verified gold scenarios. |
| 1 | Python project initialization, shared schemas, configuration, and testing foundation. |
| 2 | Page-aware ingestion, chunking, dense and sparse indexing in Qdrant, and index manifest. |
| 3 | Hybrid retrieval, amendment expansion, and independent retrieval evaluation. |
| 4 | Model registry, OpenAI-compatible and Anthropic adapters, mock provider, and gateway foundation. |
| 5 | Scenario analyzer, compliance planner, deterministic citation validator, batched semantic verifier, and a working end-to-end vertical slice. |
| 6 | Atomic budget accounting, RPM and TPM limiting, retries, fallback, deadlines, and concurrency tests. |
| 7 | Full gold dataset, fixed judge, evaluation runner, and metrics. |
| 8 | Stage caching, optimizer-lite, and selection reports. |
| 9 | Final REST API contract and installable sync and async Python SDK. |
| 10 | Permitted real-model experiments, mandatory integration tests, Docker Compose, and reproducibility. |
| 11 | Held-out evaluation, README, a PDF write-up of at most two pages, submission audit, and technical walkthrough preparation. |

## Items to confirm

- Obtain the official assignment PDF and reconcile the grading rubric, prescribed deliverables and filenames, submission channel, deadline, and any special API, SDK, evaluation, or deployment rules with this plan.
- Confirm corpus and derivative redistribution rights, the scope of any permission to send excerpts to a model provider, and availability and limits of candidate free tiers before use.
- Preserve the converted-PDF page anchors and recorded conversion settings from completed ingestion.
