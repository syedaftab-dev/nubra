# Nubra Compliance Planner engineering decisions

Task #002 adopts the frozen [high-level design](HLD.md). The table records the runtime and the trade-offs to verify as each subsystem is implemented.

| Decision | Rationale and trade-off |
| --- | --- |
| Modular application | Keep the API, pipeline, retrieval, gateway, and evaluation in one codebase. Compose runs Qdrant and Redis as separate infrastructure services. The independently installed SDK uses the REST contract. |
| Two Uvicorn workers by default | Each worker owns its async clients and per-request state. Redis coordinates shared accounting. Blocking embedding inference runs outside the event loop. Test at least 25 overlapping requests within feasible quotas. |
| Qdrant hybrid retrieval | Named FastEmbed BGE dense vectors and Qdrant/BM25 sparse vectors share one collection. The hybrid Query API fuses rankings with RRF. Ingestion runs separately and publishes the index only when assembled. |
| Redis global accounting | Redis stores the global budget, distributed sliding-window limits, and cooldowns. Lua uses Redis server time for atomic coordination. The per-request cap stays in-process. Expired reservations move to uncertain expenditure and accounting failures fail closed. |
| Custom HTTPX provider gateway | A single provider boundary normalizes OpenAI-compatible and Anthropic responses and controls every model attempt, including judge calls. The explicit dispatch and reconciliation points make timeout, fallback, quota, and ambiguous failure behavior testable. |
| Thin LangGraph orchestration | Keep independently testable async functions as nodes. The graph controls evidence handoffs and the single repair allowance. Every LLM call remains behind the HTTPX gateway. |
| Optimizer v3 | Stage-local proxies and versioned cache entries reduce search cost. Run the fixed judge on the full optimization set for finalists, use bounded backtracking, and disable runtime fallback. Holdout stays outside prompt tuning and model selection. |
| Evidence-ID-based citation validation | Trusted metadata controls document names and pages. Verify evidence membership, quotes, applicability, and coverage of every scenario element. Probe retrieval gaps before reporting open questions. Keep historical footnotes and revision-marked passages out of operative evidence, and treat unapproved amendment edges as advisory. |
| Free and local tooling | Run extraction, indexing, embeddings, tests, and mock-provider evaluation locally. Use permitted free-tier or local inference for real-model runs. Verify availability, quotas, and permission before using a provider so development can target zero external fees. |
