# Nubra Compliance Planner architecture

The planned service is a modular monolith with one Uvicorn worker. The API and optimizer share a compliance pipeline and model gateway. Indexing and independent retrieval evaluation run locally as CLI commands. The Python SDK is installed separately and talks to the service over HTTP.

```mermaid
flowchart TD
    Client["HTTP caller or Python SDK"] --> API["FastAPI · POST /v1/plan"]
    Eval["Evaluation and optimization CLI"] --> Analyze
    API --> Analyze
    Analyze["Scenario analyzer"] --> Retrieve["Local hybrid retrieval · lexical and dense search"]
    Retrieve --> Expand["Amendment-aware evidence expansion"]
    Expand --> Plan["Compliance planner"]
    Plan --> Cite["Deterministic citation validation"]
    Cite --> Verify["Batched claim verification"]
    Verify --> Build["Structured response builder"]
    Build --> Output["JSON response or evaluation input"]

    Corpus["Supplied regulatory corpus"] --> Ingest["Local extraction, chunking, and indexing CLI"]
    Ingest --> Index["SQLite FTS5, NumPy vectors, and index manifest"]
    Index --> Retrieve
    Amendments["Manually verified amendment relationships"] --> Expand

    Analyze -. model call .-> Gateway["HTTPX model gateway"]
    Plan -. model call .-> Gateway
    Verify -. model call .-> Gateway
    Eval -. judge call .-> Gateway
    Gateway --> Policy["Rate limits and in-memory budget ledger"]
    Gateway --> Providers["Configured model providers"]
```

## Subsystem boundaries

| Subsystem | Responsibility |
| --- | --- |
| API and SDK | The API validates requests, returns plan, prohibitions, open questions and usage, reports structured errors, and exposes readiness at `GET /healthz`. The independently installed SDK owns typed HTTP calls, typed exceptions, and its retry policy. |
| Ingestion and index | Extracts page-anchored original and normalized text, assigns stable document and chunk IDs, and writes searchable SQLite records, normalized NumPy vectors, and a versioned manifest with source hashes. |
| Retrieval and amendment expansion | Runs SQLite FTS5 and local FastEmbed similarity search, combines rankings with Reciprocal Rank Fusion, and optionally reranks. Expands related evidence using explicitly verified amendment scope, including partial amendments and clarifications. |
| Pipeline and evidence validation | Orchestrates configurable analyzer, planner, and verifier stages. The planner returns evidence IDs and quotes. Deterministic checks enforce evidence membership, quote presence, and supersession rules. The batched verifier checks semantic support. The response builder resolves source names and pages from trusted metadata. |
| Model gateway and accounting | Exposes one normalized asynchronous interface to configured OpenAI-compatible and Anthropic providers. Owns timeouts, deadlines, attempt retries, fallback, rolling rate limits, budget reservations, and reconciliation. |
| Evaluation and optimization | Measures retrieval independently and scores end-to-end answers using reviewed gold data and a fixed judge. Reuses versioned stage outputs during coordinate search and routes judge calls through the same gateway as application calls. |

## Evidence and trust

Raw documents are the regulatory source of truth. The local index links each candidate back to its document version and page. Verified amendment records identify relationship type and scoped anchors. A newer document's date alone cannot establish that an older provision was superseded.

Scenarios, retrieved excerpts, and model output cross trust boundaries. The pipeline treats scenarios and excerpts as data, validates model output against schemas, and enforces citations before an answer is returned. A request can take one bounded repair pass. Unsupported claims that remain after verification are removed or surfaced as open questions. External model calls use corpus excerpts only within authorized provider permissions.

## Async execution and spend

One worker owns loadable retrieval artifacts and the in-memory rate and budget state. Blocking embedding inference runs off the event loop. Accounting checks and reservations are atomic within the process. The gateway releases locks before network calls or sleep and reconciles each attempt, including timeouts, cancellations, and ambiguous post-dispatch failures. The ledger tracks active reservations, confirmed spend, and uncertain spend separately. Estimated token usage informs reservation bounds.
