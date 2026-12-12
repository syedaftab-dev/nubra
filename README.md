# Nubra Compliance Planner

Nubra is a cited regulatory planning service for business scenarios involving the supplied SEBI and NSE corpus. It returns proposed actions, prohibited actions with compliant alternatives, unresolved questions, citations, and usage details.

## Quick Start

Docker Engine with Compose v2 and the supplied corpus in `data/raw/` are required. Keep `page_qa_review.csv` in the repository root. The image build caches the public embedding models. On startup, Qdrant loads a compatible portable index from `artifacts/index/` and publishes it atomically. When no compatible index is available, ingestion builds it from the corpus.

1. Copy `.env.example` to `.env` (`Copy-Item .env.example .env` in PowerShell or `cp .env.example .env` in a POSIX shell). Add `GEMINI_API_KEY` for Flash-Lite, `GEMINI_API_KEY_2` for the selected Gemini 3.8 planner, and `GROQ_API_KEY` for the fixed judge. Set `LIVE_PROCESSING_APPROVED=true` after confirming that your provider accounts may process the supplied data. Leave billing approval off for the default free routes.
2. Run `docker compose up`. Watch the `ingest` logs while the index builds. The API returns `503 index_building` while Qdrant awaits publication. Check [health](http://localhost:8000/healthz) and [readiness](http://localhost:8000/readyz).
3. Open [Swagger UI](http://localhost:8000/docs). Under **POST /v1/plan**, select **Try it out**, paste the request below, and select **Execute**. No frontend is required.

```json
{
  "scenario": "A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do?"
}
```

Recorded live responses, when available, are linked in [assignment examples](examples/README.md). The API returns `plan`, `not_allowed`, `open_questions` and `usage`, with citations containing the document, physical page and quoted passage.

<!-- live-response-example -->

A plan step returned by the live API (excerpt):

```json
{
  "step": "Collect static IP addresses from tech-savvy retail clients and obtain a signed undertaking confirming their programming qualifications and lack of recourse.",
  "why": "The regulatory framework mandates that clients provide a static IP mapped to API keys and sign an undertaking regarding their tech-savvy status and grievance waiver.",
  "citations": [
    {
      "document": "03_NSE_2025-05-05_Implementation-Standards.pdf",
      "page": 2,
      "quote": "clients must mandatorily provide the stockbroker with a static IP address(es) which will be mapped to the API Keys"
    }
  ]
}
```

<!-- /live-response-example -->

For infrastructure-only testing, run `$env:PLAN_MODE="mock"; docker compose up` in PowerShell or `PLAN_MODE=mock docker compose up` in Bash. Mock responses carry `X-Nubra-Mode: mock` and are synthetic.

## Configure models and keys

The default registry is `config/models.yaml` and the default pipeline is `config/pipeline.yaml`. The service uses the versioned configuration in `config/selected.yaml` when present. Check [the measured selection](reports/final_results.md) for its quality-bar status. Routes and output caps are configurable. To switch configurations, set `MODEL_REGISTRY_PATH` and `MODEL_PIPELINE_PATH`, and point `MODEL_SELECTED_PATH` at your own selection or a nonexistent file to use the configured defaults.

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
uv run --env-file .env python -m planner.cli models check --registry config/models.local.yaml --pipeline config/pipeline.local.yaml
docker compose up -d --force-recreate api
```

To verify a live credential, use the explicit one-model probe only after confirming provider permission and account limits: `uv run --env-file .env python -m planner.cli models check --live --model <registry-id>`. It sends a synthetic prompt. Do not use regulatory content in a provider probe.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `503 planning_disabled` | `PLAN_MODE` is still `disabled`. Set it to `mock` or an approved `live` mode, then recreate the API. |
| Authentication error / model unavailable | Confirm the environment variable named by `api_key_env` exists in `.env`, is valid for that provider, and the `MODEL_REGISTRY_PATH` / pipeline stage IDs match. Never paste the key into a report. |
| `429 rate_limited` | Wait for `Retry-After` when present. `MAX_RATE_QUEUE_WAIT_S` defaults to 60 seconds per admission. If the predicted wait exceeds the remaining allowance, the API returns 429 before dispatch. Check your provider quota and registry limits. |
| `402 budget_exceeded` | Check `GET /v1/usage`, `MAX_COST_PER_REQUEST_USD`, `TOTAL_BUDGET_USD`, and configured token prices. Do not reset the Redis ledger to bypass a spend limit. |
| `503` readiness/dependency error | Run `docker compose ps` and `docker compose logs --tail=100 api redis qdrant ingest`. Check that Redis and Qdrant are running, ingestion completed, and the required index and local model cache exist. |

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

**Final selection: Gemini 3.8 v1.** It scored **Q 0.8013** with **22/22 cases judged**, so `quality_bar_met` is `true`. Hallucination fell from **8.96% to 1.54%** after verification and repair. The margin above 0.80 was just **0.0013**. Prompts were tuned on these same 22 scenarios, and scenario-specific correctness (**ST 0.545**) was the weakest component. [Final evaluation](reports/final_results.md)

### Cost per answer

At list prices, Flash-Lite v1 averaged **$0.008824** per answer and Gemini 3.8 v1 averaged **$0.017839**. The cheaper Flash-Lite v1 scored **Q 0.493**. Meeting the quality bar required the stronger Gemini 3.8 planner. These estimates include serving and repair calls and exclude judging. Actual charges on the configured free routes were zero. [Optimizer results](reports/optimize.csv)

Run the mock evaluation on the configured Redis/Qdrant network:

```console
python -m planner.evaluation --mock --eval eval/scenarios.jsonl --run-id demo-eval --output data/processed/demo-eval
```

For controlled real scoring, run the retrieval collection and the fixed judge in Docker with the `scripts/`, `eval/`, and `data/processed/` directories mounted, and the existing Redis and Qdrant services running. The scoring step requires explicit approval for the fixed Groq judge to process gold and the rubric. The answer-producing step receives only scenario text and supplied evidence.

```console
python -m scripts.rag_final_evaluation --planner flashlite --version v2
python -m scripts.rag_saved_judge --provider-json-mode --folder flashlite-v2
```

Run optimizer-lite with the assignment command:

```console
uv run optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

The exact command reuses the saved controlled evaluations when they are available locally. It writes `reports/optimize.csv`. If none passes all gates, it publishes the strongest complete configuration with `quality_bar_met: false` and returns exit status 2. Prompt version is part of the candidate identity. Use `--live --config <optimizer-config> --registry <model-registry> --pipeline <pipeline>` for a new search with your own models. The `--saved-rag --demo` thresholds are separate demonstrations under the 0.80 bar.

For deterministic optimizer plumbing tests, use `--mock` with a fresh run ID and output directory. Synthetic trial rows are stored in `reports/optimize_mock.csv`. Retrieval recall and evidence-coverage diagnostics are not assignment submission gates.

## Concurrency, rate limits, and budgets

The live 25-request burst returned **1 success and 24 HTTP 429s**, all with `Retry-After`, after a queue cap replaced the original run's 25 HTTP 504s. The burst ran entirely on Flash-Lite at its configured **1 RPM**. The selected Gemini 3.8 free planner has a separate **5 RPM** limit. The live test did not meet the 25-success requirement. [Live audit](reports/writeup_inputs.md)

Each worker owns request-local state. Redis Lua scripts and Redis server time coordinate the global spend ledger and strict rolling-window RPM/TPM. The service tracks confirmed, reserved, and uncertain expenditure; expired reservations become uncertain rather than refunded. Redis failures fail closed. A request budget remains in process, and every retry, fallback, verifier, repair, and judge attempt passes through the gateway. Advanced daily quotas, provider reset policies, and shared cooldown machinery are deferred.

The Gemini registry uses `quota_scope: model`. Aliases that use the same upstream model and credential share a Redis window. Gemini 3.8 uses the configured America/Los_Angeles daily reset. A daily quota with no time zone uses a rolling 24-hour window. The controlled evaluation can use `--second-gemini-project` to route only Gemini 3.8 planner and repair attempts through `GEMINI_API_KEY_2`. Set that key only for a separate, authorized project. The fixed Groq judge tracks the two authorized accounts independently and records the key label for each judged case.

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
