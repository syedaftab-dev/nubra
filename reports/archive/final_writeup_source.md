Nubra Compliance Planner
Submission engineering write-up | 11 December 2026

Pipeline and source preparation
FastAPI runs a thin LangGraph over independent analysis, sparse/hybrid Qdrant retrieval, amendment resolution, planning, exact citation binding, a batched claim/gap verifier and one repair. Unsupported claims become open questions. Document names, physical pages and quotation text come from trusted evidence. Known OCR corrections preserve the visible negative in doc 03 p3. Scope rules preserve the unresolved registration discrepancy, later static-IP restrictions, and broker RMS obligations.

The supplied 16 documents produced 600 physical/converted pages and 1,267 dense/sparse chunks. BGE-small and BM25 vectors stay in Qdrant. The versioned local bootstrap artifact preserves source hashes and metadata. The prior clean restore took 12.52 s versus 533.23 s for full ingestion. The current metadata-only bootstrap took 19.121 s. The submission uses stable sparse-12 retrieval. Retrieval percentages are internal diagnostics.

Model selection and measured search results
The search fixes its judge, disables fallback, evaluates a reference, sweeps one stage on stratified subsets, combines passing substitutions, evaluates full finalists and permits one backtrack. Versioned caching reduces repeated calls. Redis charges all attempts, judge use and uncertain spend against the search budget. Only a fully evaluated feasible configuration can publish selected.yaml.

Preserved deterministic mock trials:
Trial             Quality    USD/answer       p50/p95 ms
Reference         0.05985    0.000960         265/325
Analyzer sweep    0.04667    0.000720         see optimize.csv
Planner sweep     0.04667    0.000720         see optimize.csv
Verifier sweep    0.04667    0.000720         see optimize.csv
Combined          0.05985    0.000480         328/950
Backtrack         0.05985    0.000720         250/402

Synthetic search spend was USD 0.046080. The cheaper combination reduced simulated per-answer spending by 50 percent through the configured mock tariff. It failed quality, so no selection was published. Real before/after cost is unmeasured. Zero affirmative claims make the mock hallucination rate undefined.

Accuracy measurement
The 22-case optimization set includes prohibited, unsettled and amended scenarios. Q = 0.6 key-point recall + 0.2 grounded citation coverage + 0.2 scenario correctness. A fixed batched judge measures semantic support. Deterministic binding rejects fabricated IDs, altered quotations and inactive sources. Holdout stays sealed until a real configuration is frozen.

<!-- page-break -->

Nubra Compliance Planner
Verification, failures and remaining work

What failed and how it was caught
An injected planner fixture cited the nonexistent evidence ID 'fake'. Exact binding rejected it, the pipeline made one repair attempt, and unsupported claims were removed. Tests also check reversed negation and numeric boundary changes. This is a deliberate regression example. A spontaneous real regulatory failure has not been measured.

Reading the original assignment exposed an API contract mismatch: usage.models was a dictionary. The server and independently installed SDK now return the required list of step/model objects. The exact optimize entry point is installed. Live configuration now supports arbitrary OpenAI-compatible Chat Completions and Anthropic Messages endpoints, with explicit processing approval and the same Redis controls.

Concurrency and failure handling
Redis Lua reserves integer micro-USD atomically, reconciles attempt usage and moves expired or ambiguous reservations to uncertain spend. Strict rolling RPM/TPM admission is shared across workers. No silent local fallback occurs when Redis fails.

The earlier independent two-worker mock audit completed 25/25 at 3.23 requests/s, p50 6.39 s and p95 7.55 s. A larger burst completed 100/100 at 3.43 requests/s versus 2.95 with one worker. Provider-error cases recovered through retry/fallback. Twelve requests during Redis outage returned HTTP 503 with zero provider receipts. Mock provider token totals reconciled with the ledger. These historical results are reused with current regression checks.

Current submission verification
The final suite passed 199 server tests, 79 focused checks and 40 installed SDK tests. Ruff passed. pip install ./client succeeded in an isolated environment. The API image built with locked dependencies, and Compose started two workers with a completed bootstrap and healthy readiness.

The three exact assignment scenarios completed in mock mode with valid schemas and one open question each, zero affirmative claims. Observed request latencies were 508, 359 and 320 ms, using 1,800 input and 1,080 output synthetic tokens in total at zero configured cost. Sync and async SDK clients passed. These responses demonstrate plumbing and do not establish answer correctness.

Real inference and submission limits
Groq authenticates and lists Qwen 3.8, but account retention settings and Groq regulatory-processing authorization remain unverified. The authorized OpenRouter route returns HTTP 401. No regulatory content was dispatched and paid billing stayed disabled. Real Q, hallucination, cost, p50/p95, three regulatory answers and real optimizer selection remain unmeasured. The supplied evaluation gold has stayed out of provider calls. No successful real-model result is claimed.

With another week
First establish a permitted live route and local or permitted fixed judge. Measure the original examples and full evaluation, correct observed answer failures, and run the existing USD 5 optimizer. Freeze a qualifying configuration before the final holdout. Review the remaining OCR flags and benchmark production deployment latency.

The full commit history is preserved. Current credential-value scans found zero matches in candidate files and historical blobs. The Git tree still has uncommitted local changes. HR's email controls submission timing, address and private-repository access.
