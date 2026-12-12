# Nubra Compliance Planner

Nubra is a cited regulatory planning service for business scenarios involving the supplied SEBI and NSE corpus. It returns proposed actions, prohibited actions with compliant alternatives, unresolved questions, citations, and usage details.

## Quick Start: test the API

**No frontend installation is required. Swagger UI is the interactive testing interface.** Mock mode exercises the API and retrieval infrastructure; its generated output is synthetic and is not evidence of regulatory answer quality.

### Prerequisites

- Docker Engine and Docker Compose v2.
- Python 3.11 and `uv` only for local provider checks and evaluation; the Docker mock API does not require them on the host.
- The supplied corpus in `data/raw/` and `page_qa_review.csv`. Corpus files are not bundled in this repository. The API will not become ready until the local index is available.
- Internet access for the first image build and, if not already cached, the local embedding models.

The `.env.example` defaults to `PLAN_MODE=disabled`. From the repository root, create a local environment file if needed, select mock mode, and explicitly use the mock registry and pipeline.

**Windows PowerShell:**

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:PLAN_MODE = "mock"
docker compose build
docker compose run --rm --no-deps ingest prepare-models
docker compose up -d
```

**Linux or macOS:**

```sh
test -f .env || cp .env.example .env
export PLAN_MODE=mock
docker compose build
docker compose run --rm --no-deps ingest prepare-models
docker compose up -d
```

`prepare-models` is needed once when the embedding models are not already cached. If a compatible index and model cache are already present, start with `docker compose up -d`. Wait for ingestion to complete, then check:

- Health: [http://localhost:8000/healthz](http://localhost:8000/healthz)
- Readiness: [http://localhost:8000/readyz](http://localhost:8000/readyz)
- Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- OpenAPI: [http://localhost:8000/openapi.json](http://localhost:8000/openapi.json)

In Swagger UI, open **POST /v1/plan**, select **Try it out**, paste this sample scenario, then select **Execute**:

```json
{
  "scenario": "A broker enables retail Python strategies.",
  "max_cost_usd": 0.10
}
```

The configured mock provider returns a schema-valid response similar to this observed example. Latency can vary by machine:

```json
{
  "plan": [],
  "not_allowed": [],
  "open_questions": [
    {
      "question": "What regulatory requirements apply to this scenario?",
      "why_unclear": "The retrieved evidence did not establish a verified answer for this scenario."
    }
  ],
  "usage": {
    "cost_usd": 0.0,
    "input_tokens": 600,
    "output_tokens": 360,
    "latency_ms": 4312.143,
    "models": [
      {"step": "analyzer", "model": "nubra-mock"},
      {"step": "planner", "model": "nubra-mock"},
      {"step": "verifier", "model": "nubra-mock"}
    ]
  }
}
```

The empty plan and open question are expected for this mock fixture. This is **infrastructure-only mock output**, not a regulatory answer or a model-quality measurement. Use live mode below only when you have permission to send the scenario and retrieved public excerpts to the selected provider.

## Live inference with your own provider keys

Live mode is opt-in. It requires a model registry, a pipeline that routes all four stages (`analyzer`, `planner`, `verifier`, `judge`) to IDs in that registry, and the credentials named by each model's `api_key_env`. Copy the provider's actual model ID, endpoint, quota, and published token prices. Do not use zero prices unless the selected route is genuinely free. The service checks credentials at startup; a missing credential makes that model unavailable.

Create local files under `config/`, for example `config/models.local.yaml` and `config/pipeline.local.yaml`. The configuration files are mounted read-only into Compose, so edit them on the host. A valid Groq registry entry using the model already present in `config/models-full-context.yaml` looks like this:

```yaml
models:
  - id: groq-demo
    api: openai
    base_url: https://api.groq.com/openai/v1
    api_key_env: GROQ_API_KEY
    model: openai/gpt-oss-20b
    context_window: 131072
    price_per_million_tokens: {input: 0, output: 0} # Keep zero only if your route is zero-priced.
    limits: {requests_per_minute: 30, tokens_per_minute: 8000} # Local caps; set to your account limits.
    shared_quota_group: groq-demo
    max_tokens_param: max_completion_tokens
```

Set the pipeline to use the registry ID at every stage. The output limits below are examples; adjust within the model's documented limits.

```yaml
stages:
  analyzer: {model: groq-demo, max_output_tokens: 700, fallback: []}
  planner: {model: groq-demo, max_output_tokens: 1800, fallback: []}
  verifier: {model: groq-demo, max_output_tokens: 700, fallback: []}
  judge: {model: groq-demo, max_output_tokens: 900, fallback: []}
```

For another OpenAI-compatible service, use `api: openai`, its documented `base_url` (including `/v1` when required) and model ID, and an environment variable name you choose for `api_key_env` (for example, `OPENAI_API_KEY`). For Anthropic Messages, use `api: anthropic`, `base_url: https://api.anthropic.com/v1`, `api_key_env: ANTHROPIC_API_KEY`, the exact Anthropic model ID, and `max_tokens_param: max_tokens`. In both cases, add a matching environment variable and route all four pipeline stages to registered model IDs. The accepted registry fields are demonstrated in `config/models-full-context.yaml`; do not put keys in YAML.

In your ignored local `.env`, set:

```dotenv
PLAN_MODE=live
MODEL_REGISTRY_PATH=config/models.local.yaml
MODEL_PIPELINE_PATH=config/pipeline.local.yaml
LIVE_PROCESSING_APPROVED=true
LIVE_BILLING_APPROVED=false
LIVE_EVALUATION_APPROVED=false
GROQ_API_KEY=your-own-key
```

Replace the credential line with the variable referenced by your registry. Keep `LIVE_BILLING_APPROVED=false` for zero-priced routes. If any configured model has a nonzero tariff, the application requires `LIVE_BILLING_APPROVED=true`; set it only if you explicitly accept possible provider charges. `LIVE_EVALUATION_APPROVED=true` is additionally required before evaluation sends a rubric to an external judge. `MAX_COST_PER_REQUEST_USD` and `TOTAL_BUDGET_USD` cap configured spend; they do not guarantee the provider's invoice. Never commit `.env` or actual keys.

Check the model registry without making provider calls, then recreate the API so it loads the updated environment and YAML:

```console
uv run --env-file .env python -m planner.cli models check
docker compose up -d --force-recreate api
```

To verify a live credential, use the explicit one-model probe only after confirming provider permission and account limits: `uv run --env-file .env python -m planner.cli models check --live --model <registry-id>`. It sends a synthetic prompt. Do not use regulatory content in a provider probe.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `503 planning_disabled` | `PLAN_MODE` is still `disabled`. Set it to `mock` or an approved `live` mode, then recreate the API. |
| Authentication error / model unavailable | Confirm the environment variable named by `api_key_env` exists in `.env`, is valid for that provider, and the `MODEL_REGISTRY_PATH` / pipeline stage IDs match. Never paste the key into a report. |
| `429 rate_limited` | Check the provider's current account quota and the registry's local RPM/TPM limits. Wait for the rolling window or set conservative limits that match the account. |
| `402 budget_exceeded` | Check `GET /v1/usage`, `MAX_COST_PER_REQUEST_USD`, `TOTAL_BUDGET_USD`, and configured token prices. Do not reset the Redis ledger to bypass a spend limit. |
| `503` readiness/dependency error | Run `docker compose ps` and `docker compose logs --tail=100 api redis qdrant ingest`. Check that Redis and Qdrant are running, ingestion completed, and the required index and local model cache exist. |

Docker Compose starts the API, Redis, Qdrant, and one-shot index bootstrap. Default `PLAN_MODE=disabled` intentionally returns HTTP 503 with `planning_disabled` from `POST /v1/plan`; successful mock mode is a separate explicit setup. Swagger UI at [http://localhost:8000/docs](http://localhost:8000/docs) is the supported interactive interface; no custom frontend is required.

## Problem

Regulatory planning requires more than retrieving a recent circular. The service tracks source pages, effective dates, reviewed amendment scope, and unresolved conflicts, then validates quotations and semantic support before returning a response.

## Features

- Scenario decomposition and dense-plus-sparse hybrid retrieval.
- Amendment-aware evidence with source and page provenance.
- Typed planning, deterministic citation checks, batched semantic verification, and a bounded repair in retrieval mode.
- FastAPI service, Swagger UI, and independently installable synchronous and asynchronous Python clients.
- Redis-backed global spend accounting and distributed rolling-window RPM/TPM limits.
- Fixed-judge evaluation and budget-capped optimizer-lite.
- Optional `full_context` planner mode. This mode supplies all eligible current passages, bypasses retrieval context caps, uses one planner attempt, and disables repair. The default mode remains `retrieval`.

## Architecture

The normal serving path is:

```mermaid
flowchart TD
    User[User, Swagger UI, or Python SDK] --> API[FastAPI API]
    API --> Graph[LangGraph workflow]
    Graph --> Analyzer[Scenario analyzer]
    Analyzer --> Retrieval[Hybrid retrieval]
    Retrieval --> Resolver[Amendment and conflict resolution]
    Resolver --> Planner[Compliance planner]
    Planner --> Validator[Citation validator]
    Validator --> Verifier[Semantic verifier]
    Verifier -->|Supported| Response[Response builder and JSON]
    Verifier -->|Correction needed| Repair[At most one repair]
    Repair --> Response
```

Ingestion is a separate operation:

```mermaid
flowchart TD
    Sources[SEBI / NSE documents] --> Extract[Extraction and OCR review]
    Extract --> Chunks[Page-aware chunks]
    Chunks --> Vectors[Dense and sparse embeddings]
    Vectors --> Qdrant[(Qdrant index)]
```

Redis supplies global accounting and rate limiting. The model gateway routes every model request, including verification, judging, and repair. See the [canonical HLD](docs/HLD.md) for details.

## Technology stack

Python 3.11, FastAPI, Pydantic, HTTPX, LangGraph, Qdrant, Redis with Lua, FastEmbed, BM25 sparse vectors, PyMuPDF, pytest, Ruff, Docker Compose, and HTTPX for the Python SDK.

## Repository layout

```text
planner/          API, pipeline, retrieval, gateway, evaluation, optimizer
client/           Independently installable Python SDK and its tests
config/           Corpus, amendment, model, and pipeline configuration
docs/             Canonical HLD, project plan, decisions, and subsystem notes
eval/              Frozen optimization scenarios; holdout data is kept separate
tests/             Server, pipeline, gateway, Redis, and optimizer tests
audit/             Independent synthetic-provider concurrency audit
data/raw/          Supplied source documents (local, not distributed here)
data/processed/    Local index, artifacts, model cache, and run outputs
reports/           Recorded verification and evaluation reports
```

## Python SDK

Install from the repository root using `pip install ./client`.

Synchronous:

```python
from nubra_client import NubraClient

with NubraClient("http://127.0.0.1:8000", max_cost_usd=0.10) as client:
    result = client.plan("A broker enables retail Python strategies.")
    print(result.usage.models)
```

Asynchronous:

```python
import asyncio
from nubra_client import AsyncNubraClient

async def main():
    async with AsyncNubraClient("http://127.0.0.1:8000") as client:
        result = await client.plan("A broker enables retail Python strategies.")
        print(result.usage.models)

asyncio.run(main())
```

Both clients support typed request/response models, explicit timeouts, request budgets, context management, and typed API exceptions. They avoid retrying ambiguous plan requests that might have reached the provider. See the [SDK guide](client/README.md).

## Evaluation and model optimization

The frozen evaluation set contains 22 optimization scenarios; the separate holdout set is not used for tuning or model selection. Evaluation combines deterministic citation checks with one fixed batched judge. The quality formula is:

```text
Q = 0.6 * KP + 0.2 * GC + 0.2 * ST
```

where KP is key-point recall, GC is grounded citation score, and ST is scenario-specific correctness. Evaluation records schema validity, hallucination, cost, latency, usage, and model selections. Mock scores are synthetic plumbing results, not measured real-model quality.

Run the mock evaluation on the configured Redis/Qdrant network:

```console
python -m planner.evaluation --mock --eval eval/scenarios.jsonl --run-id demo-eval --output data/processed/demo-eval
```

Run optimizer-lite with the assignment command:

```console
uv run optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

To compare previously judged retrieval runs offline using notional list prices, add `--saved-rag` to the assignment command. The report is written to `reports/optimize.csv`. The two optional post-hoc demos use `--saved-rag --demo` with `--min-quality 0.45` or `0.60`. They write separate demo files and leave the 0.80 production gate in place.

For deterministic optimizer plumbing tests, use `--mock` with a fresh run ID and output directory. The optimizer writes a trial report for attempted candidates and publishes `config/selected.yaml` only when a fully evaluated configuration meets all gates. Retrieval recall and evidence-coverage diagnostics are not assignment submission gates.

## Concurrency, rate limits, and budgets

Each worker owns request-local state. Redis Lua scripts and Redis server time coordinate the global spend ledger and strict rolling-window RPM/TPM. The service tracks confirmed, reserved, and uncertain expenditure; expired reservations become uncertain rather than refunded. Redis failures fail closed. A request budget remains in process, and every retry, fallback, verifier, repair, and judge attempt passes through the gateway. Advanced daily quotas, provider reset policies, and shared cooldown machinery are deferred.

## Tests and recorded results

Run focused project checks:

```console
uv run --locked pytest
uv run --locked ruff check planner tests client audit
uv run --locked ruff format --check planner tests client audit
pip install "./client[test]"
python -m pytest client/tests
```

Redis integration tests need a reachable test Redis through `TEST_REDIS_URL`. The [audit guide](audit/README.md) documents independent synthetic-provider concurrency checks. Archived reports distinguish synthetic measurements from real inference. Recorded multi-worker synthetic audits completed 25/25 and 100/100 requests, and Redis unavailability prevented provider dispatch. Historical mock optimizer trials remain labelled synthetic. See [real retrieval results](reports/final_results.md) for measured quality, costs and partial-run limitations.

## Technical documentation

- [Canonical high-level design](docs/HLD.md)
- [Project plan and acceptance criteria](docs/project-plan.md)
- [Architecture overview](docs/architecture.md)
- [Engineering decisions](docs/engineering-decisions.md)
- [Gateway configuration and verification record](docs/gateway.md)
- [Evaluation review and provenance](docs/evaluation-review.md)
- [Concurrency audit guide](audit/README.md)
- [Python SDK guide](client/README.md)
- [Submission status and recorded measurements](reports/submission_status.md)
- [Final validation report](reports/final_validation.md)
