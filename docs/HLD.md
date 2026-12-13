# Nubra Compliance Planner — High-Level Design

**Status:** Canonical design and implementation overview, reviewed December 13, 2026.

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

`PLANNER_MODE=full_context` is an opt-in experimental path outside the checked-in serving selection. It supplies eligible chunks directly with short evidence IDs, bypasses retrieval context caps, retains amendment and citation checks, and runs without planner repair. Historical full-context scores are reported separately from retrieval results.

### Live model selection and fallback

The model registry defines provider routes, and the live runtime overlays `MODEL_SELECTED_PATH` (by default `config/selected.yaml`) on the base pipeline. The checked-in selection uses Gemini 3.8 Flash with planner prompt v1, Gemini Flash-Lite for the analyzer and verifier, and a fixed Groq GPT-OSS 120B judge. When the selected file is absent, the base configuration uses Flash-Lite for all serving stages with empty fallback chains.

The selected planner can fall back to Flash-Lite. The analyzer and verifier can fall back to Gemini 3.8. The gateway bounds retries and waits by the available request time and can move to a fallback after a quota denial. Repair stays with the model that produced the draft. The judge stays fixed, and controlled evaluation disables runtime fallback.

## Offline ingestion

```mermaid
flowchart TD
    Sources[Supplied SEBI / NSE documents] --> Extract[Text extraction and OCR review]
    Extract --> Chunk[Page-aware chunking]
    Chunk --> Embed[Dense and sparse embeddings]
    Embed --> Index[(Qdrant index)]
```

Ingestion runs separately from API workers. The one-shot Compose bootstrap validates the supplied corpus against its manifest, then reuses a compatible published collection or restores a compatible index artifact. It ingests the corpus when neither is available. The artifact preserves corpus hashes, embedding settings, stable source/page metadata, trusted quotation text, and vectors. Publication is validated before the Qdrant alias is switched.

## Supporting components

- **Qdrant** stores dense and BM25 sparse vectors. The default profile combines per-concern hybrid retrieval with a scenario-wide sparse search and selects up to 12 page-diverse chunks subject to the token budget. The earlier analyzer-RRF profile remains configurable.
- **Redis** coordinates the global spend ledger and rolling RPM/TPM across workers using atomic Lua operations and Redis server time. The limiter also enforces configured daily request caps, including the Gemini 3.8 cap with a Pacific calendar reset. Reservations move to uncertain expenditure on expiry or ambiguous post-dispatch outcomes. Redis failures fail closed. Per-request budget caps remain in process.
- **Model Gateway** adapts configured OpenAI-compatible Chat Completions and Anthropic Messages providers. It owns admission, reservation, dispatch, reconciliation, timeouts, bounded retries, and configured fallback. Every analyzer, planner, verifier, repair, and judge call uses the gateway. Full-context planner calls are single-attempt and spaced by a Redis-backed gate.
- **Evaluation and optimizer** use the 22 optimization cases with deterministic citation checks and a fixed judge. Optimizer-lite evaluates a reference, stage-specific sweeps, a combined candidate, and finalists, with at most one corrective backtracking pass. The separate `--saved-rag` path compares saved retrieval judgments without new model calls. It can write a complete baseline with `quality_bar_met: false` when no candidate qualifies. The four holdout cases are excluded from tuning and selection.

## Evidence and applicability

Scenarios and retrieved passages are untrusted data. The analyzer identifies regulatory concerns; retrieval keeps element-to-evidence provenance; the amendment resolver annotates document status, effective dates, scope, and conflicts. Recency alone does not supersede an older rule. Unverified registry entries remain advisory. Quote-level scope anchors restrict amendment/conflict status to the affected span where confirmed. Historical footnotes and unresolved revision-marked passages cannot support operative claims.

The planner cites supplied evidence IDs and quotations. Deterministic validation checks evidence membership, quote matching, active status, applicability, scenario-element coverage, and citation structure. Document names and physical pages are assembled from trusted evidence metadata. A batched verifier checks claims and proposed alternatives alongside targeted gap evidence. The retrieval path permits one repair generation call and checks proposed replacements before returning them. If repair generation fails with a recoverable provider or output error, the API returns the already verified items with `X-Nubra-Repair: skipped`. Unsupported items are removed or reported as open questions.

## API and runtime modes

- `POST /v1/plan` accepts `scenario` and optional `max_cost_usd`. Its response contains `plan`, `not_allowed`, `open_questions`, and `usage`. `usage.models` is a list of `{step, model}` entries.
- `GET /healthz` reports liveness. `GET /readyz` checks Redis, Qdrant, the published knowledge index, and runtime prerequisites. `GET /v1/usage` reports confirmed, reserved, uncertain, and remaining budget plus known token totals.
- Direct application settings default to `PLAN_MODE=disabled`. Compose and `.env.example` default to `live`, which requires explicit processing approval. Nonzero tariffs require billing approval, and an external evaluation judge requires separate evaluation approval. `mock` uses deterministic local fixtures with real retrieval.
- Compose starts the API, Redis, Qdrant, and the bootstrap job. Use HTTP 200 from `/readyz` to confirm the published index and runtime prerequisites are available. Compose defaults to two workers, a 600-second request deadline, and a 500-second per-admission rate-limit queue allowance. Multi-worker planning requires Redis budget accounting and rate limiting.

## Evaluation and acceptance

The frozen quality score is `Q = 0.6 × KP + 0.2 × GC + 0.2 × ST`, with renormalization when GC is inapplicable. Qualification checks schema validity, final hallucination at or below 0.05, and the quality threshold, default 0.80. The saved Gemini 3.8 v1 retrieval run qualified at **Q 0.8013** on 22/22 judged scenarios. Hallucination was **8.96% before and 1.54% after** verification and repair. Prompts were tuned on the same split. [Saved evaluation](../reports/final_results.md)

The **63.27s** startup result is a fresh-volume retest with cached build layers. The separate Flash-Lite-only burst returned **25/25 HTTP 200**, with five responses containing zero plan steps. P50/P95 was **245.47s / 368.28s**, and the run took **372.0s**. Latency was dominated by quota queueing. The burst measured Flash-Lite HTTP completion. Gemini 3.8 answer quality comes from the separate retrieval evaluation. [Startup measurements](../reports/fast_start.md) · [Load audit](../reports/writeup_inputs.md#25-parallel-live-test-flash-lite-pipeline)

Retrieval recall, evidence coverage, context size, and authority diagnostics are engineering measurements, not substitutes for assignment acceptance or answer-quality evaluation. Do not change gold labels or evaluation weights to improve a score. Holdout cases remain sealed from tuning and model selection.

## Delivery scope

The project plan records the original tier priorities. Current serving behavior includes reservation expiry to uncertain spend and the configured daily request caps described above. Historical retrieval sweeps, full-context trials, and diagnostic notes are reference material. [Archived reports](../reports/archive/)

See the [project plan](project-plan.md), [engineering decisions](engineering-decisions.md), [gateway record](gateway.md), and [architecture overview](architecture.md) for concise operating details and recorded evidence.
