# Nubra Compliance Planner — High-Level Design

**Status:** Canonical design and implementation overview, updated December 11, 2026.

## Purpose

The service accepts a business scenario and returns a structured compliance plan, prohibited actions with alternatives, unresolved questions, source quotations, and per-stage usage. Regulatory support comes only from the supplied SEBI/NSE corpus. Source metadata and reviewed applicability rules remain authoritative over model-generated citations.

## Serving architecture

The default `retrieval` planner mode uses the following pipeline. LangGraph connects independently testable async functions and is compiled once for each worker.

```mermaid
flowchart TD
    Client[User, Swagger UI, or Python SDK] --> API[FastAPI API]
    API --> Workflow[LangGraph workflow]
    Workflow --> Analyzer[Scenario analyzer]
    Analyzer --> Retrieval[Hybrid retrieval: dense and sparse]
    Retrieval --> Resolver[Amendment and conflict resolution]
    Resolver --> Planner[Compliance planner]
    Planner --> Validator[Citation and coverage validator]
    Validator --> Verifier[Batch semantic verifier]
    Verifier -->|Supported| Builder[Response builder]
    Verifier -->|Needs correction| Repair[At most one repair and revalidation]
    Repair --> Builder
    Builder --> Response[Assignment JSON response]
```

`PLANNER_MODE=full_context` is an explicit alternate path. It supplies all eligible current chunks, uses short evidence IDs, and bypasses retrieval context caps. It retains amendment annotation and citation validation, uses one planner attempt, and disables planner repair. The default remains `retrieval`.

## Offline ingestion

```mermaid
flowchart TD
    Sources[Supplied SEBI / NSE documents] --> Extract[Text extraction and OCR review]
    Extract --> Chunk[Page-aware chunking]
    Chunk --> Embed[Dense and sparse embeddings]
    Embed --> Index[(Qdrant index)]
```

Ingestion runs separately from API workers. Versioned index artifacts preserve corpus hashes, embedding settings, stable source/page metadata, trusted quotation text, and dense and sparse vectors. Compatible artifacts avoid regenerating embeddings; missing or incompatible artifacts use full ingestion. Publication is validated before the Qdrant alias is switched.

## Supporting components

- **Qdrant** stores named dense and BM25 sparse vectors and supports hybrid retrieval with reciprocal-rank fusion. The default profile selects 12 sparse, page-diverse passages; the earlier analyzer-RRF profile remains configurable.
- **Redis** coordinates the global spend ledger and strict rolling-window RPM/TPM across workers using atomic Lua operations and Redis server time. Reservations move to uncertain expenditure on expiry or ambiguous post-dispatch outcomes. Redis failures fail closed. Per-request budget caps remain in process.
- **Model Gateway** adapts configured OpenAI-compatible Chat Completions and Anthropic Messages providers. It owns admission, reservation, dispatch, reconciliation, timeouts, bounded retries, and configured fallback. Every analyzer, planner, verifier, repair, and judge call uses the gateway. Full-context planner calls are single-attempt and spaced by a Redis-backed gate.
- **Evaluation and optimizer** evaluate the 22 optimization cases with deterministic citation checks and one fixed batched judge. Optimizer-lite evaluates a reference, stage-specific sweeps, a combined candidate, and fully evaluated finalists. It includes judge expenditure, disables runtime fallback, and allows at most one corrective backtracking pass. It writes `config/selected.yaml` only when a fully evaluated candidate passes all gates. The four holdout cases are excluded from tuning and selection.

## Evidence and applicability

Scenarios and retrieved passages are untrusted data. The analyzer identifies regulatory concerns; retrieval keeps element-to-evidence provenance; the amendment resolver annotates document status, effective dates, scope, and conflicts. Recency alone does not supersede an older rule. Unverified registry entries remain advisory. Quote-level scope anchors restrict amendment/conflict status to the affected span where confirmed. Historical footnotes and unresolved revision-marked passages cannot support operative claims.

The planner cites supplied evidence IDs and quotations. Deterministic validation checks evidence membership, quote matching, active status, applicability, scenario-element coverage, and citation structure. Document names and physical pages are assembled from trusted evidence metadata. A batched verifier checks claims and proposed alternatives; targeted gap-probe evidence is included in that same verifier call. Unsupported items are removed or reported as open questions. The normal retrieval path permits at most one repair; the full-context path does not repair.

## API and runtime modes

- `POST /v1/plan` accepts `scenario` and optional `max_cost_usd`. Its response contains `plan`, `not_allowed`, `open_questions`, and `usage`. `usage.models` is a list of `{step, model}` entries.
- `GET /healthz` reports liveness. `GET /readyz` checks Redis, Qdrant, the published knowledge index, and runtime prerequisites. `GET /v1/usage` reports confirmed, reserved, uncertain, and remaining budget plus known token totals.
- `PLAN_MODE=disabled` is the default. `mock` runs deterministic local fixtures with the real retrieval pipeline. `live` requires explicit processing approval; nonzero tariffs require billing approval, and an external evaluation judge requires separate evaluation approval.
- Compose starts the API, Redis, Qdrant, and the ingestion/bootstrap job. The standard service uses two workers; multi-worker execution requires both Redis implementations.

## Evaluation and acceptance

The frozen quality score is `Q = 0.6 × KP + 0.2 × GC + 0.2 × ST`, with the configured treatment of non-applicable components. The evaluation also checks valid response schemas and a final hallucination rate at or below 0.05; model selection requires quality at or above its configured threshold, default 0.80. Cost and p50/p95 latency are recorded. Mock inference and synthetic tariffs are reported separately from real-model outcomes.

Retrieval recall, evidence coverage, context size, and authority diagnostics are engineering measurements, not substitutes for assignment acceptance or answer-quality evaluation. Do not change gold labels or evaluation weights to improve a score. Holdout cases remain sealed from tuning and model selection.

## Delivery scope

Tier 1 is mandatory. If it is not green by Saturday evening, December 12, 2026, drop Tier 2. Tier 3 remains out of scope. Daily quotas and provider reset policies, shared cooldown machinery, worker-crash integration tests, optimizer skip candidates, and optimizer diversity candidates are deferred. Reservation expiry-to-uncertain behavior remains mandatory even though its dedicated crash test is deferred.

See the [project plan](project-plan.md), [engineering decisions](engineering-decisions.md), [gateway record](gateway.md), and [architecture overview](architecture.md) for concise operating details and recorded evidence.
