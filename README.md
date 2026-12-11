# Nubra Compliance Planner

The opt-in `PLANNER_MODE=full_context` path supplies every eligible current chunk
to one planner call, keeping the normal `retrieval` default available. Configure
`MODEL_REGISTRY_PATH=config/models-full-context.yaml` and
`MODEL_PIPELINE_PATH=config/pipeline-full-context.yaml`, use a long
`REQUEST_DEADLINE_S` (the bounded demo uses 7200 seconds), and retain the existing
live-processing and free-account safeguards. Only this mode bypasses evidence
chunk/token caps. It retains amendment annotation and citation validation.
It uses short passage IDs, disables repair inference, and enforces a Redis-backed
65-second planner spacing gate. Successful calls are persisted under
`FULL_CONTEXT_CACHE`; ambiguous/failed started calls are blocked from automatic
repetition. Do not delete those markers without checking whether dispatch occurred.

`python -m scripts.full_context_demo --phase wiring` performs a synthetic
Flash-Lite format check; `--phase one` selects only S01 for the full-context
planner and fixed Groq evaluation path. Use the existing Compose network,
mounted optimization dataset, model cache and reachable Redis/Qdrant. No holdout
or gold key points are planner inputs. Local-only diagnostics are saved in
`reports/full_context_result.md` and `reports/oauth_applicability.md`; source-derived
reports and provider responses are not redistributed with this feature commit.
The first Gemini 3.8 attempt exhausted its 8,192-token output budget. The current
configuration uses 32,768 output tokens with high reasoning. Run
`python -m scripts.full_context_batch` to resume the sequential 22-case run,
persist answers before judging, reuse saved results and stop at the first failed
case. Its partial/full summary is under `data/processed/full-context/run-32768/`.
Verified answer quality and real Groq verifier/judge integration remain unproven
until that run actually completes them.

Nubra Compliance Planner uses the supplied SEBI and NSE corpus to produce cited compliance plans, identify prohibited activities and alternatives, and record unresolved questions. The API reports model usage, token counts, cost and latency.

**Submission status.** The API, Redis accounting, evaluation, optimizer-lite, bootstrap and installed SDK are implemented. The API returns the assignment's list of step/model objects in usage.models. Real regulatory accuracy and optimization results remain blocked by provider access and processing verification. See the [submission checklist and measured results](reports/submission_status.md).

## Run the infrastructure

```console
uv sync --locked
uv run --locked pytest
uv run --locked ruff check planner tests
docker compose config --quiet
docker compose build ingest
docker compose run --rm --no-deps ingest prepare-models
docker compose up --build
```

Compose reads an optional local `.env`. See [.env.example](.env.example) for defaults. The API uses `127.0.0.1:8000`, and the databases use the internal Compose network. Redis uses an append-only file with `appendfsync always` on a named volume, so it can replay persisted writes after a restart. Qdrant stores its collections on its own named volume. [Redis persistence documentation](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/)

- `GET /healthz` returns `200` with `{"status":"ok"}`.
- `GET /readyz` checks both stores and the `nubra_regulatory` publication alias. It matches the alias target, manifest fingerprint, exact point count, and named dense (384-dimensional cosine) and sparse (IDF) vector configuration. [Qdrant hybrid collection documentation](https://qdrant.tech/course/beginners/module-3/hybrid-search-in-qdrant/)

Keep the supplied files under `data/raw/` and the two datasets under `eval/` for the local artifact tests. The Docker build context includes only application and build inputs.

The lockfile constrains FastEmbed's ONNX Runtime dependency on Windows for compatibility with the local C++ runtime. The Linux container has its own locked resolution.

## Run the planning demo

Set `PLAN_MODE=mock` in your local `.env` and start Compose. The response header `X-Nubra-Mode` identifies the mock mode. Keep mock responses and synthetic tariffs separate from measured regulatory answer quality.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/readyz
Invoke-RestMethod http://127.0.0.1:8000/v1/plan -Method Post -ContentType 'application/json' -Body '{"scenario":"Broker enables retail Python strategies.","max_cost_usd":0.10}'
Invoke-RestMethod http://127.0.0.1:8000/v1/usage
pip install ./client
```

```python
from nubra_client import NubraClient

with NubraClient("http://127.0.0.1:8000", max_cost_usd=0.10) as client:
    response = client.plan("Fintech attempts to use one shared API key.")
    print(response.usage.models)
```

See [the SDK guide](client/README.md) for async usage and error handling.

## Models, evaluation and audit

- Store credentials in the ignored local `.env` using names from [.env.example](.env.example). Model endpoints, limits and tariffs are YAML settings. Use `config/models-mock.yaml` and `config/pipeline-mock.yaml` for configured mocks. To test a model switch, provide a local selection with `mode: deterministic_mock` and stage-to-model IDs, set `MODEL_SELECTED_PATH` in `.env`, and restart the API workers. The fixed judge remains in the base pipeline. Real-provider fixtures have separate YAML files and permissions.
- The evaluation and optimization commands below use the 22 local optimization cases. Run them on a network that resolves the configured Redis and Qdrant addresses, such as the Compose network. A result that fails the quality gates reports infeasibility. Holdout evaluation is a separate step after configuration is frozen.

```console
python -m planner.evaluation --mock --eval eval/scenarios.jsonl --run-id demo-eval --output data/processed/demo-eval
python -m planner.cli optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
python -m pytest
ruff check planner tests client audit
ruff format --check planner tests client audit
```

For Redis integration tests, set `TEST_REDIS_URL` to a reachable local test instance. Run the [independent SDK tests](client/README.md) from its installed environment. The [concurrency audit guide](audit/README.md) gives the commands for the independent mock provider. Use `--profile multi25` for the two-worker verification burst.

## Ingest and query locally

Use the same Compose project for the API, Qdrant, and the one-shot ingestion job. The API waits for a complete index before startup.

```console
docker compose -p nubra-task002 build ingest
docker compose -p nubra-task002 run --rm --no-deps ingest prepare-models
docker compose -p nubra-task002 up -d --build
docker compose -p nubra-task002 run --rm ingest export-index
docker compose -p nubra-task002 run --rm ingest status
docker compose -p nubra-task002 run --rm ingest query "broker supports retail Python strategies" --mode hybrid --limit 8
docker compose -p nubra-task002 run --rm -v ./eval/scenarios.jsonl:/app/eval/scenarios.jsonl:ro ingest evaluate
```

`prepare-models` populates `data/processed/models/` with the two embedding models. Ingestion and query commands then use the cache offline. The startup job first checks the published index, then restores `data/processed/index-v1.jsonl.gz` when compatible. An absent or incompatible artifact triggers full ingestion. `export-index` creates the artifact locally from the complete publication. Keep it under ignored `data/processed/` while corpus redistribution rights are unconfirmed.

The local artifact includes source hashes, embedding and extraction configuration, original page anchors and trusted quotation text, along with dense and sparse vectors. Startup checks the raw source hashes against the artifact. Review updates refresh payload metadata in a staging collection while preserving the vectors, text and page anchors. The job publishes the alias only after validation. For a legacy index whose corpus manifest has changed, pass the exact original manifest with `export-index --source-manifest data/processed/original-manifest.yaml`.

The job mounts sources read-only and stores converted PDFs and review artifacts under `data/processed/`. Use `query ... --output data/processed/example.json` to write local evidence previews. Standard output contains only citation metadata.

The default QA run compares rendered OCR with the text layer on the pages in `page_qa_review.csv`. `planner.ocr_audit` runs resumable, diagnostic-only comparisons using the same Tesseract setup. DOCX citations use converted-PDF pagination and carry the original filename. Historical footnotes and unresolved revision-marked text remain non-operative. The evidence stores human approval separately from extraction diagnostics. Ruled tables on priority pages receive limited row reconstruction.

A run with unavailable conversion or unresolved mandatory visible-text overrides can publish to `nubra_regulatory_dev`. Use `query --development` or `evaluate --development` against it. Serving readiness requires the complete alias. Staging collections are retained after a failed attempt, and the previous alias remains available. An unchanged, verified generation skips rebuilding.

The evaluation report is written to `data/processed/retrieval-evaluation.json`. Recall uses distinct acceptable document-page targets per optimization scenario and excludes scenarios with no page targets. Current-rule credit requires eligible passages. The report includes missing pages and documents and latency by mode.

The default retrieval profile uses 12 initial sparse page-diverse passages and preserves analyzer concern links. The evidence budget includes amendment and gap passages. Set `RETRIEVAL_PROFILE=analyzer_rrf` to select the original profile. See the [retrieval improvement report](reports/retrieval_improvement.md) for the Qdrant comparison and the [coverage-first report](reports/coverage_first.md) for the historical experiment.

- [Project plan and acceptance criteria](docs/project-plan.md)
- [Architecture](docs/architecture.md)
- [Gateway configuration and provider verification](docs/gateway.md)
- [Frozen high-level design](docs/HLD.md)
- [Engineering decisions](docs/engineering-decisions.md)
- [Experiment log](docs/experiment-log.md)
- [Coding-agent instructions](AGENTS.md)
- [Final validation checkpoint](reports/final_validation_progress.md)


## Configure your own models

The installed assignment command is:

~~~console
uv run optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
~~~

For deterministic plumbing tests, add --mock with a fresh --output and --run-id.
Mock infeasibility preserves selected.yaml. Internal retrieval recall targets are
diagnostics and do not gate startup or submission.

Edit config/models.yaml and config/pipeline.yaml, then set the local environment:

~~~dotenv
PLAN_MODE=live
MODEL_REGISTRY_PATH=config/models.yaml
MODEL_PIPELINE_PATH=config/pipeline.yaml
LIVE_PROCESSING_APPROVED=true
LIVE_BILLING_APPROVED=false
LIVE_EVALUATION_APPROVED=false
~~~

Set processing approval only for endpoints and inputs you are permitted to use.
Nonzero model tariffs additionally require explicit billing approval. External
judges receive the evaluation rubric and require separate evaluation approval.
A permitted local judge keeps gold answers local. These external-processing and
billing approvals were disabled during submission verification.

Model entries select api: openai for Chat Completions or api: anthropic for Messages.
Each entry supplies base_url, api_key_env, model, per-million input/output prices,
RPM/TPM limits, and optional context/output limits. No provider name is required in
server code. Stage routes select registry IDs, output caps and fallback IDs.
The judge stays fixed in the base pipeline throughout optimization.

~~~console
uv run --env-file .env python -m planner.evaluation --live --eval eval/scenarios.jsonl --run-id real-submission --output reports/restricted/real-evaluation
uv run --env-file .env optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5 --run-id real-submission --output reports/restricted/real-optimization
~~~

Run on the Compose network, or supply reachable REDIS_URL and QDRANT_URL values.
The 22 local optimization cases stay separate from holdout. Preserve the original
dataset hash for strict reproduction. Model credentials belong in the ignored .env.

For the local evaluation fixture, run the documented evaluation command with --mock.
The installed SDK uses response.usage.models as a sequence. Each item has step and
model fields, matching the original assignment PDF.
