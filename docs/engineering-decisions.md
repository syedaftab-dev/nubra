# Nubra Compliance Planner engineering decisions

Task #002 adopts the frozen [high-level design](HLD.md). The table records the runtime and the trade-offs to verify as each subsystem is implemented.

| Decision | Rationale and trade-off |
| --- | --- |
| Modular application | Keep the API, pipeline, retrieval, gateway, and evaluation in one codebase. Compose runs Qdrant and Redis as separate infrastructure services. The independently installed SDK uses the REST contract. |
| Two Uvicorn workers by default | Each worker owns its async clients and per-request state. Redis coordinates shared accounting. Blocking embedding inference runs outside the event loop. Test at least 25 overlapping requests within feasible quotas. |
| Qdrant hybrid retrieval | Named FastEmbed BGE dense vectors and Qdrant/BM25 sparse vectors share one collection. The hybrid Query API fuses rankings with RRF. Ingestion runs separately and publishes the index only when assembled. |
| Redis global accounting | Redis stores the global budget and distributed sliding-window RPM/TPM. Lua uses Redis server time for atomic coordination. The per-request cap stays in-process. Expired reservations move to uncertain expenditure and accounting failures fail closed. Advanced daily quotas, reset policies, and shared cooldown machinery are deferred. |
| Custom HTTPX provider gateway | A single provider boundary normalizes OpenAI-compatible and Anthropic responses and controls every model attempt, including judge calls. The explicit dispatch and reconciliation points make timeout, fallback, quota, and ambiguous failure behavior testable. |
| Thin LangGraph orchestration | Keep independently testable async functions as nodes. The graph controls evidence handoffs and the single repair allowance. Every LLM call remains behind the HTTPX gateway. |
| Optimizer-lite | Evaluate a reference, sweep individual stages, combine passing substitutions, and evaluate finalists with the fixed judge. Allow one corrective backtracking pass at most and disable runtime fallback. Holdout stays outside prompt tuning and model selection. |
| Evidence-ID-based citation validation | Trusted metadata controls document names and pages. Verify evidence membership, quotes, applicability, and coverage of every scenario element. Attach retrieved gap evidence to the same batched call that checks claim support. Keep historical footnotes and revision-marked passages out of operative evidence, and treat unapproved amendment edges as advisory. |
| Free and local tooling | Run extraction, indexing, embeddings, tests, and mock-provider evaluation locally. Use permitted free-tier or local inference for real-model runs. Verify availability, quotas, and permission before using a provider so development can target zero external fees. |
