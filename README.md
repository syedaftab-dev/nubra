<h1 align="center">Nubra Compliance Planner</h1>

<p align="center">
Cited regulatory planning for Indian algorithmic trading, built on the supplied SEBI and NSE documents.
</p>

<p align="center">
<a href="#measured-result">Result</a> ·
<a href="#quick-start">Quick start</a> ·
<a href="#live-example">Example</a> ·
<a href="#how-the-pipeline-works">Pipeline</a> ·
<a href="#assignment-status">Status</a> ·
<a href="#known-limits">Limits</a> ·
<a href="#reproduce-and-verify">Verify</a>
</p>

---

Nubra is a FastAPI service that answers Indian algorithmic-trading compliance questions using the supplied SEBI and NSE documents. It returns a plan with reasons and citations, prohibited actions with alternatives, unresolved questions, and model usage. Citations include the document, physical page, and an exact quote.

## Measured result

> **Gemini 3.8 v1 scored Q 0.8013 on 22/22 judged scenarios**, with `quality_bar_met: true`.

| Metric | Value |
|---|---|
| Quality (Q) | **0.8013** on 22/22 judged scenarios |
| Hallucination | **8.96% → 1.54%** after verification and repair |
| Margin above 0.80 | **0.0013** |
| Weakest component | scenario-specific correctness, **ST 0.545** |

These are saved retrieval evaluation results. Prompts were tuned on these same 22 scenarios, and the holdout was excluded from tuning and selection. The earlier full-context Flash-Lite run was a separate partial experiment with 21/22 cases and mean Q 0.496. [Final evaluation](reports/final_results.md)

At list prices, serving averaged **$0.008824** per answer with Flash-Lite v1 and **$0.017839** with Gemini 3.8 v1. Flash-Lite v1 scored Q 0.493, so meeting the bar required the stronger planner. These estimates include repair and exclude judging. Actual charges on the configured free routes were zero. [Optimizer results](reports/optimize.csv)

### Live model routing

Compose loads `config/models.yaml` and `config/pipeline.yaml`, then overlays the checked-in `config/selected.yaml`. Gemini 3.8 Flash plans with prompt v1, Flash-Lite analyzes and verifies, and the fixed Groq judge is configured for evaluation. Pointing `MODEL_SELECTED_PATH` at an absent file uses the base Flash-Lite pipeline for all three serving stages with empty fallback chains.

The selected live planner can fall back to Flash-Lite after retryable upstream failures. The analyzer and verifier can fall back to Gemini 3.8. Repair uses the model that produced the draft and the judge stays fixed. The measured **Q 0.8013** applies to the fixed-model evaluation with routing fallback disabled. Check `usage.models` for the model used at each stage.

## Quick start

**1. Configure.** Install Docker with Compose v2 and place the supplied corpus in `data/raw/` with the manifest filenames and hashes. Bootstrap validates the bundled index against those files. Copy `.env.example` to `.env`.

```powershell
# PowerShell
Copy-Item .env.example .env
```

```sh
# Linux / macOS
cp .env.example .env
```

Compose and the example environment default to `PLAN_MODE=live`. Add `GEMINI_API_KEY` for Flash-Lite, `GEMINI_API_KEY_2` for Gemini 3.8, and `GROQ_API_KEY` for the fixed judge entry that live startup validates. Set `LIVE_PROCESSING_APPROVED=true` once your provider accounts are authorized to process the supplied data. For a local fixture run without provider keys, set `PLAN_MODE=mock`. [Model and key setup](docs/model-configuration.md)

**2. Start.**

```sh
docker compose up
```

Run `docker compose up --build` only if you ran an older version before and want to refresh the image.

Compose starts the API, Redis, Qdrant, and a one-shot bootstrap job. Wait for HTTP 200 from `/readyz` before planning. A clean checkout with fresh volumes reached readiness in **63.27 seconds** using the prebuilt index and cached Docker build layers. First-time downloads and full ingestion can add time. [Health](http://localhost:8000/healthz) · [Readiness](http://localhost:8000/readyz) · [Startup measurements](reports/fast_start.md)

**3. Try it.** Open [Swagger UI](http://localhost:8000/docs), choose **POST /v1/plan**, then select **Try it out** and submit the sample request. Swagger provides the testing interface.

Live latency varies with provider response time and quota waits. The default Compose request deadline is 600 seconds.

```json
{
  "scenario": "A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do?"
}
```


## Live example

One step from the recorded Gemini 3.8 v1 response for Scenario 1. The saved examples used an isolated live run with its own timeout settings. [Scenario 1](examples/scenario1.json) · [Example run details](examples/README.md)

```json
{
  "step": "Route all client algorithmic orders through broker servers located within India.",
  "why": "Brokers must maintain control and operational oversight by ensuring orders originate from or route across domestic infrastructure.",
  "citations": [
    {
      "document": "11_NSE_2026-04-30_Trading-Software-Circular.pdf",
      "page": 39,
      "quote": "The Algorithmic orders are routed through broker servers located in India."
    }
  ]
}
```

[Full assignment responses and usage](examples/README.md)

## How the pipeline works

| Step | What it does |
|---|---|
| **Index bootstrap** | Restores a versioned archive, with ingestion as a fallback, to keep retrieval reproducible and preserve source pages. |
| **Analyzer** | Turns each scenario concern into bounded search queries so each concern gets evidence. |
| **Hybrid retrieval** | Combines Qdrant dense and sparse search to find relevant clauses and exact terms. |
| **Amendment resolver** | Applies reviewed effective dates and scope so older provisions have the correct authority. |
| **Planner** | Drafts steps, alternatives, and open questions from the supplied evidence. |
| **Citation validation** | Checks evidence IDs, quotations, and applicability before a claim can be returned. |
| **Verifier and repair** | Check support, probe gaps, and allow one corrective pass before unsupported claims are removed. |
| **Response assembly** | Uses trusted citation metadata and includes model usage in the JSON response. |
| **Gateway and Redis** | Apply shared spend controls and per-model quotas across workers. |

## Assignment status

| Requirement | Status | Measured result |
|---|---|---|
| Quality and model selection | **Met** | Met on the 22 judged scenarios. Gemini 3.8 v1 passed the quality and hallucination gates. |
| Three usable live examples | **Met** | 3/3 selected responses were schema-valid and 3/3 contained plan steps. [Example results](examples/README.md) |
| 25 successful live requests in parallel | **Met for Flash-Lite-only HTTP completion** | **25/25 HTTP 200**, 0 HTTP 429, 0 HTTP 504. P50/P95 **245.47s / 368.28s**, wall **372.0s**. Five responses had no plan steps. Latency was dominated by rate-limit queueing. The selected Gemini 3.8 pipeline was outside the test. [Live audit](reports/writeup_inputs.md#25-parallel-live-test-flash-lite-pipeline) |
| Clean Compose startup | **Met** | Met in the measured environment. The bundled index restored in a clean checkout with fresh volumes and cached build layers. |
| Python client | Available | `pip install ./client` installs sync and async clients. [SDK guide](client/README.md) |

The latest burst used local Flash-Lite caps of **14 RPM** and **240,000 TPM**. The selected Gemini 3.8 pipeline was outside this run and has a separate **5 RPM** free-tier limit for its planner. [Earlier live audits](reports/writeup_inputs.md#live-load-audit)

## Known limits

- Docker Compose defaults to a 500-second rate-limit queue allowance (`MAX_RATE_QUEUE_WAIT_S`) within the 600-second request deadline (`REQUEST_DEADLINE_S`). Requests can spend several minutes waiting for quota admission.
- The configured free-tier Gemini 3.8 route allows 5 requests per minute and 20 per day per project. Live planning depends on provider availability.
- Flash-Lite is a weaker planner fallback. If the repair generation call fails with a recoverable provider or output error, `X-Nubra-Repair: skipped` marks the response assembled from already verified items. A response can contain zero plan steps when verification supports none.
- Recorded live responses are in [examples/](examples/README.md).

## Bring your own models and keys

Put your routes in `config/models.yaml`. Replace the example IDs, provider model names, prices, and limits with values for your accounts. Prices are in USD per million tokens. The OpenAI-compatible base URL must expose Chat Completions. Anthropic uses the Messages API.

```yaml
models:
  - id: standard
    api: openai
    base_url: https://provider.example/v1
    api_key_env: OPENAI_API_KEY
    model: your-openai-compatible-model
    price_per_million_tokens: {input: 1.00, output: 4.00}
    limits: {requests_per_minute: 30, tokens_per_minute: 60000}
  - id: reviewer
    api: anthropic
    base_url: https://api.anthropic.com/v1
    api_key_env: ANTHROPIC_API_KEY
    model: your-anthropic-model
    price_per_million_tokens: {input: 3.00, output: 15.00}
    limits: {requests_per_minute: 30, tokens_per_minute: 60000}
```

Add each route's actual `context_window` for retrieval workloads. The registry uses a 2,048-token context when this field is omitted. Set the pipeline output caps below the available context and TPM limits. For an independent judge, configure a dedicated judge model ID.

```yaml
# config/pipeline.yaml
stages:
  analyzer: {model: standard, max_output_tokens: 512, fallback: []}
  planner: {model: standard, max_output_tokens: 4096, fallback: [reviewer]}
  verifier: {model: standard, max_output_tokens: 2048, fallback: []}
  judge: {model: reviewer, max_output_tokens: 2048, fallback: []}
```

Copy `.env.example` to the ignored `.env`. Set the key variables named by `api_key_env`, then set `MODEL_REGISTRY_PATH=config/models.yaml` and `MODEL_PIPELINE_PATH=config/pipeline.yaml`. Compose passes `.env` to the containers. Live runs require `LIVE_PROCESSING_APPROVED=true`. Live optimization and evaluation with an external judge require `LIVE_EVALUATION_APPROVED=true`. Nonzero routes require `LIVE_BILLING_APPROVED=true`.

The checked-in selection references the shipped models. With a different registry, point `MODEL_SELECTED_PATH` at a new path under `config/` before starting the API. Until a selection is written there, serving uses your base stage mappings. [Detailed model setup](docs/model-configuration.md)

### Run optimize

The assignment command is installed as the `optimize` console script.

```sh
optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

From the repository root, use Compose to reach Redis and Qdrant by service name. The `optimize` service uses the installed `optimize` entrypoint and mounts `config/` and `reports/` writable.

```sh
docker compose run --rm optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

On a host that can reach Redis and an already bootstrapped Qdrant index, export `REDIS_URL` and `QDRANT_URL` with host-reachable endpoints. Export your model and approval variables from the previous section. Use a populated local embedding cache at `data/processed/models`, or point `NUBRA_EMBEDDING_CACHE` to its location.

```sh
uv run optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

`docker compose run --rm optimize --help` and `uv run optimize --help` show the same CLI help. The command writes `reports/optimize.csv` and, when a configuration qualifies, `config/selected.yaml`. The CSV includes `quality`, `hallucination`, `cost_per_answer_usd`, `p50_latency_ms`, and `p95_latency_ms` for tried combinations. A custom `MODEL_SELECTED_PATH` changes the selection destination. Run `docker compose up -d --force-recreate api` after writing a live selection so workers load it.

The shipped optimizer caps each case at **$0.05**. If you remove the cap from `config/optimizer-live.yaml`, it derives a conservative ceiling from registry tariffs, token limits, and stage output caps. Budget preflight can reduce the screening sample and take fewer configurations through full evaluation. The fixed judge comes from `stages.judge.model`. With no explicit candidate lists, the optimizer considers every enabled registry model for analyzer, planner, and verifier.

A new run archives old reports under `reports/archive/previous-<UTC timestamp>/`. A matching run identity reuses saved case results. Use a new `--run-id` for a fresh budget. Live runtime depends on model latency, candidate count, quota, and cache reuse. Free-tier quotas can leave incomplete trials. Exit **2** means no combination passed, and the existing selection stays in place.

For a smoke test, use a scratch checkout and set `PLAN_MODE=mock`. The fixture registry and pipeline are `config/models-mock.yaml` and `config/pipeline-mock.yaml`. Set these through `MODEL_REGISTRY_PATH` and `MODEL_PIPELINE_PATH` in `.env` for Compose or in the host environment for `uv`. Mock scores are fixture results. A mock selection is labeled and ignored by live serving. `--saved-rag` is a separate historical replay mode.

### Run the evaluation

```sh
docker compose run --rm evaluate --eval eval/scenarios.jsonl --output reports/eval-run --run-id eval-run
```

Use a new output directory and run ID. This evaluates the configured serving selection and writes per-case and aggregate quality, hallucination, cost, and latency data. Add `--mock` for an offline fixture run. Evaluation exits **1** if quality gates fail.

### Run the tests

In a public clone, skip the provenance test that requires the private holdout file.

```sh
uv run --locked pytest -k 'not test_local_evaluation_jsonl_and_provenance'
uv run --locked ruff check
```

On Windows, use a fresh temporary directory outside the repository for pytest.

```powershell
uv run --locked pytest -p no:cacheprovider --basetemp "$env:TEMP/nubra-pytest-$PID" -k 'not test_local_evaluation_jsonl_and_provenance'
```

With the private holdout file available locally, omit the `-k` filter to run the provenance test too.

### Install the Python client

```sh
pip install ./client
```

## Reports index

| Question | File |
|---|---|
| How good are the answers? | [final_results.md](./reports/final_results.md), [evaluation_cases.csv](./reports/evaluation_cases.csv) |
| What did the model search try? | [optimize.csv](./reports/optimize.csv) |
| Does `docker compose up` work? | [fast_start.md](./reports/fast_start.md), [live_fallback.md](./reports/live_fallback.md) |
| What happens under load? | [25-request Flash-Lite run](reports/writeup_inputs.md#25-parallel-live-test-flash-lite-pipeline), [earlier load runs](reports/writeup_inputs.md#live-load-audit) |


Older working notes and experiments are in [archive/](./reports/archive/).

## Documentation

| Topic | Link |
|---|---|
| Evaluation artifacts | [reports/final_results.md](reports/final_results.md) |
| Evaluation dataset | [docs/evaluation-review.md](docs/evaluation-review.md) |
| Model setup | [docs/model-configuration.md](docs/model-configuration.md) |
| Troubleshooting | [docs/troubleshooting.md](docs/troubleshooting.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
