# Nubra Compliance Planner

Nubra Compliance Planner is a planned regulatory compliance engine for business scenarios. It will use the supplied regulatory corpus to produce a cited compliance plan, flag prohibited activities with compliant alternatives, and identify unresolved questions. Responses will record model usage, token counts, cost, and latency.

**Current status.** The API skeleton, offline ingestion, Qdrant hybrid retrieval, retrieval evaluation, and development model gateway are implemented. Planning, distributed model accounting, the SDK, and answer-quality evaluation follow in later phases.

## Run the infrastructure

```console
uv sync --locked
uv run --locked pytest
uv run --locked ruff check planner tests
docker compose config --quiet
docker compose up --build
```

Compose reads an optional local `.env`. See [.env.example](.env.example) for defaults. The API uses `127.0.0.1:8000`, and the databases use the internal Compose network. Redis uses an append-only file with `appendfsync always` on a named volume, so it can replay persisted writes after a restart. Qdrant stores its collections on its own named volume. [Redis persistence documentation](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)

- `GET /healthz` returns `200` with `{"status":"ok"}`.
- `GET /readyz` checks both stores and the `nubra_regulatory` publication alias. It matches the alias target, manifest fingerprint, exact point count, and named dense (384-dimensional cosine) and sparse (IDF) vector configuration. [Qdrant hybrid collection documentation](https://qdrant.tech/course/beginners/module-3/hybrid-search-in-qdrant/)

Keep the supplied files under `data/raw/` and the two datasets under `eval/` for the local artifact tests. The Docker build context includes only application and build inputs.

The lockfile constrains FastEmbed's ONNX Runtime dependency on Windows for compatibility with the local C++ runtime. The Linux container has its own locked resolution.

## Ingest and query locally

Use the same Compose project for the API, Qdrant, and the one-shot ingestion job.

```console
docker compose -p nubra-task002 up -d --build api
docker compose -p nubra-task002 build ingest
docker compose -p nubra-task002 run --rm ingest prepare-models
docker compose -p nubra-task002 run --rm ingest ingest
docker compose -p nubra-task002 run --rm ingest status
docker compose -p nubra-task002 run --rm ingest query "broker supports retail Python strategies" --mode hybrid --limit 8
docker compose -p nubra-task002 run --rm -v ./eval/scenarios.jsonl:/app/eval/scenarios.jsonl:ro ingest evaluate
```

`prepare-models` downloads the two model artifacts to `data/processed/models/` without loading documents. Subsequent ingestion and query commands use the cache offline. Add the `ingestion` profile to Compose startup after caching the models to run ingestion as a separate job. The job mounts sources read-only and stores its converted PDFs and review artifacts under `data/processed/`. To write local evidence previews, use `query ... --output data/processed/example.json`. Standard output contains only citation metadata.

The default QA run compares rendered OCR with the text layer on the pages in `page_qa_review.csv`. `ingest --ocr all` requests a full offline comparison. DOCX citations use converted-PDF pagination and carry the original filename. Conservative classification keeps historical footnotes and unresolved revision-marked text non-operative. Reviewed-status metadata identifies OCR-backed evidence that still needs human approval. Ruled tables on priority pages receive limited row reconstruction.

A run with unavailable conversion or unresolved mandatory visible-text overrides can publish to `nubra_regulatory_dev`. Use `query --development` or `evaluate --development` against it. Serving readiness requires the complete alias. Staging collections are retained after a failed attempt, and the previous alias remains available. An unchanged, verified generation skips rebuilding.

The evaluation report is written to `data/processed/retrieval-evaluation.json`. Recall uses distinct acceptable document-page targets per optimization scenario and excludes scenarios with no page targets. Current-rule credit requires eligible passages. The report includes missing pages and documents and latency by mode.

- [Project plan and acceptance criteria](docs/project-plan.md)
- [Architecture](docs/architecture.md)
- [Gateway configuration and provider verification](docs/gateway.md)
- [Frozen high-level design](docs/HLD.md)
- [Engineering decisions](docs/engineering-decisions.md)
- [Experiment log](docs/experiment-log.md)
- [Coding-agent instructions](AGENTS.md)
