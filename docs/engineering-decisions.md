# Nubra Compliance Planner engineering decisions

These decisions define the planned implementation and the trade-offs to verify during testing.

| Decision | Rationale and trade-off |
| --- | --- |
| Modular monolith | Keep the API, pipeline, retrieval, gateway, and evaluation in one codebase with clear interfaces. Single-process deployment reduces operational work and makes local integration tests straightforward. The independently installed SDK uses the REST contract. |
| Single Uvicorn worker | Request handling, in-flight reservations, and rate-limit state share one process. Asynchronous I/O supports overlapping provider calls while blocking embedding inference runs outside the event loop. Test 25 overlapping requests within feasible quota limits. |
| SQLite FTS5 and NumPy | SQLite provides lexical search and chunk metadata in one local store. NumPy stores normalized vectors for local similarity scoring. This fits the supplied corpus and avoids running an external vector database. Measure index size, recall, and latency as the corpus grows. |
| In-memory budget ledger | A process-local ledger makes request and global admission checks atomic under `asyncio.Lock` and avoids a Redis service. Its accounting window is scoped to the running process. Restarts lose state, and independently deployed instances cannot coordinate a shared cap. Document pricing and tokenizer assumptions when stating a spend bound. |
| Custom HTTPX provider gateway | A single provider boundary normalizes OpenAI-compatible and Anthropic responses and controls every model attempt, including judge calls. The explicit dispatch and reconciliation points make timeout, fallback, quota, and ambiguous failure behavior testable. |
| Custom asynchronous pipeline | The workflow has a fixed sequence and configurable model stages. Direct orchestration makes cancellation, evidence handoffs, source validation, and the single repair allowance easy to trace and test. |
| Coordinate search with stage caching | Testing one stage at a time limits search cost. Versioned cache entries can reuse unchanged stages when their inputs and configurations match. Full-set comparisons and limited backtracking help detect model-stage interactions. The selection applies to fully evaluated configurations. |
| Evidence-ID-based citation validation | Stable evidence IDs bind planner quotes to supplied records. Trusted metadata controls document names and pages. Deterministic membership, quote, and supersession checks complement semantic verification of the claim. |
| Free and local tooling | Run extraction, indexing, embeddings, tests, and mock-provider evaluation locally. Use permitted free-tier or local inference for real-model runs. Verify availability, quotas, and permission before using a provider so development can target zero external fees. |
