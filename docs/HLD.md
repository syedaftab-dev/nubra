# Nubra Compliance Planner — High-Level Design

**Status.** Task #002 adopts the frozen v2 architecture and optimizer v3. This document describes the implementation design.

## Objectives

- Answer business scenarios using only the supplied SEBI/NSE corpus, with plan, not_allowed, open_questions and verifiable citations.
- Switch OpenAI-compatible and Anthropic Messages models through configuration; select models per stage automatically under a search budget.
- Support 25 concurrent requests with shared budget accounting, RPM/TPM limits, bounded retries and fallback.
- Provide a typed sync/async Python SDK, reproducible evaluation and one-command Docker Compose setup.

## System architecture

```mermaid
flowchart TD
    SDK[Sync / Async SDK] --> API[FastAPI workers]
    REST[REST / Swagger] --> API
    API --> G[Thin LangGraph workflow]
    G --> A[Analyze scenario elements]
    A --> R[Hybrid retrieve]
    R --> RES[Resolve amendments and applicability]
    RES --> P[Plan]
    P --> V[Validate quotes, citations and coverage]
    V --> VER[Batch verify and gap probe]
    VER -->|supported| OUT[Assemble response and usage]
    VER -->|repair once if affordable| P
    VER -->|unsupported after repair| OUT
    OUT --> API
    R --> Q[(Qdrant dense and sparse index)]
    RES --> REG[Reviewed amendment registry]
    V --> SRC[Trusted source passages]
    VER --> Q
    A --> GW[Custom HTTPX model gateway]
    P --> GW
    VER --> GW
    GW --> RED[(Redis / Lua: global ledger, limiter, cooldowns)]
    GW --> OAI[OpenAI-compatible endpoints]
    GW --> ANT[Anthropic Messages endpoints]
    RAW[16 supplied source documents] --> QA[Offline conversion and page QA]
    QA --> SRC
    QA --> CH[Page-aware LangChain Documents and splitters]
    CH --> EMB[FastEmbed dense + BM25 sparse]
    EMB --> Q
    GOLD[22 optimization scenarios] --> EV[Evaluation runner + fixed judge]
    EV --> G
    EV --> GW
    OPT[Optimizer v3] --> EV
    OPT --> CACHE[Versioned local experiment cache]
    OPT --> SELECT[selected.yaml]
    OPT --> REP[optimize.csv and before_after.json]
    SELECT -. serving configuration .-> GW
    HOLD[4 held-out scenarios] -->|final evaluation only| EV
```

## Offline ingestion

1. Preserve source files and SHA-256 hashes. Inventory the 14 PDFs (596 physical pages) and 2 DOCX files; use documented converted-PDF pagination for Word only after conversion is checked.
2. Render/OCR pages offline and compare against the PDF text layer; write `page_qa.csv`. OCR differences flag human review, not automatic truth. Preserve original and trusted corrected text with provenance (`text_source`).
3. Identify historical footnotes, revision-marked text, tables and applicable clauses. Exclude historical footnotes and revision-marked text from operative evidence. Only human-approved amendment edges may invalidate evidence.
4. Use LangChain Core `Document` and text splitters for page-aware chunks; keep stable IDs and exact source text for quote validation.
5. FastEmbed BGE-small dense embeddings and Qdrant BM25 sparse vectors; Qdrant native RRF. Use deterministic point IDs, source and index hashes, versioned manifest, idempotent ingestion.
6. Benchmark dense/sparse/hybrid recall@10. Optional FlashRank only if it improves recall by at least 5 percentage points under the agreed benchmark. Aim for recall@10 >= 0.8; report real measurements.

## Online RAG pipeline

- **Analyze:** decompose scenario into elements and targeted queries (at most 8 total); use unknowns instead of inventing facts. Analyzer may be skipped as an optimizer candidate.
- **Retrieve:** per-query hybrid retrieval, merge and deduplicate; retain evidence coverage across elements. Start with 6–8 selected chunks; amendment and gap-probe evidence may require extra context within limits.
- **Resolve:** expand linked amendment evidence; annotate operative, amended, historical and ambiguous passages. Effective date from `AS_OF_DATE`; never use newest-date-only logic. Apply authority and scope, including circular precedence over conflicting FAQs.
- **Plan:** prompt for structured JSON using evidence IDs and short verbatim quotes. Use raw strings and Pydantic, not LangChain chat wrappers or output parsers.
- **Validate:** evidence membership, trusted source quotation (6–40 words), correct applicability, and all scenario elements covered. Build output document/page metadata in code.
- **Verify:** batch claim support; for open questions retrieve top 3 candidate passages and check whether they settle the gap. Verifier may be a skip candidate only if full evaluation passes.
- **Repair:** at most one pipeline repair using the planner model; revalidate repaired claims, and drop or abstain on unsupported claims. Budget/deadline exceptions propagate as typed errors. Bound schema re-asks, retries and graph recursion.
- **Assemble:** `plan`, `not_allowed`, `open_questions`, `usage`; indicate relied-on document for conflicts in the relevant `why`. No unsupported compliance conclusions.

LangGraph only in the graph builder; nodes are plain async functions. Compile once per worker. Per-run immutable model selection, request context and deadlines; no global mutation or checkpointer.

## Model gateway and distributed accounting

Every real LLM attempt, including judge and repair calls, flows through the same gateway. Model registry reads YAML and arbitrary environment-variable key names. Normalize both OpenAI-compatible and Anthropic Messages APIs. Missing keys disable the corresponding model with a warning. Support model-specific output-cap parameter and compatible optional params without permitting overrides of safety invariants.

Execution: deadline check -> sliding-window admission -> reserve -> provider call -> reconcile in finally/shield -> retry/fallback or typed failure. No lock held over network/sleep. Rate admission is shared across workers using Redis time and Lua. Respect RPM/TPM, optional daily limits, provider reset policies and shared cooldowns. Skip unaffordable or deadline-incompatible models. Fallback disabled during optimize. Distinguish config switching, offline selection and runtime fallback.

Global budget is in Redis, per-request cap in process (request remains on one worker). Track confirmed, uncertain and reserved spend in integer micro-USD. Atomic global admission; expiration moves reservations to uncertain, never refunds them. Reconciliation is idempotent. Definitive pre-execution rejection may release reservations; ambiguous post-dispatch failures consume reservations conservatively. Redis unavailable -> fail closed. Document pricing/token-estimation assumptions; arbitrary provider bills cannot be guaranteed with unproven token bounds. Use notional tariffs for free-tier comparisons, labeled separately from actual charges.

## Evaluation and optimizer v3

22 optimization scenarios (8 general, 5 prohibited, 4 unsettled, 3 amended, 2 adversarial), plus 4 held-out. All gold evidence must be human reviewed; no holdout in prompts, retrieval or optimization. Fixed judge, deterministic checks, `judge_independent` flag. Q = 0.6 key-point recall + 0.2 relevant gold citation coverage + 0.2 scenario-specific correctness; renormalize nonapplicable metrics. Full-set gates: quality >= configured minimum (default 0.8), hallucination <= 0.05, valid schemas and successful requests. Measure raw/final hallucination, p50/p95 latency and cost.

Optimizer: preflight cost and quota -> highest-priced reference heuristic -> stage-local sweeps (analyzer recall@K; verifier F1/gap-probe agreement; planner quality on stratified subset) -> combine cheap passing substitutions and diversity candidates -> full-set evaluation and bounded backtracking -> cheapest passing fully evaluated combination. Reserve finalist budget before exploration; budget cap applies to judge and all calls. Cache successful stage outputs/usage/latency using stage, model config, prompt, input, schema and index hashes. Cache hits reduce search expenditure, not projected uncached runtime cost. Keep experiment cache off in serving. Log every trial/skip/failure; atomic selected.yaml write; preserve previous valid selection if infeasible. Save optimize.csv and before_after.json. Resume with the same search accounting namespace, not a fresh budget.

## API, SDK and deployment

- POST `/v1/plan` with `scenario` and optional `max_cost_usd`; return assignment-defined plan, not_allowed, open_questions, usage (cost, input/output tokens, latency, actual models by step).
- All errors structured; 422 invalid request, 402 budget exceeded, 429 quota/overload, 502 upstream, 503 unavailable, 504 timeout. Override default error responses. Retryable flag only for known safe retries.
- `/healthz`, `/readyz`, `/v1/usage` for status and audit. Logs use request IDs, stage, attempts, model IDs and usage; no secrets or raw sensitive payloads.
- Installable `pip install ./client`; typed sync and async SDK, typed exceptions, tests; no server imports. No automatic retries of ambiguous expensive POSTs.
- Compose: `api`, `qdrant`, `redis`, one-shot idempotent ingest; mock provider/test profile. Publish API port only. Mount config and env_file; pin versions; persistent volumes and documented budget reset. Default resource-conscious worker count, test multiple workers against mock. Readiness depends on correct index and accounting.

## Proof and boundaries

Tests: both provider shapes and config-only additions; quote/coverage/amendment checks; zero calls for unaffordable requests; RPM/TPM audit from mock logs; 25+ overlapping requests, retries, fallback, cancellation, worker crash expiry and Redis fail-closed; ledger reconciles successful and failed request usage; optimizer synthetic selection and infeasibility; independent SDK install; fresh Compose startup. Separate mock reliability results from real-model quality/cost. No paid mandatory service, serving response cache, RAGAS, Locust, CI or tracing in critical path. Metrics and reranking optional.

## Current blockers and assumptions

Corpus drafts are not approved gold. Page QA is incomplete; DOCX converted pagination, historical/revision text and conflict scope require review. Verify Docker daemon and account-specific provider quotas. Confirm permission to redistribute and transmit source passages before publishing or using external inference. Deadline Dec 11, 2026 18:00 IST; internal submission 16:00 IST. Prioritize working vertical slice, gateway reliability, eval/optimizer, SDK and submission evidence over optional features.
