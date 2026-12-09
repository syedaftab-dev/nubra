# Nubra Compliance Planner

Nubra Compliance Planner is a planned regulatory compliance engine for business scenarios. It will use the supplied regulatory corpus to produce a cited compliance plan, flag prohibited activities with compliant alternatives, and identify unresolved questions. Responses will record model usage, token counts, cost, and latency.

**Current status.** Task #002 adds the FastAPI skeleton, typed settings, and Redis and Qdrant infrastructure. Task #003 will populate the knowledge index. Planning, the SDK, and model evaluation follow in later phases.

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
- `GET /readyz` checks both stores. It returns `503` until Qdrant has the nonempty `nubra_regulatory` index with named `dense` (384 dimensions) and `sparse` vectors. A completed ingestion can publish a prepared collection under that name or alias. [Qdrant hybrid collection documentation](https://qdrant.tech/course/beginners/module-3/hybrid-search-in-qdrant/)

Keep the supplied files under `data/raw/` and the two datasets under `eval/` for the local artifact tests. The Docker build context includes only application and build inputs.

The lockfile constrains FastEmbed's ONNX Runtime dependency on Windows for compatibility with the local C++ runtime. The Linux container has its own locked resolution.

- [Project plan and acceptance criteria](docs/project-plan.md)
- [Architecture](docs/architecture.md)
- [Frozen high-level design](docs/HLD.md)
- [Engineering decisions](docs/engineering-decisions.md)
- [Experiment log](docs/experiment-log.md)
- [Coding-agent instructions](AGENTS.md)
