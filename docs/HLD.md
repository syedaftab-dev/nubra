# Nubra Compliance Planner — High-Level Design

**Status:** Revised delivery baseline (10 December 2026). Retains Claude's frozen v2 architecture, with a reduced Tier 1 optimizer and explicit delivery cut lines. Implementation results are distinguished from planned functionality.

**Submission deadline:** Sunday, 13 December 2026, exact time and timezone as stated in HR's email.

## Objectives

- Answer business scenarios using only the supplied SEBI/NSE corpus, with plan, not_allowed, open_questions and verifiable citations.
- Switch OpenAI-compatible and Anthropic Messages models through configuration; select models per stage automatically under a search budget.
- Support 25 concurrent requests with shared budget accounting, RPM/TPM limits, bounded retries and fallback.
- Provide a typed sync/async Python SDK, reproducible evaluation and one-command Docker Compose setup.

## Delivery priorities and cut line

| Tier | Scope | Delivery rule |
|---|---|---|
| **1 — Must ship (Thu–Sat, Dec 10–12)** | Offline ingest → Qdrant hybrid retrieval with `amendments.yaml` annotation; analyzer, planner, batched verifier including gap probe, OCR-aware quote validator and one repair maximum; HTTPX OpenAI/Anthropic adapters, explicit attempt loop, deadlines, backoff and fallback; Redis Lua global ledger and sliding-window RPM/TPM, in-process request cap and fail-closed behavior; mock provider and 25–100 overlapping requests across multiple workers, audited from mock log; eval runner with fixed judge, 22 optimization + 4 held-out scenarios; optimizer-lite (reference → per-stage sweep → combine → finals), search budget cap, `selected.yaml`, `optimize.csv`, `before_after.json`; API/error contract, `/healthz`, `/readyz`, `/v1/usage`; typed sync/async SDK, exceptions and tests; Compose, `.env.example`, README and two-page PDF. | Mandatory functionality and measured evidence before optional work. |
| **2 — Conditional** | Worker-crash expiry test; Redis-restart test; corpus map in analyzer prompt; skip candidates in optimizer; daily quota enforcement if free-tier caps require it. | Only if Tier 1 is green by Saturday evening, Dec 12. |
| **3 — Out of scope** | FlashRank; `/metrics`; cooldown sharing beyond a simple key; optimizer diversity candidates; GitHub Actions. | Out of scope for this submission. |

**Hard cut line:** If Tier 1 is not green by Saturday evening (Dec 12), drop Tier 2 entirely. Do not start Tier 3. Use Sunday, Dec 13, for finishing mandatory defects, final verification, packaging and submission before HR's actual cutoff. Do not misrepresent an unmet gate as passing.

**Tier 1 green** means the cited-plan pipeline runs end to end; both adapter contracts work; Redis-backed budget and RPM/TPM invariants pass multi-worker mock-log audits with at least 25 overlapping requests; evaluation produces actual quality, hallucination, cost and latency metrics; optimizer-lite completes a budget-capped run with honest artifacts (and no false selection if infeasible); API/SDK and fresh Compose startup are tested; README and two-page write-up are ready. Report any unmet quality thresholds explicitly. Keep extension seams for deferred work without implementing it prematurely.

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
    VER -->|repair once if affordable| REPAIR[Bounded repair and revalidation]
    REPAIR --> OUT
    VER -->|unsupported or no affordable repair| OUT
    OUT --> API
    R --> Q[(Qdrant dense and sparse index)]
    RES --> REG[Reviewed amendment registry]
    V --> SRC[Trusted source passages]
    VER --> Q
    A --> GW[Custom HTTPX model gateway]
    P --> GW
    VER --> GW
    REPAIR --> GW
    GW --> RED[(Redis / Lua: global ledger and sliding-window limiter)]
    GW --> OAI[OpenAI-compatible endpoints]
    GW --> ANT[Anthropic Messages endpoints]
    RAW[16 supplied source documents] --> QA[Offline conversion and page QA]
    QA --> SRC
    QA --> CH[Page-aware LangChain Documents and splitters]
    CH --> EMB[FastEmbed dense + BM25 sparse]
    EMB --> Q
    GOLD[22 reviewed evaluation scenarios] --> EV[Evaluation runner + fixed judge]
    EV --> G
    EV --> GW
    OPT[Optimizer-lite] --> EV
    OPT --> CACHE[Versioned local experiment cache]
    OPT --> SELECT[selected.yaml]
    OPT --> REP[optimize.csv and before_after.json]
    SELECT -. serving configuration .-> GW
    HOLD[4 held-out scenarios] -->|final evaluation only| EV
```

## Offline ingestion

1. Preserve source files and SHA-256 hashes. Inventory the 14 PDFs (596 physical pages) and 2 DOCX files; use documented converted-PDF pagination for Word only after conversion is checked.
2. Render/OCR priority pages offline and compare against the PDF text layer; preserve the actual machine-readable page-QA report. OCR differences flag human review, not automatic truth. Preserve original and trusted corrected text with provenance (`text_source`). On flagged pages use the visually supported OCR/corrected text for quotation checks, not the known misleading hidden layer. Quarantine unresolved unreliable passages. Report actual QA coverage; exhaustive comparison is not claimed.
3. Identify historical footnotes, revision-marked text, tables and applicable clauses. Unresolved revision-marked text must not be treated as current rules. The amendment registry records reviewed relationships and their provenance. Pending/unverified entries are advisory, not authoritative replacements.
4. Use LangChain Core `Document` and text splitters for page-aware chunks; keep stable IDs and exact source text for quote validation.
5. FastEmbed BGE-small dense embeddings and Qdrant BM25 sparse vectors; Qdrant native RRF. Use deterministic point IDs, source and index hashes, versioned manifest, idempotent ingestion.
6. Benchmark dense/sparse/hybrid recall@10. Aim for recall@10 >= 0.8; report real measurements. Improve evidence coverage using scenario decomposition, multi-query retrieval and page diversity during pipeline integration. FlashRank is outside the delivery scope.

## Online RAG pipeline

- **Analyze:** decompose scenario into elements and targeted queries (at most 8 total); use unknowns instead of inventing facts. Analyzer runs in Tier 1; a corpus map and optimizer skip candidate are Tier 2.
- **Retrieve:** per-query hybrid retrieval, merge and deduplicate; retain evidence coverage across elements. Start with 6–8 selected chunks; amendment and gap-probe evidence may require extra context within limits.
- **Resolve:** use `amendments.yaml` to annotate and expand linked amendment evidence; annotate operative, amended, historical and ambiguous passages. Effective date from `AS_OF_DATE`; never use newest-date-only logic. Apply authority and scope, including circular precedence over conflicting FAQs.
- **Plan:** prompt for structured JSON using evidence IDs and short verbatim quotes. Use raw strings and Pydantic, not LangChain chat wrappers or output parsers.
- **Validate:** evidence membership, trusted source quotation (6–40 words; use trusted OCR/corrected text on flagged pages), correct applicability, and all scenario elements covered. Build output document/page metadata in code.
- **Verify:** before invoking the verifier, retrieve up to 3 candidate passages for each open question and attach them with provenance to the verifier input. In one batched verifier call, assess claim support and whether the retrieved gap evidence settles each open question. No separate gap-probe LLM stage or extra per-question model calls. Verifier runs in Tier 1; skipping is a Tier 2 optimizer candidate only if full evaluation passes.
- **Repair:** at most one pipeline repair using the planner model; revalidate repaired claims, with bounded batched semantic rechecking of changed claims where required; drop or abstain when support cannot be established within the remaining budget/deadline. Never perform a second repair. Budget/deadline exceptions propagate as typed errors. Bound schema re-asks, retries and graph recursion.
- **Assemble:** `plan`, `not_allowed`, `open_questions`, `usage`; indicate relied-on document for conflicts in the relevant `why`. No unsupported compliance conclusions.

LangGraph only in the graph builder; nodes are plain async functions. Compile once per worker. Per-run immutable model selection, request context and deadlines; no global mutation or checkpointer.

## Model gateway and distributed accounting

Every real LLM attempt, including judge and repair calls, flows through the same gateway. Model registry reads YAML and arbitrary environment-variable key names. Normalize both OpenAI-compatible and Anthropic Messages APIs. Missing keys disable the corresponding model with a warning. Support model-specific output-cap parameter and compatible optional params without permitting overrides of safety invariants.

Execution: deadline check -> sliding-window admission -> reserve -> provider call -> reconcile in finally/shield -> retry/fallback or typed failure. No lock held over network/sleep. Rate admission is shared across workers using Redis time and Lua. Respect configured RPM/TPM, explicit attempt deadlines, backoff and Retry-After. Daily quota enforcement and provider-specific reset policies are deferred; do not enable a model for a run that would exceed known daily allowances, and stop on daily-cap exhaustion. A simple cooldown key may be added if needed; shared cooldown machinery beyond that is Tier 3. Skip unaffordable or deadline-incompatible models. Fallback disabled during optimize. Distinguish config switching, offline selection and runtime fallback.

Global budget is in Redis, per-request cap in process (request remains on one worker). Track confirmed, uncertain and reserved spend in integer micro-USD. Atomic global admission; expiration moves reservations to uncertain, never refunds them. Reconciliation is idempotent. Definitive pre-execution rejection may release reservations; ambiguous post-dispatch failures consume reservations conservatively. Redis unavailable -> fail closed. Document pricing/token-estimation assumptions; arbitrary provider bills cannot be guaranteed with unproven token bounds. Use notional tariffs for free-tier comparisons, labeled separately from actual charges.

## Evaluation and optimizer-lite

22 optimization scenarios (8 general, 5 prohibited, 4 unsettled, 3 amended, 2 adversarial), plus 4 held-out. Gold evidence has undergone AI-assisted source review; independent human verification remains incomplete and is tracked separately. Never put gold answers or citations into the serving prompts or knowledge index. Reserve holdout scenarios for final evaluation, not tuning or optimization. Fixed judge, deterministic checks, `judge_independent` flag. Q = 0.6 key-point recall + 0.2 relevant gold citation coverage + 0.2 scenario-specific correctness; renormalize nonapplicable metrics. Full-set gates: quality >= configured minimum (default 0.8), hallucination <= 0.05, valid schemas and successful requests. Measure raw/final hallucination, p50/p95 latency and cost.

Optimizer-lite (Tier 1): preflight cost and available quota -> highest-priced reference heuristic -> per-stage sweeps (analyzer recall@K; verifier F1/gap-probe agreement; planner quality on a stratified subset) -> combine cheapest passing stage substitutions -> full-set finalist evaluation. Retain the reference as a comparison candidate; if the combined configuration fails, allow at most one corrective backtracking pass, subject to budget. Select the cheapest fully evaluated combination meeting all gates. No skip or diversity candidates in Tier 1; no further backtracking. Reserve finalist budget before exploration; the hard search budget includes judge, retries and all other calls. Disable fallback during evaluation of candidates. Reuse successful stage outputs/usage/latency keyed by stage, model config, prompt, input, schema and index hashes as needed to control cost. Cache hits reduce search expenditure, not projected uncached runtime cost. Keep experiment cache off in serving. Log every attempted trial and failure; atomic `selected.yaml` write only for a feasible selection; preserve a prior valid selection if infeasible. Save `reports/optimize.csv` and `before_after.json` with actual outcomes, including explicit infeasibility if applicable. If resuming a run, use its original accounting namespace, not a fresh budget. Advanced search and reset policies are deferred.

## API, SDK and deployment

- POST `/v1/plan` with `scenario` and optional `max_cost_usd`; return assignment-defined plan, not_allowed, open_questions, usage (cost, input/output tokens, latency, actual models by step).
- All errors structured; 422 invalid request, 402 budget exceeded, 429 quota/overload, 502 upstream, 503 unavailable, 504 timeout. Override default error responses. Retryable flag only for known safe retries.
- `/healthz`, `/readyz`, `/v1/usage` for status and audit. Logs use request IDs, stage, attempts, model IDs and usage; no secrets or raw sensitive payloads.
- Installable `pip install ./client`; typed sync and async SDK, typed exceptions, tests; no server imports. No automatic retries of ambiguous expensive POSTs.
- Compose: `api`, `qdrant`, `redis`, one-shot idempotent ingest; mock provider/test profile. Publish API port only. Mount config and env_file; pin versions; persistent volumes and documented budget persistence. Automated reset policies are deferred; never reset spend silently. Default resource-conscious worker count, test multiple workers against mock. Readiness depends on correct index and accounting.

## Proof and boundaries

Tier 1 tests: both provider shapes and config-only additions; quote/coverage/amendment checks; zero calls for unaffordable requests; 25–100 overlapping requests across multiple workers with strict RPM/TPM audit from mock-provider logs; retries, fallback, cancellation, Redis-unavailable fail-closed behavior and ledger reconciliation across successful and failed requests; optimizer synthetic selection and infeasibility; independent SDK install; fresh Compose startup. Reservation expiry-to-uncertain semantics remain mandatory accounting behavior; the dedicated worker-crash and Redis-restart integration tests are Tier 2. Separate mock reliability results from real-model quality/cost. No paid mandatory service, serving response cache, RAGAS, Locust, CI or tracing in the critical path. Keep interfaces for optional quota, cooldown and optimizer extensions without building them now.

## Current blockers and assumptions

Reported implementation state as of Dec 10 (from Codex completion reports, not an independent inspection of the local repository):

- Tasks #001–#003 completed. Docker, Redis and Qdrant connectivity was demonstrated with two Uvicorn workers and 38 tests passing after ingestion. Task #004 added the two HTTPX adapters, registry, synthetic probes, and single-process budget and quota implementations. Redis-backed gateway enforcement is still a delivery requirement.
- 16 documents, 600 physical pages including converted DOCX, 1,267 indexed chunks; `nubra_regulatory` alias published. Initial ingestion 564.15 s; unchanged rerun 5.76 s. `/healthz` and `/readyz` reported 200 after index publication. Full serving readiness must also check accounting once the gateway is integrated.
- Retrieval macro recall@10: dense 45.1%, sparse 59.9%, hybrid 58.0%; separate page-diverse hybrid experiment 61.7%. Target 80% remains unmet. Keep these baselines and measure improvement during pipeline integration.
- OCR comparison covered 12 of 600 pages. The other 588 have not undergone OCR comparison. OCR override human review, amendment verification and complex table handling remain incomplete. Do not claim otherwise.
- Evaluation: 22 optimization and 4 holdout scenarios source-reviewed with AI assistance; independent human review is not complete. No final answer quality or optimizer result established yet.
- The OpenRouter free-tier key passed account verification, and Flint returned a schema-valid synthetic response with reported usage. Provider-specific limits and permissions remain incomplete. See the [gateway verification results](gateway.md). Confirm permission to redistribute and transmit source passages before publishing or using external inference.

Deadline: Sunday, Dec 13, 2026, time per HR email (not supplied here). The Saturday evening cut line governs optional work. Prioritize the complete Tier 1 vertical slice and measured submission evidence.
