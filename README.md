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

Prompts were tuned on these same 22 scenarios. [Final evaluation](reports/final_results.md)

At list prices, serving averaged **$0.008824** per answer with Flash-Lite v1 and **$0.017839** with Gemini 3.8 v1. Flash-Lite v1 scored Q 0.493, so meeting the bar required the stronger planner. These estimates include repair and exclude judging. Actual charges on the configured free routes were zero. [Optimizer results](reports/optimize.csv)

> **Fallback.** If the selected planner cannot complete a live request, serving can fall back to the weaker Gemini Flash-Lite model. The measured **Q 0.8013** applies to the evaluated Gemini 3.8 configuration with fallback disabled. Check `usage.models` to see which model answered each stage.

## Quick start

**1. Configure.** Install Docker with Compose v2 and place the supplied corpus in `data/raw/`. Copy `.env.example` to `.env`:

```powershell
# PowerShell
Copy-Item .env.example .env
```

```sh
# Linux / macOS
cp .env.example .env
```

Add `GEMINI_API_KEY` for Flash-Lite, `GEMINI_API_KEY_2` for the selected Gemini 3.8 planner, and `GROQ_API_KEY` for the fixed judge entry required by the live pipeline. Set `LIVE_PROCESSING_APPROVED=true` once your provider accounts are authorized to process the supplied data. [Model and key setup](docs/model-configuration.md)

**2. Start.**

```sh
docker compose up --build
```

A clean checkout with fresh volumes reached readiness in **63.27 seconds** using the prebuilt index and cached Docker build layers. First-time image and model downloads can add time. Check [health](http://localhost:8000/healthz) and [readiness](http://localhost:8000/readyz). [Startup measurement](reports/fast_start.md)

**3. Try it.** Open [Swagger UI](http://localhost:8000/docs), choose **POST /v1/plan**, then select **Try it out** and submit the sample request. Swagger provides the testing interface.

This can take 1-2 minutes so please wait.
```json
{
  "scenario": "A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do?"
}
```


## Live example

One step returned by the live selected pipeline for [Scenario 1](examples/scenario1.json).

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
- Flash-Lite is a weaker fallback. Check `usage.models` to see which model answered. If repair fails, `X-Nubra-Repair: skipped` marks a response containing the items already verified.
- Recorded live responses are in [examples/](examples/README.md).

## Reproduce and verify

For the mock evaluation command, use the supplied scenario file and a locally reachable Redis and Qdrant index. The linked report contains the measured live results.

```sh
uv run python -m planner.evaluation --mock --eval eval/scenarios.jsonl --output data/processed/eval --run-id smoke
uv run optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
uv run --locked pytest
uv run --locked ruff check
```

Use `--saved-rag` to restrict optimization to local saved judgments.

# Reports index

| Question | File |
|---|---|
| How good are the answers? | [final_results.md](./reports/final_results.md), [evaluation_cases.csv](./reports/evaluation_cases.csv) |
| What did the model search try? | [optimize.csv](./reports/optimize.csv) |
| Does `docker compose up` work? | [fast_start.md](./reports/fast_start.md), [live_fallback.md](./reports/live_fallback.md) |
| What happens under load? | [writeup_inputs.md](./reports/writeup_inputs.md#live-load-audit) |


Older working notes and experiments are in [archive/](./reports/archive/).

## Documentation

| Topic | Link |
|---|---|
| Evaluation artifacts | [reports/final_results.md](reports/final_results.md) |
| Evaluation dataset | [docs/evaluation-review.md](docs/evaluation-review.md) |
| Model setup | [docs/model-configuration.md](docs/model-configuration.md) |
| Troubleshooting | [docs/troubleshooting.md](docs/troubleshooting.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
