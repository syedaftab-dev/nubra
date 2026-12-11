# Nubra Compliance Planner — Complete Project Assessment

**Assessment date:** December 11, 2026, Asia/Calcutta.  
**Workspace:** `F:\Assignments\nubra`.  
**Assessed Git base:** `main`, `1544397` (`docs: prepare Stage 2A authority review packets`), plus the current uncommitted working tree.  
**Primary acceptance reference:** [Original assignment PDF](<../AI Engineer Intern Assignment (1).pdf>), three pages, SHA-256 `82453b831d9da01b1f62ba31ca25ab2200c3fd16e8b55028bb7f49f022a4a855`.

This assessment inspects source, configuration, tests, history and existing results. It makes no application changes, calls no external inference providers, installs no dependencies and runs no new experiments. Test and performance figures below are **recorded results**, not new test executions during this assessment. Holdout answers were not opened.

## 1. Executive summary

The system implements an amendment-aware regulatory RAG service for the supplied SEBI/NSE corpus. It decomposes a hypothetical business scenario, retrieves evidence from Qdrant, attaches amendment and conflict information, generates an internal plan, checks quotation binding and claim support, permits one repair, and assembles the assignment's public response schema. Redis coordinates budget reservations and rolling model quotas across workers. An independently installable SDK, fixed-judge evaluation runner, optimizer-lite and reusable index bootstrap are present.

**The infrastructure is substantially implemented and verified with deterministic inference. The central live regulatory deliverable is not demonstrated.** The latest recorded three-example smoke test produced valid responses, each containing zero plan items, zero prohibitions and one open question. These are integration successes, not satisfactory answers to the assignment examples. There is no completed real 22-scenario quality run and no genuinely qualifying selected configuration. The preserved optimizer evaluated mock configurations, reached approximately **0.05985 quality**, and correctly published no selection. [Submission evidence](submission_summary.json), [status report](submission_status.md), [optimizer results](optimize.csv).

The strongest completed areas are corpus preparation and index publication, strict citation infrastructure, async API/SDK contracts, Redis accounting and rolling-window enforcement, fault injection, and reproducible local mock operation. Recorded current verification is **199 server tests**, a later **79-test focused run**, and **40 independently installed SDK tests**. These counts overlap and must not be added into a single unique-test total. Ruff and whitespace checks passed. [Recorded checkpoint](../data/processed/submission/checkpoint.json), [server tests](../tests/), [SDK tests](../client/tests/test_client.py).

Critical gaps are a usable authorized provider path, actual grounded answers, actual quality and hallucination measurements, and feasible optimization. OpenRouter's last authenticated preflight returned HTTP 401. Groq catalog authentication succeeded and a prior synthetic analyzer fixture succeeded, but the recorded workflow still awaits Groq-specific processing/retention confirmation. That is a recorded operational permission gate, not evidence that public regulatory text is forbidden by Groq or that ZDR is universally required. No new provider check was made for this report. [Preflight](../data/processed/final-quality/live_preflight.json), [provider history](final_validation_summary.json).

**Verdict:** suitable for a clearly labeled local engineering/mock demonstration; not ready to claim full assignment compliance, live regulatory correctness, or `Q >= 0.80`. Submission materials exist locally, but the current implementation and reports remain uncommitted and unpublished. The HR email's exact deadline, submission address and private-repository access requirements remain **UNVERIFIED**. Older plans specify December 13; the emergency instruction says the deadline is today. This report does not resolve that discrepancy without HR's email.

## 2. Assignment requirement compliance

### 2.1 Interpretation of status

- **COMPLETE** means the implementation or document exists with relevant recorded verification. Its evidence class is stated; completion of a mock-tested mechanism does not imply real-model quality.
- **PARTIAL** means important implementation exists, but required behavior or demonstration remains incomplete.
- **MISSING** means the required deliverable or successful result is absent from the inspected evidence.
- **UNVERIFIED** identifies facts that cannot be established from the repository. It does not substitute for a passing result.

The quoted requirements below come from the original PDF, not the expanded HLD. References to functions identify the actual implementation rather than a proposed design.

### 2.2 Functional and operational requirements

| PDF section and exact requirement | Status | Implementation and verification | Remaining limitation |
| --- | --- | --- | --- |
| §3: “Build a Compliance Planner.” | PARTIAL | [Workflow](../planner/workflow.py) `compile_workflow`, [API](../planner/api.py) `create_app`; three latest mock examples return schema-valid HTTP 200. | No successful real regulatory end-to-end answer has been recorded. |
| §3 Plan: “the steps and conditions needed, each with the rule that requires it and a citation (document, page, short quote).” | PARTIAL | [Planner](../planner/planning.py) `PlanItem`, [citation binding](../planner/citations.py) `bind_citation`, [response assembly](../planner/plan_api.py) `assemble_response`; focused schema/citation tests exist. | Latest smoke returns no plan items; useful compliant plans are not established. |
| §3 Not allowed: “anything in the scenario that the rules forbid, with the nearest allowed alternative.” | PARTIAL | `NotAllowedItem`, semantic verification of alternatives, trusted response citations; prohibition fixtures in [verification tests](../tests/test_verification.py). | Real prohibition detection and quality of alternatives are unmeasured. |
| §3 Open questions: “points the documents do not settle. Say so; do not guess.” | PARTIAL | [Completion](../planner/completion.py) `verify_and_repair`, `_gap_findings`; unresolved findings and evidence-insufficiency handling are implemented. | A generic open question after failed coverage does not prove that the law is genuinely unsettled. Latest mocks contain only open questions. |
| §3: “Use only the documents we give you” | COMPLETE, implementation boundary | [Corpus manifest](../config/corpus_manifest.yaml), [documents](../planner/documents.py) `load_sources`, source hashes and trusted evidence IDs; no external regulatory knowledge source in serving retrieval. | Model compliance with evidence-only instructions still needs real semantic testing. This report makes no independent legal ruling. |
| §3: “Where two documents conflict, the rule currently in force wins, and the answer should say which document it relied on.” | PARTIAL | [Resolver](../planner/amendments.py) `annotate`, `resolve`, `quote_status`; reviewed edges, effective dates, conservative uncertainty and trusted document names; [scope regressions](../tests/test_quote_scope.py). | Real interpretation is unmeasured; genuine unresolved contradictions remain open. Historical scope reports and current activation metadata differ, as explained in §7. |
| §3: “build for scenarios like these, not for these three.” | PARTIAL | Typed generic elements/queries, 22 optimization scenarios, two adversarial-category cases; no serving lookup keyed by gold scenario ID. | Generalization to new real scenarios and the assessor's private cases is UNVERIFIED. |
| §4.1: “any model served through an OpenAI-compatible API (Chat Completions) or the Anthropic Messages API.” | PARTIAL | [Adapters](../planner/gateway/adapters.py), [gateway tests](../tests/test_gateway.py), generic operator-approved live runtime; both wire contracts have fixtures. | Real production pipeline through both protocol families has not been demonstrated. “Any model” remains conditional on supported context, structured output and usage behavior. |
| §4.1: “Adding or swapping a model must need a config change only, no code change.” | COMPLETE, mechanism | [Model schema](../planner/config.py) `ModelConfig`, [routing](../planner/gateway/routing.py), stage routes, selected-config loading; configuration tests and generic endpoint retry test. | Catalog entries are not availability guarantees; operators must configure compatible limits and credentials. |
| §4.1 minimum model entry fields shown in the PDF | COMPLETE | Model entries support `id`, `api`, `base_url`, `api_key_env`, `model`, `price_per_million_tokens`, `limits`; YAML examples in [models](../config/models.yaml). | Some stored prices are explicitly notional, not invoices; account quotas need independent verification. |
| §4.2: “tests combinations … and picks the cheapest combination that meets a quality bar.” | PARTIAL | [Optimizer](../planner/optimizer.py) `search`, planted-cost evaluator tests in [test_optimizer.py](../tests/test_optimizer.py); reference, sweeps, finalists and cheapest feasible selection. | Real feasible configuration is absent. The search picks the cheapest evaluated feasible finalist, not a proof of the global optimum over all combinations. |
| §4.2: “how you search, and how you cap the money the search spends” | COMPLETE, mock-tested | Redis optimizer namespace, conservative per-case reserve, judge accounting, versioned cache, one backtrack; budget exhaustion and infeasibility tests. | Actual free-provider search throughput and quota feasibility remain UNVERIFIED. |
| §4.2 exact command: `optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5` | COMPLETE, entry point; PARTIAL, live execution | [pyproject.toml](../pyproject.toml) console script and [CLI](../planner/cli.py) `optimize_main`; installed help/entry point verified in the submission checkpoint. | Default real setup stopped at processing approval; no successful qualifying real execution. |
| §4.2: “writes config/selected.yaml (the chosen model for each step)” | PARTIAL | `publish_selection` uses atomic replacement only for feasible results; serving reads selection; infeasible-preservation tests. | `config/selected.yaml` is absent because no qualifying run exists. Fabricating it would be incorrect. |
| §4.2: “reports/optimize.csv (every combination tried: quality, hallucination rate, cost per answer, p50/p95 latency)” | COMPLETE, mock artifacts | [CSV](optimize.csv) has all six attempted mock trials and required columns; [before/after report](before_after.json) preserves detailed trials. | No real comparison table. Historical null hallucination and cache-sensitive latency need the interpretation in §4. |
| §4.2: “different set of models … adapt without code changes.” | COMPLETE, deterministic tests | Configured candidate IDs, dynamic registry, single-model and failed-candidate tests. | No full multi-provider real search has validated this adaptation. |
| §4.3: “Serve at least 25 requests in parallel without breaking … rate limits” | COMPLETE, synthetic audit | Recorded two-worker 25/25 replay and original 100/100 multi-worker audit; independent provider logs and rolling-window checks, zero recorded invariant violations. [Audit](../audit/README.md), [25-request replay](final_validation_summary.json). | No 25-request real-provider benchmark; results depend on feasible synthetic quotas. |
| §4.3: “Retries with backoff, timeouts, and fallback to another model” | COMPLETE, injected-failure tests | [Gateway](../planner/gateway/service.py), HTTP 429/500/timeout audit and fallback fixtures; six fault-injected requests recovered. | Real-provider recovery under regulatory prompts remains UNVERIFIED. Runtime fallback is deliberately disabled during controlled evaluation/search. |
| §4.3: “a per-request cap and a total budget (settable by environment variable)” | COMPLETE, conservative accounting mechanism | [Settings](../planner/config.py), request context, [Redis ledger](../planner/gateway/redis_budget.py); atomic budget rejection and concurrent tests. | Absolute billing guarantees depend on truthful prices and safe token bounds; estimation violations are recorded and fail closed rather than hidden. |
| §4.3: “fail cleanly with a clear error; never overspend.” | PARTIAL, strong tests | Structured `budget_exceeded` responses; global-budget audit had 25 HTTP 402 responses and confirmed synthetic spend below its cap. | The provider's actual invoice is UNVERIFIED. A response exceeding the reserved token bound cannot retroactively prevent provider spend; the gateway detects and records that breach. |
| §4.3: “Cost and token totals must stay correct under parallel load.” | COMPLETE, synthetic reconciliation | Independent receipts versus Redis confirmed/reserved/uncertain totals; 100-request audit records 60,000 input and 36,000 output tokens and $0.132 synthetic confirmed spend. | Ambiguous outcomes retain uncertain cost; known token totals intentionally exclude unreported usage. |
| §4.4 exact `POST /v1/plan` request and response | COMPLETE, contract and mock integration | [Plan API schemas](../planner/plan_api.py), API and installed SDK tests. `usage.models` is now a list of `{step, model}` objects, correcting the earlier dictionary. | Grounded live content is still missing even though the response shape is correct. |
| §4.4: “max_cost_usd optional” | COMPLETE | `PlanRequest`, server cap combination, SDK configurable request budget; request-validation/budget tests. | The request cannot increase the operator's global or per-request ceiling. |
| §4.4: JSON error envelope “with a fitting HTTP status” | COMPLETE | `GatewayError.as_api_error`, API exception handlers, SDK error parser; budget 402, validation 422, rate limit 429 and dependency 503 coverage. | New provider-specific errors need continued normalization tests as encountered. |
| §4.5: `pip install ./client`, typed objects, sync/async, exceptions, retries, own tests | COMPLETE | [SDK package](../client/pyproject.toml), [_client.py](../client/src/nubra_client/_client.py), [models](../client/src/nubra_client/models.py), [errors](../client/src/nubra_client/errors.py); exact isolated install and 40 tests, installed sync/async API smoke. | No automatic replay of ambiguous potentially billed POSTs; this conservative behavior is intentional. |
| §4.6: “At least 20 scenarios in eval/scenarios.jsonl” with key points/citations | COMPLETE, local dataset | 22 cases and 57 key points, frozen SHA-256 below; [evaluation loader](../planner/evaluation.py) validates the optimization set. | Dataset is currently untracked. Source-derived evaluation material must remain within the authorized assignment distribution. |
| §4.6: “at least 3 where something is not allowed, 3 … do not settle, and 2 … amended or replaced.” | COMPLETE | Actual categories: general 8, not_allowed 5, unsettled 4, amended 3, adversarial 2. Expectation flags include 6 prohibition and 5 open-question cases. | Categories and flags differ intentionally; they are not interchangeable counts. |
| §4.6: “Report accuracy, hallucination rate … cost per answer and latency. Explain how you measure each.” | PARTIAL | [Evaluation](../planner/evaluation.py) `score`, `aggregate`; machine-readable per-case and aggregate mock results; formula documented in §4. | Actual regulatory-model quality, hallucination, cost and latency are MISSING. A plumbing mock is insufficient evidence. |
| §4.7: “docker compose up starts the service.” | PARTIAL | [Compose](../docker-compose.yml), [Dockerfile](../Dockerfile), successful isolated startup, metadata bootstrap and final health/readiness. | Fresh users need supplied corpus, local model-cache preparation and configuration. Default `PLAN_MODE=disabled` does not supply a working planner. Clean live startup is UNVERIFIED. |
| §4.7: README explains models/keys, optimize, evaluation and tests | COMPLETE, documentation exists | [README](../README.md), SDK and audit guides, generic live configuration. | Some historical commands refer to older images or removed experiment helpers; the current commands and prerequisites in §10 take precedence. |

### 2.3 Submission, write-up and process requirements

| Exact requirement | Status | Evidence and limits |
| --- | --- | --- |
| §2: “You have 7 days. Your exact deadline is in HR's email.” | PARTIAL / timing UNVERIFIED | Original PDF is present. HR email is unavailable; no evidence establishes exact cutoff or timezone. Conflicting planning dates must not override HR. |
| §2: “a link to your Git repository” and private access as instructed | PARTIAL | Existing repository and full history are present. Current changes are uncommitted; remote publication of this state and HR access are UNVERIFIED. |
| §2 and §5: PDF “max 2 pages” | COMPLETE, format | [final_writeup.pdf](final_writeup.pdf) was checked at two pages, with rendered previews. [Source](final_writeup_source.md) identifies measured versus missing results. |
| §2: “Keep your full commit history; do not squash it.” | COMPLETE locally | Sixteen commits from `f1ba727` through `1544397` remain. No history rewriting was performed for this assessment. |
| §5: pipeline and document preparation | COMPLETE | Two-page write-up describes implemented pipeline, source preparation and retrieval. |
| §5: search and results table | PARTIAL | Mock search table is supplied, explicitly labeled. Real search results remain absent. |
| §5: “Cost per answer before and after your optimisation” | PARTIAL | Synthetic $0.000960 versus $0.000480 is documented, with failed quality gate. No qualifying real before/after result. |
| §5: “One wrong or invented answer your system produced” and corrective action | PARTIAL | Deliberately fabricated `fake` evidence ID is rejected in deterministic regression fixtures; negation and numeric tests exist. A spontaneous real-answer incident has not been measured. |
| §5: parallel/provider failure and fix | COMPLETE, synthetic evidence | Independent fault injection, strict quota checks, accounting and fail-closed behavior are documented. Live fault recovery remains unverified. |
| §5: “next with another week” | COMPLETE | Write-up prioritizes permitted real verification, observed correctness fixes, qualifying optimization and final holdout. |
| §6: “Never commit API keys. Use environment variables; include a .env.example.” | COMPLETE within recorded scan limits | `.env.example`, ignored `.env`, secret references; scan found zero current-credential matches in 139 candidate files and 255 historical blobs. This is not proof against every possible historical secret. [Hygiene record](../data/processed/submission/hygiene.json). |
| §6: understand and change submitted code; live extension interview | UNVERIFIED | Cannot be established through automated repository inspection. Human preparation and explanation remain necessary. |
| §6: “engineering exercise, not legal advice.” | COMPLETE, assessment framing | Regulatory outputs are engineering results requiring source verification; no legal-advice guarantee is made here. |

### 2.4 Mandatory requirements versus internal targets

The original assignment explicitly requires the optimizer's `--min-quality 0.8`, useful cited answers, 25 parallel requests, spending caps, the API/SDK, evaluation and submission artifacts. It does **not** prescribe a retrieval recall threshold, 75% weighted evidence coverage, a particular context size, dense model, reranker, Redis, Qdrant, LangGraph, 22 rather than 20 scenarios, or a holdout set. Those are project design choices or additional engineering controls.

The project adopted `Q = 0.6 KP + 0.2 GC + 0.2 ST`, hallucination <= 0.05, recall@10 >= 0.80, pooled recall@40 >= 0.90, context coverage >= 0.75 and a 6.5k evidence-token diagnostic cap. Failure to meet a retrieval target alone is not an assignment submission gate. Missing real answers and real quality evidence are substantive assignment gaps. [HLD](../docs/HLD.md), [project plan](../docs/project-plan.md), [emergency acceptance checklist](submission_status.md).

## 3. Actual architecture

```mermaid
flowchart TD
    RAW[16 supplied files, read only] --> EXTRACT[PDF extraction / Word conversion / reviewed OCR]
    EXTRACT --> CHUNK[Page-bounded chunks and trusted source metadata]
    CHUNK --> EMB[Local BGE dense + BM25 sparse vectors]
    EMB --> STAGE[Validate staging collection]
    ART[Versioned local index artifact] --> STAGE
    STAGE --> ALIAS[Atomic Qdrant publication alias]
    SDK[Typed sync / async SDK] --> API[FastAPI workers]
    API --> ANALYZE[Typed scenario analysis]
    ANALYZE --> RET[Hybrid concern queries + sparse scenario retrieval]
    ALIAS --> RET
    RET --> SELECT[Concern allocation / dedup / page diversity]
    SELECT --> RES[Reviewed amendment / conflict resolution]
    RES --> PLAN[Internal unverified draft]
    PLAN --> CHECK[Deterministic citation and coverage checks]
    CHECK --> GAP[Targeted gap retrieval and annotation]
    GAP --> VERIFY[Batched semantic claim and gap verification]
    VERIFY --> REPAIR[At most one repair and revalidation]
    VERIFY --> FINAL[Verified claims or honest open questions]
    REPAIR --> FINAL
    FINAL --> API
```

### 3.1 Document preparation and indexing

[documents.py](../planner/documents.py) validates the manifest and file hashes, converts Word input using local tooling, extracts physical/converted PDF pages, classifies source segments and applies designated OCR overrides. Original files remain under ignored, read-only input paths. Trusted text and source provenance are separate from model-generated claims. The index records **16 documents, 600 extracted/converted pages and 1,267 chunks**. The PDF's “about 640 pages” is approximate; the measured pipeline count is 600, not an independently reconciled claim of a missing document.

[indexer.py](../planner/indexer.py) `page_chunks` uses `RecursiveCharacterTextSplitter` with a default 320-token size and 60-token overlap configuration, section/page metadata and stable chunk identities. Observed chunk lengths were 6–322 BGE tokens, mean 239.58, p95 321. No observed chunk reached the 512-token dense limit. Actual overlap depends on segments and splitter boundaries; the configured overlap does not prove every adjacent chunk overlaps. [Retrieval diagnostics](retrieval_improvement.md).

[embeddings.py](../planner/embeddings.py) uses local `BAAI/bge-small-en-v1.5`, 384-dimensional dense vectors, the BGE query instruction, and `Qdrant/bm25` sparse vectors. Query embedding work runs outside the event loop and is bounded by a local semaphore. Qdrant stores named dense cosine and sparse IDF vectors plus trusted payload metadata. No provider LLM is required for embedding generation.

[bootstrap.py](../planner/bootstrap.py) reuses a versioned compressed JSONL artifact when corpus, embedding and schema identities are compatible. Compatible index generations with changed review metadata copy trusted vectors/text into a newly published generation with updated payloads. Incompatible/missing artifacts fall back to full ingestion. Publication changes the alias only after a complete collection passes validation. It does not publish an incomplete index or delete the working collection during preparation.

The recorded artifact is **3,874,539 bytes** compressed and **11,513,510 bytes** uncompressed. Clean restoration took **12.522 s**, fallback full ingestion **533.230 s**, and an unchanged repeat **16.326 s**. The later submission metadata synchronization took **19.121 s**. These are different startup paths; their timings must not be interchanged. Verification recorded all **1,267** points retaining identical vectors, text and anchors. [Task 011 artifacts](../data/processed/task011/verification.json), [restore](../data/processed/task011/restore-result.json), [fallback](../data/processed/task011/fallback-result.json).

### 3.2 Analyzer, retrieval and evidence selection

[analyzer.py](../planner/analyzer.py) defines typed element IDs, actors, practices and retrieval queries. `analyze_scenario` uses `ModelGateway.generate_json`, with scenario text framed as untrusted data. Validation enforces up to three queries per element and eight total. Tests use deterministic analyzer responses; a successful fictional live analyzer fixture does not establish regulatory decomposition quality.

[retrieval.py](../planner/retrieval.py) supports dense, sparse and hybrid modes. Hybrid uses Qdrant prefetch for both legs and `Fusion.RRF`. `search_many` combines query rankings using reciprocal ranks with `1 / (60 + rank)` and deduplicates by chunk ID. These are distinct fusion layers.

**Current serving default** is `RETRIEVAL_PROFILE=sparse_page_diverse`, 12 initial chunks. It still uses hybrid concern queries: [pipeline.py](../planner/pipeline.py) retrieves up to 32 results per concern, obtains up to 60 sparse results for the raw scenario, reserves concern coverage, then fills with linked sparse passages while preferring physical-page diversity. Raw sparse-only hits without a concern link are not automatically selected. Multiple complementary chunks from one page remain possible.

`_allocate_evidence` prioritizes unrepresented elements and preserves `by_element` mappings. `_sparse_page_context` applies a 4,800-token seed limit. Settings cap combined evidence at 6,000 local BGE text tokens, with a 600-token gap reserve. These are evidence-token limits, not full provider prompt/output limits. Amendment expansion can increase the final passage count beyond the initial 12. The alternative `analyzer_rrf` flag uses the earlier eight-chunk allocator. Experimental cards, adaptive retrieval and the CPU reranker are absent from the current serving path. [Settings](../planner/config.py), [workflow wiring](../planner/workflow.py).

### 3.3 Amendment and conflict resolution

[amendments.py](../planner/amendments.py) represents whole-document supersession, partial amendments and clarifications, with source/target anchors, sections, dates and human review. It does not infer repeal from recency alone. All a01–a11 relationships and c01–c05 conflict records currently carry `human_approved`; conflict record approval does not settle the underlying legal disagreement.

Internal statuses are `candidate`, `review_required`, `historical`, `future`, `superseded`, `amended` and `ambiguous`. Report/user labels CURRENT and UNRESOLVED describe eligibility and uncertainty; they are not a replacement for the actual enum values. Quote-level scopes bind normalized source phrases, document hashes and chunk identities. Outside a successfully confirmed scope, that particular record does not contaminate unrelated wording. Failed/missing bindings retain conservative behavior. Other active records can still restrict the same citation.

The current YAML marks c01–c05 and a09 scopes `human_approved`, unlike the earlier proposal report. c01 preserves the opposing registration wording in doc_11 p42 and trusted OCR in doc_03 p3. c02/c03 distinguish later static-IP restrictions from unresolved classification/older wording. c04 is a clarification; c05 records overlap rather than an additional substantive contradiction. a09 retains its clarification kind and conservative handling outside confirmed scope. These are observed code/configuration decisions, not freshly established regulatory interpretations.

### 3.4 Planner, deterministic validation, verifier and repair

[planning.py](../planner/planning.py) defines `UnverifiedPlanDraft` with plan, not_allowed and open_questions. Claims reference element IDs and supplied evidence IDs with quotations. Source text and scenario text are untrusted prompt data. Drafts remain internal until validation and verification.

[citations.py](../planner/citations.py) rejects unknown evidence, invalid element IDs, absent mandatory citations, unavailable source text, inactive/historical/future/superseded evidence, revision-marked text, quarantined pages and missing trusted OCR on overrides. Quotes must match trusted normalized source spans with word/numeric boundaries and a 6–40 word limit. Unconfirmed possible amendment scope remains conservative. Disputed quote spans cannot support current-rule claims. Exact binding is deliberately separate from semantic entailment.

[quote_matching.py](../planner/quote_matching.py) normalizes typography/whitespace and preserves regulatory meaning. A narrow trusted-source-only repair handles the visible `threshold2` footnote marker in doc_01 p2 when the matching definition/sequence is present. This is not a general removal of digits. Doc_03 p3 uses OCR so the visible negation is retained. [Safety tests](../tests/test_quote_scope.py), [verification tests](../tests/test_verification.py).

[verification.py](../planner/verification.py) `probe_gaps` retrieves missing concern evidence and applies amendment annotation before `verify_batch`. A single batch classifies claim/alternative support as supported, partial or unsupported and assesses gaps. [completion.py](../planner/completion.py) permits at most one planner repair, rechecks repaired claims including semantic support, removes unsupported claims and preserves unresolved coverage as questions. Genuine conflict outputs preserve the opposing readings and source names when the required evidence/verdict is present. This does not guarantee that every live model will supply a sufficient initial draft.

### 3.5 Orchestration, API and response provenance

[workflow.py](../planner/workflow.py) compiles four thin graph nodes once per worker: retrieve → resolve → plan → verify. Verification/repair logic is an independently testable function; the graph does not add another loop. Per-request contexts isolate deadline, model choices, usage and spending. FastAPI lifespan owns shared clients and warms local embeddings. [runtime.py](../planner/runtime.py) builds distinct mock and approved-live runtimes.

[plan_api.py](../planner/plan_api.py) assembles physical page references, document names and normalized verified quotation spans from the evidence store. It aggregates gateway attempts into costs/tokens/model usage. The latest wire contract uses a **list** for `usage.models`. Older reports containing a dictionary describe the pre-fix API.

`/healthz` is process liveness. `/readyz` checks Redis, Qdrant, published collection schema/fingerprint/count, and configured runtime readiness. A ready response with `PLAN_MODE=disabled` is infrastructure readiness and does not establish availability of planning or a provider. Latest two-worker mock deployment returned HTTP 200 for both endpoints. [Readiness record](../data/processed/submission/final_readiness.json).

## 4. Model gateway, evaluation and optimization

### 4.1 Configured routes and observed provider status

The following are **repository model IDs and historical observations**, not freshly checked provider catalogs. No provider was contacted for this report. Configuration is not proof that a route remains available.

| Source/configuration | Models or exact provider IDs | Observed status and confidence |
| --- | --- | --- |
| `config/models.yaml`, OpenRouter | `liquid/lfm-3-1.7b:free`, `google/gemma-4-26b-a4b-it:free`, `google/gemma-4-31b-it:free`, `recursive/flint-v1.1:free`, `meta/muse-ember-1.1:free` | Catalog/free-route configuration exists. Flint/Liquid had earlier working synthetic probes. Latest authenticated account preflight is HTTP 401, blocking current inference. Continued availability UNVERIFIED. |
| Same registry, Groq | `openai/gpt-oss-20b`, registry ID `groq-oss20` | Disabled in the base registry. Stored nonzero tariff is not permission to spend. Synthetic structured-output attempts failed schema validation in later fixtures. |
| `config/final-verification-models.yaml`, Groq | `qwen/qwen3.8-27b`, `openai/gpt-oss-20b` | Synthetic-only configuration. Qwen fixture succeeded at 722 input / 382 output tokens, about 1.594 s. OSS20 fixtures failed schema validation. No regulatory answer was generated. |
| Same fixture, Cloudflare | `@cf/meta/llama-3.1-8b-instruct-fp8-fast` | Metadata/eligibility unresolved. Earlier non-fast model was not in the account catalog. Authentication or metadata alone is not successful inference. |
| `config/provider-probes.yaml`, Gemini | Historical `gemma-4-31b-it` fixture | Previous synthetic fixture succeeded at 304 input / 334 output tokens, about 31.172 s. Current regulatory use/limits UNVERIFIED; user requested minimal Gemini use. |
| Mistral | Provider check records, no successful serving selection | Existing report says the checked Free mode excluded API inference. Whether the user's account now has an eligible allowance is UNVERIFIED. No new billing or plan check occurred. |
| Anthropic Messages | Configurable adapter rather than an established live route | Fixture-tested request/response normalization. No recorded live Anthropic regulatory run. |
| Local generation | No verified local generative endpoint | Local embeddings are available; that is not a local planner/judge. |

Sources: [base registry](../config/models.yaml), [final fixture registry](../config/final-verification-models.yaml), [provider probe configuration](../config/provider-probes.yaml), [recorded provider results](final_validation_summary.json), [latest preflight](../data/processed/final-quality/live_preflight.json).

The base OpenRouter development caps are 5 RPM, 8,192 TPM and 12 requests/day in configuration. The Qwen fictional fixture uses deliberately smaller local caps of 1 RPM, 8,000 TPM and 3 requests/day. Neither is proof of an account's current quota. Daily fields are represented, but advanced distributed daily-quota enforcement is deferred. A real 22-case evaluation/search must fit independently verified daily allowances; the mock throughput does not establish that it will.

### 4.2 Gateway behavior and configurable switching

[ModelGateway](../planner/gateway/service.py) routes analyzer, planner, verifier, repair and judge through custom HTTPX adapters. Stage configuration determines model IDs, output limits and fallbacks. The gateway validates structured JSON locally, tracks every attempt, enforces deadlines, performs bounded retries/reasks, reserves spend and quota before HTTP dispatch, and reconciles known versus ambiguous usage. Empty content is retryable; exhausted output limits are distinguished from malformed output. Configurable output caps and reasoning parameters avoid assuming that every provider exposes the same completion behavior.

The approved live path uses `LIVE_PROCESSING_APPROVED`, leaves `LIVE_BILLING_APPROVED=false` by default, and requires separate permission for an external gold-rubric judge through `LIVE_EVALUATION_APPROVED`. These are operator attestations, not automatic verification of provider policy. The code rejects nonzero-priced available models without billing approval. Consequently, a free route with nonzero **notional** pricing in its registry can be blocked too; operators should distinguish actual zero-charge allowances from hypothetical comparison tariffs rather than enabling billing to bypass the guard. [Live runtime](../planner/runtime.py), [settings](../planner/config.py), [gateway guide](../docs/gateway.md).

### 4.3 Evaluation methodology

[evaluation.py](../planner/evaluation.py) validates the optimization split, runs the existing graph with fallback disabled and uses a fixed batched judge. The judge receives the answer and evaluation rubric through the gateway; gold is not analyzer/planner input or serving retrieval data. An external judge therefore needs explicit permission for that evaluation material or should run on a permitted local endpoint. Holdout data is excluded from this workflow.

- **KP** is weighted key-point recall. The judge maps key points to final items; item type, deterministic validity and semantic support gate credit.
- **GC** is weighted gold citation-anchor coverage among key points with acceptable citations. It requires an appropriate matched final item and intersection with acceptable document/page anchors. It is not a free-standing citation precision score or complete legal-equivalence metric.
- **ST** is the mean of scenario checks: expected prohibitions/open questions, the judge's overall scenario correctness, required source reliance and applicable exclusions.
- Normal-case **Q = 0.6 KP + 0.2 GC + 0.2 ST**. If GC is unavailable because the case has no cited gold anchors, the implementation divides the remaining weighted sum by 0.8. This edge case must be disclosed when comparing aggregate scores.
- Hallucination is unsupported/invalid affirmative claims divided by affirmative claims, separately before and after repair. Current aggregation reports **null when there are no claims**. Open questions are not affirmative claims.
- Answer latency, evaluation/judge latency, runtime-model cost, judge cost, uncertain spend and attempt identities are recorded separately. Aggregate means include explicit failure/schema gates. Quality is macro-aggregated across cases; retrieval diagnostics often use 21 gold-bearing scenarios instead.

The original Task 007 mock aggregate had 22 valid schemas, KP **0**, GC **0**, ST **0.291667**, Q **0.0598485**, p50 **308.614 ms**, p95 **633.796 ms**, and $0.028160 synthetic total including $0.007040 judging. It returned zero affirmative claims. Its saved hallucination `0.0` is a historical zero-denominator convention and must be read as **undefined**, not a demonstrated zero hallucination rate. [Original mock aggregate](../data/processed/task007-mock/aggregate.json).

### 4.4 Optimizer-lite search and actual results

```mermaid
flowchart LR
    REG[Configured registry and fixed judge] --> REF[Full reference evaluation]
    REF --> SWEEP[One-stage substitutions on stratified subset]
    SWEEP --> COMB[Combine cheaper proxy-passing stages]
    COMB --> FULL[Full finalist evaluation]
    FULL --> BACK[At most one corrective backtrack]
    BACK --> FEAS[Cheapest fully evaluated feasible finalist]
    REF --> FEAS
    FEAS -->|passes gates| WRITE[Atomic selected.yaml]
    FEAS -->|none feasible| KEEP[Preserve selection and report infeasibility]
```

`search` selects stratified cases by scenario category; the recorded mock sweep had five cases. Analyzer proxy assesses evidence/element coverage; planner proxy uses fixed-judge quality; verifier proxy uses claim F1 and gap agreement relative to the fixed reference. These proxies filter candidates; full finalist quality remains the promotion gate. The default highest-price reference is a configurable starting strategy, not evidence that a provider or model has higher quality.

`ExperimentGateway` caches validated successful calls using a versioned fingerprint including stage, configured model, prompt/input messages, output settings, schema, index fingerprint and as-of date. The cache is an in-memory dictionary within an optimizer process; persistent reuse across executions is not implemented by this class. Failed cases do not populate the successful cache. Budgeting includes judge attempts and uncertain expenditure through a separate Redis ledger. Search expenditure is actual charged/reserved exposure during the search; projected runtime cost reintroduces cached serving attempts and excludes judge cost. Cache hits are not provider dispatches.

| Attempted combination | Cases | Q, mock | Synthetic projected USD/answer | Observed cached p50 / p95 ms | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| reference: reference/reference/reference | 22 | 0.0598485 | 0.000960 | 265.033 / 324.666 | Infeasible |
| analyzer sweep: economy/reference/reference | 5 | 0.0466667 | 0.000720 | 229.333 / 516.516 | Local proxy passed, full quality not established |
| planner sweep: reference/economy/reference | 5 | 0.0466667 | 0.000720 | 207.324 / 250.113 | Local proxy passed, full quality not established |
| verifier sweep: reference/reference/economy | 5 | 0.0466667 | 0.000720 | 206.248 / 240.316 | Proxy failed |
| combined: economy/economy/reference | 22 | 0.0598485 | 0.000480 | 327.791 / 950.152 | Infeasible |
| backtrack: reference/economy/reference | 22 | 0.0598485 | 0.000720 | 249.573 / 402.414 | Infeasible |

Here “reference” and “economy” abbreviate configured `mock-reference` and `mock-economy`. Synthetic search expenditure was **$0.046080**, with zero reserved/uncertain at the recorded endpoint. The apparent **50%** projected cost reduction failed quality and did not produce a deployment selection. Actual paid cost, real savings and real quality remain **UNVERIFIED**. [CSV](optimize.csv), [full trials](before_after.json), [per-scenario trials](per_trial_cases.jsonl).

Two artifact cautions matter. First, the existing optimizer JSON has null zero-claim hallucination values but retains historical `gates.hallucination=true` booleans. Current source rejects an undefined hallucination metric as a passing gate; the saved booleans are stale and the report's overall infeasibility remains unchanged. Second, saved optimizer latency is explicitly observed with search caching enabled. It cannot be presented as a fresh live deployment latency comparison. No artifacts were repaired during this read-only assessment.

## 5. Concurrency and reliability

### 5.1 Shared and request-local state

Async HTTPX and Qdrant/Redis clients are worker-local lifecycle resources. Per-request `RequestContext` keeps request budget, attempt records and routing/deadline state isolated. The graph is compiled once per worker. Blocking local embedding/tokenization work is moved off the event loop. Requests may overlap while some local embedding work is serialized. No network call or rate-limit sleep holds the Redis budget operation open.

```mermaid
sequenceDiagram
    participant W as API worker / gateway
    participant R as Redis Lua
    participant P as Provider
    W->>R: Atomic rolling RPM/TPM admission
    R-->>W: Admit or wait duration
    Note over W: Sleep outside Redis, respect deadline
    W->>R: Reserve request exposure in shared ledger
    R-->>W: Unique reservation or budget error
    W->>R: Mark dispatch timestamp
    W->>P: HTTP model attempt
    P-->>W: Content, token usage, error or timeout
    W->>R: Idempotent reconciliation
    Note over R: Confirm known spend; retain ambiguous spend as uncertain
```

### 5.2 Budget ledger and rate limiter

[redis_budget.py](../planner/gateway/redis_budget.py) uses integer micro-USD, Redis server time, atomic Lua reserve/reconcile/status operations and unique reservation IDs. It tracks confirmed, reserved and uncertain expenditure. Expired reservations are lazily transferred to uncertain, never refunded. Duplicate and late reconciliation are idempotent. Runtime, evaluation and optimizer namespaces separate spending ledgers.

[redis_rate.py](../planner/gateway/redis_rate.py) atomically expires entries in a strict rolling 60-second window and checks RPM and conservative TPM together. Attempt IDs and dispatch timestamps prevent concurrent workers admitting independently. Shared quota groups aggregate models using the same account/group. Denials return a required wait duration; jittered waits occur outside Redis. Reservations that cannot ever fit the configured TPM are rejected. Admissions are released only when dispatch definitely did not occur; ambiguous outcomes are conservatively retained. Token-estimation violations disable affected routing and are reported honestly.

Redis failures become structured dependency/accounting errors and prevent dispatch. There is no silent in-memory fallback for a live multi-worker deployment. Redis is configured with AOF and `appendfsync always`; that is a persistence configuration, not evidence of a completed restart/crash campaign. Dedicated crash/restart tests, advanced daily quotas and reset/cooldown machinery remain deferred internal scope.

### 5.3 Recorded load and failure results

All inference, tariffs and token counts in this table are **synthetic**. HTTP requests, independent provider receipts, Redis operations and measured wall time are real local test activity. The audit uses the real graph/index with an independent HTTP mock provider, not an in-process bypass of accounting. [Harness](../audit/run.py), [provider](../audit/provider.py), [audit guide](../audit/README.md).

| Recorded run | Outcome | Throughput, req/s | p50 / p95 | Provider attempts / tokens in / out | Spend and invariant result |
| --- | --- | ---: | --- | --- | --- |
| Latest saved 25-request, two-worker regression | 25/25 HTTP 200 | 3.233 | 6.391 / 7.547 s | 75 / 15,000 / 9,000 | $0.033000 confirmed, no violations |
| Original Task 010 single-worker 100 | 100/100 HTTP 200 | 2.947 | 28.832 / 33.780 s | 300 / 60,000 / 36,000 | $0.132000 confirmed, no violations |
| Original Task 010 two-worker 100 | 100/100 HTTP 200 | 3.434 | 21.330 / 28.803 s | 300 / 60,000 / 36,000 | $0.132000 confirmed, no violations |
| Original injected errors, two workers | 6/6 HTTP 200 | 2.034 | 2.793 / 2.949 s | 42 attempts; 6 injected 429, 12 injected 500, 6 timeouts | $0.007920 confirmed + $0.524330 uncertain, no violations |
| Original global budget, $0.025 cap | 25 HTTP 402 | 4.514 attempted | 3.675 / 5.431 s | 12 / 2,400 / 1,440 | $0.005280 confirmed, no reserved/uncertain, no overspend |
| Original request caps | 12 HTTP 200, 13 HTTP 402 | 5.488 attempted | 0.414 / 4.489 s | 36 / 7,200 / 4,320 | $0.015840 confirmed, no violations |
| Original restrictive RPM and rollover | 18 HTTP 504, one rollover HTTP 200 | Not a success-throughput comparison | 0.233 / 0.918 s initial latency | Nine attempts across windows; peak rolling RPM 6 | No recorded quota violations |
| Original restrictive TPM | 2 HTTP 429, 16 HTTP 504 | No successful answers | 0.316 / 0.592 s | Two attempts; peak admission TPM 3,446 | No recorded quota violations |
| Latest Redis-outage regression | 12 HTTP 503 | Zero successful throughput | 0.923 / 0.982 s | Zero provider attempts | Fail closed; no ledger available to reconcile |

The 25-request/latest outage records are embedded in [final_validation_summary.json](final_validation_summary.json). Original 100-request and injected-failure records are in [Task 010 summaries](../data/processed/task010-audit/summary.json). Original and later fault/outage timings differ; neither should be silently substituted for the other. Peak API concurrency was 25/100 respectively, while the provider peaks were 10 for the 25-request regression and 61 for the original two-worker 100-request burst.

For ambiguous timeouts, provider logs can contain more physical token use than the ledger's **known** token totals. In the original fault run, physical receipts recorded 7,200/4,320 tokens while known ledger totals were 3,600/2,160; the unknown outcomes retained conservative uncertain expenditure. That is not evidence that known totals include unreported usage. Reservations can also reject a workflow before the numerical confirmed cap is fully spent because remaining worst-case exposure cannot fit.

Known limits include provider-independent token estimation, lack of invoice reconciliation, unmeasured real-provider fairness/latency, and deferred dedicated worker-crash/Redis-restart tests. Zero violations in these finite tests is evidence for those workloads, not a universal proof.

## 6. Consolidated metrics

**Labels:** D = offline diagnostic over real local artifacts; M = mock inference; S = synthetic costs/tokens; R = real provider inference on synthetic text only; B = hypothetical bound. No row below establishes real regulatory answer quality. Sources are specified in the last column or surrounding sections.

| Metric | Assignment requirement | Internal target | Initial result | Latest measured result | Test environment | Status / source |
| --- | --- | --- | --- | --- | --- | --- |
| Retrieval recall@10 | No numeric threshold | >=80% | Dense 45.13%, sparse 59.89%, native hybrid 58.03%, page-diverse historical 61.7% | Best recorded Qdrant control 61.48% | D, 22 optimization cases, 21 gold-bearing | Below internal target; definitions/profile differ from older 61.7%. [Retrieval report](retrieval_improvement.md) |
| Pooled recall@40 | No numeric threshold | >=90% | Raw RRF union 85.62% page coverage; fused first 40 79.91% | Best measured Qdrant pooled@40 88.96% | D; in-memory variants reached 90.96% | Qdrant target unmet; never substitute in-memory figure. [Summary](retrieval_improvement_summary.json) |
| Weighted evidence coverage | Not prescribed | >=75%, earlier 75–80% | Analyzer RRF expanded 41.27% | Strict gold_v1 sparse-12 54.25%; historical quote-aware gold_v2 57.31% | D, lexical analyzer fixture, real Qdrant/captured pool | Latest current-registry/current-gold_v2 replay UNVERIFIED. [Scope replay](quote_scope_replay.md) |
| Candidate-pool support ceiling | Not prescribed | Diagnostic >=85% in later task | Fixed pool strict support ceiling 69.50% | Same frozen strict ceiling 69.50%; no new current-scope ceiling measured | D, gold-aware offline oracle | Page union 93.47% is a different measure. [Coverage study](coverage_first_summary.json) |
| Sensitivity upper coverage | Not prescribed | Diagnostic only | Lower strict 54.25% | Context-present hypothetical 89.40%; unconditional 90.87% | B, all R8/R4 credit assumptions | NON-PROMOTABLE, not achieved. [Bounds](coverage_bounds.md) |
| Overall answer quality Q | Optimizer `--min-quality 0.8` | >=0.80 | Task 007 mock 0.0598485 | Mock finalist 0.0598485; real Q UNVERIFIED | M, fixed fixture/judge | No passing real configuration. [Trials](before_after.json) |
| Key-point recall KP | Report accuracy | Weighted recall | Mock 0 | Mock reference/finalists 0; real UNVERIFIED | M | Not evidence of regulatory capability. [Trial reports](before_after.json) |
| Grounded citation score GC | Cited correct answers | Project Q component | Mock 0 | Mock reference/finalists 0; real UNVERIFIED | M | Distinct from retrieval page recall. |
| Scenario correctness ST | Correct behavior | Project Q component | Mock 0.291667 | Mock reference/finalists 0.291667; real UNVERIFIED | M | Partial structural checks permit nonzero ST despite no claims. |
| Hallucination rate | Must report unsupported claims | <=0.05 | Historical mock aggregate 0 with zero claims | Correct interpretation undefined/null; real UNVERIFIED | M, no affirmative denominator | No demonstrated zero-hallucination real result. |
| Runtime cost per answer | Minimize subject to quality | Zero external development fees | Mock reference $0.000960 projected | Combined $0.000480 synthetic; latest smoke zero configured price | M/S | Actual charge and real-answer cost UNVERIFIED. |
| Search cost | Cap at `--budget-usd 5` | Include judge/uncertain | Reference $0.028160 | Entire mock search $0.046080 | M/S, Redis optimizer ledger | Budget respected in recorded run. |
| Before/after saving | Report actual optimization effect | Cheapest feasible | Reference tariff | 50% projected synthetic reduction, quality failed | M/S | No qualifying real saving. |
| Retrieval + amendment time | No numeric threshold | Engineering diagnostic | Analyzer RRF mean 308 ms, p95 444 ms | Sparse-12 mean 598 ms, p95 1,307 ms in matched serving replay | D, cached query embeddings/shared CPU | Scope-only replay p95 276.6 ms excludes candidate retrieval and is not comparable. |
| End-to-end example latency | Must report latency | No assignment SLA | Older mock examples 1.142/0.969/1.905 s | Latest three mock examples 0.508/0.359/0.320 s | M, installed SDK, two-worker API | Different fixtures/configuration; real latency UNVERIFIED. [Submission summary](submission_summary.json) |
| Evaluation p50/p95 | Required reporting | Observe, no numeric SLA | Task 007 mock 308.614/633.796 ms | Reference 265.033/324.666; combined 327.791/950.152 ms | M, search cache affects latter | Not a live deployment comparison. |
| Concurrent requests | >=25 | 100 audit requests | 25 overlapping | 100/100 two-worker success, recorded original audit | M with actual HTTP/Redis/Qdrant | Passed synthetic workload. |
| Throughput | No fixed value | Compare workers | Original single-100 2.947 req/s | Two-worker 100 3.434 req/s; later multi25 3.233 | M, local Windows/Docker | About 16.5% 100-request throughput improvement; workload-specific. |
| Rate-limit violations | Must not break configured limits | Zero | Distributed limiter tests | Zero recorded audit violations | Real Redis, independent mock receipts | Restrictive loads may time out; no real-provider assurance. |
| Budget violations | Never overspend configured cap | Zero | Atomic reservation tests | Zero recorded audit violations | Real Redis, synthetic tariffs | Actual invoice/estimator overflow risk explicitly separate. |
| Server tests | Own/relevant tests | Pass required checks | Historical validation 190; experimental snapshot 203 | Current stable recorded suite 199; later focused 79 | Local Python, real Redis | Counts describe different code snapshots, not monotonic coverage. |
| SDK tests/install | Own SDK tests, installable | Independent install | SDK 40 | Installed package 40 passed | Isolated Python environment + HTTPX fixtures | Exact `pip install ./client` succeeded. |
| Source/OCR review | Correct citations | Preserve negatives/numbers | 12 prior page comparisons | 595/600 comparisons, five errors; 60 negative-count and 406 numeric difference flags | D, rendered OCR comparison | Flags are not verified errors or human approvals. [OCR snapshot](coverage_first_summary.json) |
| Bootstrap | One-command startup | Avoid repeat embedding | Full fallback 533.230 s | Clean artifact restore 12.522 s; metadata sync 19.121 s | Local isolated Qdrant volumes | Approximately 42.6x clean restore speedup for those runs. |
| Real provider structured JSON | Configuration-only models | Three independent suitable candidates, internal | Earlier OpenRouter/Gemini synthetic probes | Groq Qwen synthetic fixture succeeded; only two recorded synthetic candidates counted | R, fictional input | Does not satisfy real regulatory E2E or three independent-provider readiness. |

## 7. Experiment history and disposition

### 7.1 Retrieval and model-input studies

| Experiment | Hypothesis | Recorded result | Disposition and current serving presence |
| --- | --- | --- | --- |
| Initial dense/sparse/hybrid baseline | Hybrid retrieval would combine semantic and literal recall | Dense 45.13%, sparse 59.89%, hybrid 58.03% recall@10; historical page diversity about 61.7% | Local BGE/BM25 index retained. Hybrid support remains implemented, but raw hybrid alone is not the current default allocator. |
| Query decomposition/pooling | Multiple concerns improve available support | Lexical pooling lifted in-memory pooled@40 62.61→82.26%, while recall@10 fell 49.41→41.48%; raw+concern pool 86.62% | Typed analyzer/query limits retained. No claim that more queries uniformly improve first-page ranking. |
| Embedding prefix pilot | Adding title/date/section to dense text improves retrieval | 136 candidate vectors; original, prefixed and combined all 57.08% recall@10 and 52.66% weighted coverage | Not promoted. Original embedding model/artifact retained. No broad alternative-model embedding benchmark is established. |
| Fusion weight/depth controls | Sparse-heavy fusion/deeper candidates recover missed pages | Best local weighted/depth variants up to 90.96% pooled@40; best Qdrant replay 88.96% | Experimental sweeps are historical diagnostics; no further sweep is recommended without real answer failures. |
| Duplicate voting/identifier boosts | Repeated passages or identifiers improve ranking | Conservative alias voting tied control; identifier boosts showed no measured gain | No unapproved cross-document legal equivalence. Source similarity is not authority. |
| Status/topic priors and glossary | Topic weights/vocabulary expansion recover obligations | Soft doc_16 prior raised one diagnostic coverage 41.67→51.19%; glossary lowered matched coverage 54.25→49.49% | Priors/glossary not integrated. Operative text filters and reviewed scopes retained. |
| Sparse page-diverse 12 | Reserve concerns, add literal hits and new pages | Expanded weighted coverage 41.27→54.25%, +12.98 points; six scenarios improved, none regressed in that replay | Retained and now default. Historical reports calling it opt-in predate Stage 1 promotion. |
| Context-size diagnostic | More chunks/token capacity improve support | 8/10/12/14 in-memory chunks 55.44/55.44/57.82/59.18%; separate serving 14 profile 57.99% | Final default remains 12 initial chunks. No new context experiment was run for this assessment. |
| Coverage-first full chunks/cards | Bundle concerns and compress selected source text | Full selector tied sparse-12 at 54.25%; cards 56.63%, gain 2.38 points concentrated in one scenario | Removed from main serving. Saved in experiment worktree and reports; not a final answer-quality result. |
| Adaptive retrieval | Additional retrieval closes coverage gaps | Full adaptive profile tied sparse-12 at 54.25% | Not promoted; absent from current serving. |
| CPU reranker | Reranking the fixed pool improves support | Coverage-first rerank also 54.25%; no coverage gain | Not promoted; absent from current serving and approved final dependencies. |
| Candidate oracle | Determine whether ranking or authority limits recovery | 93.47% gold-page union, 69.50% eligible weighted-support ceiling; 17 authority/applicability, 9 selection, 2 retrieval point misses | Offline only. Oracle/gold never production inputs. |

Sources: [baseline/final validation](final_validation_summary.json), [37-row retrieval lab](retrieval_experiments.csv), [retrieval narrative](retrieval_improvement.md), [coverage-first narrative](coverage_first.md), [machine-readable study](coverage_first_summary.json).

The local `experiment/coverage-first` worktree exists at `data/processed/worktrees/coverage-first`. Its branch commit is still `0f9dbbd`; the experiments were preserved there as **uncommitted changes**, not a completed experiment commit. Current main is `1544397`. The interrupted later “final quality” helper was archived under `data/processed/final-quality/emergency-preserved/` and removed from `scripts/`. A partly completed replay ending before all cases is not a valid current aggregate. Reports were retained for traceability. [Stage 1 record](authority_trace.md), Git worktree inspection.

### 7.2 Authority diagnostics, R8/R4 and Stage 2B-lite

**Stage 1 hypothesis:** authority/applicability misses might be resolver bugs. An independent registry classifier agreed with the then-current resolver on all **1,267 chunks**, with zero mismatches. Status counts were 536 candidate, 554 historical, 121 superseded and 56 ambiguous. This is a historical snapshot, not a fresh classification of the now-expanded scopes. The audit demonstrated a difference between a strict benchmark support predicate and what deterministic quotation binding accepts; exact quotation binding does not itself prove operative authority. [Trace and predicate](authority_trace.md), [97-slot table](authority_trace.csv).

The paragraph study examined 5,598 spans, produced 376 diagnostic clusters and 906 separate variant pairs, and flagged 49 gold slots, predominantly consolidated/versioned sources. Similarity did not establish legal interchangeability or authorize merging. These diagnostics are not a production authoritative-alias index.

**Stage 2A packets:** R8 had **23 slots / 12 scenarios**, R4 **11 / 8**, R1 **11 / 4**, and selection loss **18 / 10**. R1 diagnostic causes were six depth, three vocabulary, two other, zero OCR and zero boundary. Selection loss classified eight slots as raw-only/no concern link, eight at the 12-slot cutoff and two outside sparse fill/fallback. Concern and token allocation are shared; the recorded “last chosen” chunk is a witness, not proof of a one-to-one displacement. [R8 packet](review_r8.md), [R4 packet](review_r4.md), [R1](diag_r1.md), [selection loss](diag_selection.md).

Current rulings sheets contain 17 A and six B R8 decisions; R4 has two clause_only rows for the same a09 boundary and nine rows outside amendment-scope edits. All 34 currently say `human_checked=yes`. This report preserves reviewer fields and makes no new human-review assertion beyond what the sheets record. The original blank-packet prose is historical. [R8 rulings](rulings_r8.csv), [R4 rulings](rulings_r4.csv).

**Measured Stage 2B-lite:** only c01's confirmed quote scope was active in that paired replay. Strict gold_v1 remained **54.25%** in both arms. With the then-current gold_v2, coverage changed **54.93→57.31%**. Three original slots gained credit, none lost credit; 17 support-page slots were added across six B alternatives. The measured c01 authority completeness was **10/10 triggered cases**, not proof of completeness for all conflicts. p95 evidence tokens were 5,392 and scope-stage latency p95 276.6 ms. [Replay](quote_scope_replay.md), [ruling application](ruling_application.md).

**Important current-state reconciliation:** [scope_anchors.md](scope_anchors.md) and the paired replay still describe c02–c05/a09 as pending. The actual registry now marks those scopes approved and contains source-hash/chunk bindings. A later local activation script and 20-anchor binding record exist under `data/processed/final-quality/`. Thus the old report is not the current activation ledger. The ruling sheets record human approval, but independent confirmation of every later exact scope boundary is **UNVERIFIED by this assessment**. Do not infer it merely from an exact text match. Production already uses these fields; this report does not change or disable them.

Likewise, the replay's gold_v2 SHA-256 was `85f3cce8402b4bb54b9e2eaa4c7d6d5a4ea91c756a03117732708e5b33d1f8a4`; the current file is `8e428c0f00c028ac0a32fb65c6a6e347e9b46cda951b18334efe6189c105ce9e`. The latest [gold change journal](gold_changes.csv) contains later strengthening changes. **57.31% is not a measured score of the current gold_v2/current-registry combination.** Gold_v1 remains unchanged at `4f07fdc789e0c4d16474291a47f218d51be1dd832fa839dc98ac5794909dca74`. Holdout remains sealed.

## 8. Remaining blockers

| Blocker | Exact failure and established cause | Attempted work | Smallest corrective action | Affected requirements / submission impact |
| --- | --- | --- | --- | --- |
| OpenRouter authentication | Latest `/key` preflight HTTP 401. Credential presence/whitespace checked; precise account/key cause UNVERIFIED. | Prior routes/probes and authenticated metadata check; no regulatory dispatch after failure. | Validate/replace the intended key/account, then one metadata/auth check. Do not enable paid billing or repeat inference against a rejected credential. | Real examples, evaluation and search. Blocks current authorized route, not offline packaging. |
| Groq processing/retention gate | Catalog HTTP 200 and Qwen present, but recorded account retention configuration and provider-specific regulatory-processing permission are unresolved. Not an authentication failure. | Successful fictional structured fixture; policy investigation recorded in earlier reports; approval question remains pending in the task history. | Resolve the actual permission/data-control requirement once; document whether standard public-text processing or confirmed ZDR applies. Do not assume a dashboard setting or silently weaken safeguards. | Alternative real route. Operational blocker; no code rewrite required. |
| Suitable live models and quotas | Two historical successful synthetic candidates, not three independently proven regulatory-ready providers. Cloudflare eligibility/metadata and Mistral free inference remain unresolved. | Existing gateway fixtures; account free-tier confirmation; no billing activation. | Use the smallest already-configured eligible route and measured safe output limits. Three providers are an internal robustness goal, not an original assignment prerequisite. | Real demonstration and credible configurable model search. |
| Real regulatory answers | Zero completed real full-pipeline regulatory requests in latest evidence. Latest mocks produce no affirmative claims. | Mock integration, citation/source fixes, generic live runtime, metadata preflight. | One permitted exact assignment example first; inspect draft, evidence, validator/verifier and final output. Then run the other two. | §3 central deliverable and §5 wrong-answer story. Blocks a convincing live demonstration. |
| Real 22-case evaluation | No real aggregate for KP/GC/ST/Q/hallucination/cost/latency. | Evaluation CLI and mock 22-case run verified. | Once one real case works, use the fixed existing rubric and permitted judge. Gold stays outside serving and requires authorized judge processing. | §4.6 reporting, optimizer gate. Blocks claims of achieved accuracy. |
| Qualifying optimizer selection | Mock best Q about 0.05985; selection absent. Actual real configuration search never completed. | Six mock trials, planted feasible/infeasible tests, real setup failed before dispatch. | Run existing optimizer on working eligible routes and verified free allowances; publish only a full passing finalist. Fix observed answer defects if no finalist qualifies. | §4.2 and real before/after cost. No truthful shortcut to selected.yaml. |
| Current scope/replay provenance mismatch | Reports describe pending scopes that current registry marks approved; current gold_v2 differs from measured hash. | Source bindings, regression tests and earlier c01-only paired replay. | Reconcile approval provenance and clearly pin configuration/gold hashes in the next required correctness/evaluation run. Preserve strict gold_v1 and reviewer fields. | Demonstrated regulatory correctness and trustworthy reporting. Existing historical metrics cannot certify new scopes. |
| Holdout evaluation | No final held-out evaluation after selection. | Four cases reserved; kept outside tuning. | Freeze a genuinely qualifying configuration first, then use a separate final evaluation phase if authorized. Do not open answers to tune. | Internal generalization control, not an explicit PDF requirement; does not independently block packaging. |
| Clean installation/default planner | Successful isolated restored-volume mock start, but default planning disabled and corpus/model cache prerequisites remain. | Docker build, bootstrap paths, SDK install, health/readiness checks. | Follow documented prerequisites; use explicit mock/live mode. Verify intended assessor startup once with supplied files/config, no architecture change. | §4.7 reproducibility. Default readiness alone is not live planning readiness. |
| Uncommitted local state | Source/API/SDK fixes, configuration and reports are outside current commit. At inspection: 35 modified tracked entries and 32 untracked status entries, before this report. | History preserved, hygiene scan, prepared local artifacts. | Review intended files; commit and push only after explicit authorization under AGENTS.md. Exclude credentials, corpus, caches and holdout. | §2 repository deliverable. Remote URL cannot convey uncommitted work. |
| HR delivery details | Deadline/timezone, destination and private access list absent. | Original assignment located and read. | Use the actual HR email before sending repository/PDF. This assessment neither guesses nor sends messages. | Submission logistics; external delivery remains UNVERIFIED. |

## 9. Repository structure and evidence locations

```text
nubra/
├── AGENTS.md                      Engineering scope and safety instructions
├── AI Engineer Intern ...pdf      Original acceptance document, local/ignored
├── README.md                      Startup, models, API, SDK and CLI instructions
├── pyproject.toml / uv.lock       Python 3.11 package, optimize entry point, lock
├── Dockerfile / docker-compose.yml API, ingestion job, Redis and Qdrant
├── .env.example / .gitignore      Credential references and restricted paths
├── config/
│   ├── corpus_manifest.yaml       Source identity and reviewed metadata
│   ├── amendments.yaml            Approved/advisory relationships and quote scopes
│   ├── models.yaml / pipeline.yaml Base provider entries and configurable stages
│   ├── models-mock.yaml           Deterministic configured models
│   ├── pipeline-mock.yaml         Mock stage routes
│   ├── optimizer-mock.yaml        Deterministic optimizer search configuration
│   ├── provider-probes.yaml       Provider verification configuration
│   └── final-*-models.yaml        One-off historical live/synthetic route configs
├── planner/
│   ├── documents.py / indexer.py  Extraction, chunking and publication
│   ├── embeddings.py             Local dense/sparse embedding work
│   ├── bootstrap.py / knowledge.py Artifact compatibility and index manifests
│   ├── retrieval.py / pipeline.py Retrieval, selection and typed pipeline state
│   ├── analyzer.py               Untrusted scenario → typed concerns/queries
│   ├── amendments.py             Applicability, conflict and quote-span scope
│   ├── planning.py               Internal plan schema and generation
│   ├── citations.py              Deterministic quotation/authority validation
│   ├── quote_matching.py         Trusted normalization and strict span binding
│   ├── verification.py           Gap retrieval and batched semantic verification
│   ├── completion.py             Single repair, rejection and final internal result
│   ├── workflow.py / runtime.py  Thin compiled graph and worker resources
│   ├── api.py / plan_api.py       HTTP routes, errors, exact response contract
│   ├── evaluation.py             Fixed-judge optimization-split runner
│   ├── optimizer.py / cli.py      Budgeted search, cache and command entry points
│   ├── ocr_audit.py               Offline source text comparison
│   ├── retrieval_audit.py         Offline diagnostic measurements
│   └── gateway/
│       ├── adapters.py            OpenAI Chat Completions / Anthropic Messages
│       ├── contracts.py / routing.py Typed attempts, errors and configurable routes
│       ├── service.py             Admission, reserve, call, retry and reconcile
│       ├── accounting.py          Interfaces and explicit in-memory dev stores
│       ├── redis_budget.py        Atomic shared expenditure ledger
│       ├── redis_rate.py          Atomic rolling RPM/TPM
│       └── probe/provider_*.py    Restricted fixture/provider verification tools
├── client/
│   ├── pyproject.toml / README.md Independently installable SDK and examples
│   ├── src/nubra_client/          Typed sync/async HTTPX clients, errors, py.typed
│   └── tests/test_client.py       Independent transport and cleanup tests
├── audit/                         Independent HTTP mock provider and load harness
├── tests/                         Server, resolver, gateway, Redis and workflow tests
├── scripts/                       Offline authority/retrieval report helpers
├── eval/
│   ├── scenarios.jsonl            Original 22-case optimization set, now untracked
│   └── other local files          Gold variants/holdout remain ignored
├── data/raw/                      Supplied source originals, ignored
├── data/processed/                Models, converted/OCR text, local artifacts, logs
│   ├── index-v1.jsonl.gz          Reusable dense+sparse artifact, local only
│   ├── task007-mock/              Historical 22-case mock evaluation
│   ├── task010-audit/             Independent load/failure receipts and summaries
│   ├── task011/                   Restore/fallback/metadata verification
│   ├── final-quality/             Aborted study archive and later scope bindings
│   ├── submission/                Checkpoint, latest readiness and mock examples
│   └── worktrees/coverage-first/  Preserved uncommitted experiment worktree
├── docs/                          HLD v3, decisions, plan and implementation guides
└── reports/                       Historical studies and submission artifacts
    ├── optimize.csv / before_after.json
    ├── authority_trace.* / review_r*.md / rulings_r*.csv
    ├── quote_scope_replay.md / gold_changes.csv
    ├── submission_status.md / submission_summary.json
    ├── final_writeup.pdf / final_writeup_source.md
    └── COMPLETE_PROJECT_REPORT.md This assessment
```

The local artifact/evidence links in this report may not exist in a public checkout because restricted inputs and generated data are intentionally ignored. That is a distribution limitation, not permission to upload the corpus or holdout. Git does not version empty directories; an untracked `eval/` status entry refers to eligible local dataset files, not proof of publication.

History follows foundation → ingestion → gateway → analyzer → amendment/planner → validator/verifier → API → Redis ledger → Redis limiter → evaluation → optimizer → concurrency audit → bootstrap → authority packets. Relevant commits include `491f1a6` ingestion, `5c0c4d6` gateway, `7519e05` API, `0ac528c` ledger, `879edae` limiter, `5293169` evaluation, `102819a` optimizer, `f651619` audit, `0f9dbbd` bootstrap and `1544397` packets. Current SDK and emergency contract/live-path changes are observed in the working tree, not attributed to a nonexistent dedicated commit.

## 10. Reproduction and interview demonstration

Commands below are provided for reproduction; none was run for this assessment. Commands marked **recorded verified** have prior execution evidence. Commands marked **conditional/unverified live** have not produced a successful regulatory result. Use fresh evaluation/output IDs to avoid overwriting or mixing old reports.

### 10.1 Setup and Docker

**Documented setup; prerequisites apply.** Python 3.11, Docker/Compose, supplied corpus under `data/raw/`, manifest/QA files and local embedding cache are needed. Model-cache preparation may download the existing approved embedding models; it does not require a paid inference service.

```powershell
uv sync --locked
docker compose config --quiet
docker compose build ingest
docker compose run --rm --no-deps ingest prepare-models
# Set PLAN_MODE=mock in the local .env for a labeled demonstration.
docker compose up --build
```

**Recorded verified in this workspace**, using the existing isolated restored index/volumes and the locally built image. This override is ignored local state, not a portable public-checkout dependency.

```powershell
docker compose --env-file .env.example `
  -f docker-compose.yml `
  -f data/processed/task011/compose.override.yaml `
  -f data/processed/submission/compose.override.yaml `
  -p nubra-task011-artifact up -d --no-build api
Invoke-RestMethod http://127.0.0.1:18016/healthz
Invoke-RestMethod http://127.0.0.1:18016/readyz
Invoke-RestMethod http://127.0.0.1:18016/v1/usage
```

The final image is `nubra-submission-api:local`; the checkpoint records digest `sha256:7db02338d645a90f90f59a8739f6ecf187f3e16e7e2d66b45c95b389a4b7ff57`. Latest health/readiness were both HTTP 200. Readiness does not contact a provider to prove inference quality.

### 10.2 Model configuration and request modes

Use the assignment model fields in a local YAML registry and stage configuration. The following is a **template**, not a newly verified endpoint. Do not substitute secrets into source code or report files.

```yaml
models:
  - id: configured-model
    api: openai              # or anthropic
    base_url: https://provider.example/v1
    api_key_env: CONFIGURED_MODEL_KEY
    model: provider-model-id
    price_per_million_tokens: {input: 0, output: 0}
    limits: {requests_per_minute: 5, tokens_per_minute: 8000}
```

`MODEL_REGISTRY_PATH`, `MODEL_PIPELINE_PATH` and `MODEL_SELECTED_PATH` select the registry, stage routes and optional promoted selection. The judge stays fixed in the base pipeline. For real operation, set `PLAN_MODE=live` only after the actual route and processing permissions are resolved. `LIVE_PROCESSING_APPROVED=true` records that approval; it does not verify it. Keep `LIVE_BILLING_APPROVED=false`. Set `LIVE_EVALUATION_APPROVED=true` only if an external judge is authorized to process the evaluation rubric. A localhost permitted judge avoids assuming external gold permission.

**Mock request shape recorded verified:**

```powershell
Invoke-RestMethod http://127.0.0.1:18016/v1/plan `
  -Method Post -ContentType 'application/json' `
  -Body '{"scenario":"A stockbroker wants to let its retail clients run their own Python strategies through its trading API. What must it do?","max_cost_usd":0.05}'
```

**Real request, conditional/unverified live:** after configuring a permitted live deployment, use the same request against its port, normally 8000. Do not label mock output as real, and inspect `X-Nubra-Mode`. The current latest three-example responses demonstrate schemas/open questions only.

### 10.3 Evaluation and optimization

**Recorded verified mock mechanisms**, using reachable Redis/Qdrant and existing corpus/model cache. Host commands require host-reachable service addresses; Compose-internal names `redis`/`qdrant` are not normally host DNS names. Use the existing Compose network/mounts or independently configured local addresses. The audit guide and prior reports show the mounted-container pattern.

```powershell
uv run --env-file .env python -m planner.evaluation --mock `
  --eval eval/scenarios.jsonl --run-id assessment-mock-eval `
  --output data/processed/assessment-mock-eval

uv run --env-file .env optimize --mock `
  --config config/optimizer-mock.yaml `
  --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5 `
  --run-id assessment-mock-opt --output data/processed/assessment-mock-opt
```

An infeasible mock optimizer run is an expected honest result, not a reason to force `selected.yaml`.

**Exact assignment command; conditional/unverified live:**

```powershell
optimize --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5
```

The entry point is installed. It requires the activated project environment, working configured models, Redis/index access and approved live processing. Default existing report identities can conflict with old artifacts. For a new real run, use fresh output paths/run IDs:

```powershell
uv run --env-file .env python -m planner.evaluation --live `
  --eval eval/scenarios.jsonl --run-id final-real-eval `
  --output reports/restricted/final-real-eval

uv run --env-file .env optimize `
  --eval eval/scenarios.jsonl --min-quality 0.8 --budget-usd 5 `
  --run-id final-real-opt --output reports/restricted/final-real-opt
```

No successful real regulatory execution of these commands is recorded. Free-tier daily allowance and TPM preflight are prerequisites even with a $5 search cap; the cap does not authorize paid charges. Do not open holdout answers or replace the fixed rubric to make a candidate pass.

### 10.4 SDK and tests

**Recorded verified exact SDK install and separate tests:**

```powershell
pip install ./client
python -m pytest client/tests
```

Use a separate environment when verifying SDK independence. Development test dependencies must already be present or supplied through the documented SDK test extra. The SDK imports no server planner modules.

```python
from nubra_client import NubraClient

with NubraClient("http://127.0.0.1:18016", max_cost_usd=0.05) as client:
    result = client.plan("Broker enables retail Python strategies.")
    print(result.plan, result.open_questions)
    print([(entry.step, entry.model) for entry in result.usage.models])
```

The async equivalent uses `AsyncNubraClient` and `async with`; see the [SDK guide](../client/README.md). Do not automatically retry an ambiguous completed POST just to obtain a successful demonstration.

**Recorded server/Redis check pattern:**

```powershell
$env:TEST_REDIS_URL = 'redis://127.0.0.1:16397/0'
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider `
  --basetemp data/processed/pytest-assessment-reproduction
.venv/Scripts/ruff.exe check planner scripts tests client audit
.venv/Scripts/ruff.exe format --check planner scripts tests client audit
git diff --check
```

The Redis address is the isolated test instance used locally, not a universal prerequisite address. Current recorded server count is 199. The 79-test focused subset covered optimizer/gateway/API and overlaps that suite. For concurrency reproduction, use [audit/README.md](../audit/README.md) with a fresh output directory; it is a heavier mock exercise and was not rerun here.

### 10.5 Interview walkthrough

1. State the limitation first: mock mode is demonstrated; live regulatory quality is not yet measured.
2. Show the exact PDF contract, `PlanRequest`/`PlanResponse`, and installed SDK list-shaped model usage.
3. Run health/readiness and one clearly labeled mock example. Show that open questions are preserved rather than inventing a plan.
4. Walk one trusted chunk through source hash/page/OCR, applicability, quotation binding and semantic support. Use existing fixtures, not a fabricated successful regulatory answer.
5. Show `fake` evidence rejection, reversed-negation/numeric protections, one-repair bound and doc_03 OCR handling in tests.
6. Explain one independent multi-worker audit and reconcile confirmed versus uncertain spend; show why timeout receipts can exceed known token totals.
7. Explain the mock optimizer's failed Q gate, why its 50% synthetic saving is not a deployable result, and why no selection exists.
8. Once permitted real inference works, replace the mock-only demonstration with an actual measured case and its recorded evidence/verdict trace. Until then, do not claim live demonstration readiness.

## 11. Prioritized remaining improvements

### P0 — Explicit assignment requirements still unmet

1. **Establish one working permitted free route.** Resolve OpenRouter auth or the actual Groq permission/data-control gate. Reuse the existing gateway. Do not add providers or dependencies merely to increase a provider count.
2. **Produce useful real grounded answers.** Run one original example, inspect observed failure, and fix only the specific blocker. Then run the other two, preserving evidence, citation validation, amendment handling, usage and bounded repair.
3. **Measure the 22-case real evaluation.** Keep the fixed judge/rubric, report failures, null metrics and uncertainty honestly, and preserve real model identities/cost/timing. Obtain appropriate judge processing permission or use a permitted local judge.
4. **Run the existing real optimizer.** Use eligible configured models and verified free allowances; retain reports for failed candidates. Only a full feasible finalist may publish selected configuration. If quality is insufficient, correct actual answer errors rather than changing weights or labels.
5. **Update the two-page write-up with actual results.** Replace missing real measurements when available, preserve mock labels, document a genuine observed answer/failure and whether optimization actually qualifies.
6. **Deliver the reproducible repository state.** Confirm intended-mode Compose startup, review hygiene and source-derived distribution boundaries, then commit/push only with explicit authorization. Use HR's actual delivery/access instructions.

These are the shortest steps toward the PDF requirements. A new retrieval experiment, changed embedding, reranker or selector is not a prerequisite unless an observed end-to-end failure establishes a specific need.

### P1 — Demonstrated correctness, provenance or reliability issues

- Reconcile current scope activation with stale proposal/replay reports and document human authorization for exact boundaries. Preserve reviewer fields and conservative fallback; do not blanket-clear ambiguity.
- Pin current registry/gold hashes in any new evaluation. Do not reuse 57.31% as current-gold_v2 performance.
- Preserve strict gold_v1 as a separate baseline. Keep offline diagnostic/gold material out of serving prompts/index/selection logic.
- Make zero-claim hallucination handling consistent in newly generated artifacts; historical gate booleans and historical zero ratios should not be used as passing evidence.
- Separate cached optimizer latency, projected runtime costs, actual dispatch spend, notional pricing and any real invoice data.
- Confirm model-specific token estimates/output limits before increasing real call volume. A transparent estimation violation is preferable to an ungrounded “never overspend” assertion.
- Resolve specifically observed source-binding issues, such as the doc_15 p7 and doc_11 p41 quote discrepancies, through targeted human source review if they affect actual answers. Do not generalize OCR-difference flags into automatic corrections.

### P2 — Optional improvements

After P0 is genuinely complete, consider a separate frozen holdout evaluation, operational monitoring and narrowly justified crash/restart tests. Advanced daily quotas may become necessary if verified free allowances require them, but their design is not a reason to delay one carefully bounded permitted run. Optional analyzer maps, rerankers, diversity/skip candidates, broad retrieval tuning and architecture changes are outside the emergency submission scope. No speculative retrieval program is recommended.

## 12. Final verdict

**Mandatory mechanisms completed with relevant local evidence:** configurable model schema and both adapter contracts; typed API/error contract; independent sync/async SDK and installation; 22-case optimization dataset; evaluation/search implementation and mock reports; multi-worker synthetic 25/100-request audits; retries/timeouts/fallback; Redis cost/token/quota controls; README and a two-page PDF; preserved history and recorded secret hygiene.

**Mandatory outcomes partially completed:** useful compliant plan/prohibition/open-question answers, real configurable model operation, operative conflict handling demonstrated in generated answers, measured real accuracy/hallucination/cost/latency, cheapest qualifying automatic selection, assessor-ready planning startup and complete write-up evidence.

**Mandatory result artifacts missing:** successful real responses for the original examples, a real full evaluation aggregate, a genuinely qualifying `config/selected.yaml` with real before/after search evidence, and publication of the current submission state. The missing selection should remain absent until feasible; a failed run is not permission to invent one.

**Submission readiness:** local packaging and a candid engineering report are available, but the project is **not ready to claim full assignment completion**. If submitted in this state, it must disclose the missing real-answer/evaluation/selection results. This report does not send or authorize a submission.

**Live technical demonstration readiness:** **yes for the labeled mock engineering walkthrough; no for a verified real regulatory demonstration**. Actual model inference, semantic correctness and live recovery remain unproven.

**Before claiming `Q >= 0.80`:** run all frozen optimization scenarios through real permitted models and the fixed permitted judge, keep all failures/schema/citation/unsupported-claim gates, report the unchanged metric definition and zero-denominator treatment, record actual models/usage/spend/timing and artifact hashes, and fully evaluate the selected finalist. Passing an offline coverage bound, a deterministic planted-quality unit test, or a cheaper mock configuration does not satisfy that claim.

Only this Markdown assessment was added for the requested task. No implementation improvement, external inference, dependency change, holdout inspection or Git commit was performed.
