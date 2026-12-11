# Nubra Compliance Planner architecture

This page is a compact architecture reference. The [canonical HLD](HLD.md) documents runtime modes, evidence handling, safeguards, evaluation, and delivery boundaries.

## Request path

```mermaid
flowchart TD
    Client[User, Swagger UI, or Python SDK] --> API[FastAPI API]
    API --> Graph[LangGraph workflow]
    Graph --> Analyzer[Scenario analyzer]
    Analyzer --> Search[Hybrid retrieval]
    Search --> Resolve[Amendment and conflict resolver]
    Resolve --> Planner[Compliance planner]
    Planner --> Validate[Citation validator]
    Validate --> Verify[Semantic verifier]
    Verify -->|Pass| Build[Response builder]
    Verify -->|Correction needed| Repair[One bounded repair]
    Repair --> Build
```

This is the default `PLANNER_MODE=retrieval` path. Optional `full_context` mode supplies eligible current passages directly and disables planner repair.

## Offline index path

```mermaid
flowchart TD
    Source[Supplied SEBI / NSE documents] --> Extract[Extraction and OCR review]
    Extract --> Chunk[Page-aware chunking]
    Chunk --> Vectors[Dense and sparse embeddings]
    Vectors --> Qdrant[(Qdrant)]
```

## Component responsibilities

| Component | Responsibility |
| --- | --- |
| Qdrant | Named dense and BM25 sparse vectors, hybrid retrieval, and indexed source metadata. |
| Redis | Atomic global budget accounting and distributed rolling-window RPM/TPM. Expired or ambiguous reservations remain uncertain; Redis failure blocks inference. |
| Model Gateway | Provider protocol adapters, model configuration, rate admission, spend reservation, retries, timeouts, fallback, and attempt-level usage. |
| Evaluation and optimizer | Fixed-judge scoring of the 22-case optimization set; reference, per-stage sweeps, combination, and finalist selection. Holdout stays outside tuning. |

## Trust boundaries

The supplied documents are the regulatory source. Source IDs, page numbers, trusted quotation text, status, and amendment scope come from the evidence store and resolver. User scenarios, retrieved text, and generated output are treated as untrusted data. Citation validation runs before semantic verification; unsupported content is removed or surfaced as an open question. No model-generated citation metadata overrides trusted source metadata.
