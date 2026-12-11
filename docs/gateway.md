# Model gateway development

The gateway exposes one HTTPX pool and two adapters. Model IDs, API protocol, stage caps, capabilities, and fallback chains come from YAML. Compose mounts `config/` read-only and loads the optional local `.env` at runtime. A model entry can name any environment variable. A missing or invalid credential or path reference makes that entry unavailable. The literal `${CLOUDFLARE_ACCOUNT_ID}` is allowed in the path of the Cloudflare base URL. Extra header values may reference environment variables.

```console
uv run python -m planner.cli models check
uv run --env-file .env python -m planner.cli models check --live --model router-flint
```

The first command checks configuration without network calls. The second verifies the account and zero-price model listing before sending a fixed synthetic JSON prompt. It uses a maximum of one attempt per model, five models per invocation, a 128-token output cap, and process-local accounting. Inherited environment variables take precedence over `.env` when uv loads the file. The probe retains its restricted synthetic task. Operator-approved deployments support arbitrary configured Chat Completions and Messages endpoints through the same gateway. PLAN_MODE=live requires LIVE_PROCESSING_APPROVED=true and Redis accounting. Nonzero tariffs require LIVE_BILLING_APPROVED=true. An external judge also requires LIVE_EVALUATION_APPROVED=true because it receives the rubric. These approvals remain disabled during submission verification.

## Provider verification

The provider probe table and synthetic observations below are historical records from December 10, 2026. A model catalog establishes model visibility, not successful generation, actual account limits, or answer quality. The account owner has since confirmed that configured accounts are intended to use free tiers; no paid billing is authorized.

| Provider | Base URL and verified metadata | Completion policy |
| --- | --- | --- |
| Groq | `https://api.groq.com/openai/v1`. Catalog HTTP 200. `openai/gpt-oss-20b` lists 131,072 context and 65,536 completion tokens. | The model is disabled in the registry. The account's plan and effective quotas were not confirmed. [Groq models](https://console.groq.com/docs/models) · [Groq rate limits](https://console.groq.com/docs/rate-limits) |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/`. Catalog and native `gemini-2.5-flash-lite` metadata returned HTTP 200 with 1,048,576 input and 65,536 output tokens. | Project billing status and quotas were not confirmed. [OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai) · [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) |
| Mistral | `https://api.mistral.ai/v1`. Catalog HTTP 200 included `mistral-small-2603` with 262,144 context tokens. | The published Free mode excludes API completions. Account limits and completion caps remain unverified. [Mistral model API](https://docs.mistral.ai/api/endpoint/models) · [Mistral usage limits](https://docs.mistral.ai/admin/billing-usage/usage-limits) |
| Cloudflare Workers AI | `https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/v1`. Catalog HTTP 200. The exact example model was unconfirmed and account subscriptions returned HTTP 403. | Public free allocation is 10,000 Neurons/day. Account plan and remaining allowance are unknown. [Workers AI compatibility](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/) · [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) |
| OpenRouter | `https://openrouter.ai/api/v1`. The workspace key was confirmed as free-tier. Five candidates appeared as zero-priced `:free` entries with catalog context and output caps. | Published limits are 20 RPM and 50 requests/day for this tier. Effective TPM and remaining daily allowance are unknown. Local caps are 5 RPM, 8,192 estimated TPM, and 12 requests per rolling day for the shared group. [Free routes and rate limits](https://openrouter.ai/collections/free-models/) · [Account key metadata](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-key) |
| Anthropic Messages | Adapter contract verified with HTTPX fixtures, including the system field, text blocks, and usage. | The direct API requires authorized credentials. NVIDIA is deferred. [Messages API](https://platform.claude.com/docs/en/api/messages) |

The OpenRouter model catalog lists temperature and `max_tokens` support for the five entries. Probes omitted temperature. Three initial probes returned HTTP 400 with `reasoning.enabled: false` set. After removing the option, they returned completions or a quota response. The routing policy caps the prompt, completion, and request tariffs at zero and disables provider fallback. [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

| Model ID | Latest synthetic result | Input / output | Latency | Notional accounted USD |
| --- | --- | ---: | ---: | ---: |
| `recursive/flint-v1.1:free` | HTTP 200, schema valid | 114 / 59 | 3,063 ms | No nonzero reference tariff configured |
| `liquid/lfm-3-1.7b:free` | HTTP 200 with no usable text | 127 / 128 | 5,031 ms | 0.00003576 |
| `meta/muse-ember-1.1:free` | HTTP 200 with no usable text | 124 / 128 | 1,297 ms | No nonzero reference tariff configured |
| `google/gemma-4-26b-a4b-it:free` | HTTP 429 | Unknown | 266 ms | 0 accounted on rejection |
| `google/gemma-4-31b-it:free` | HTTP 429 | Unknown | 172 ms | 0 accounted on rejection |

These are synthetic observations. Flint passed with a 64-token cap, and the later HTTP 200 probes used a 128-token cap. Invoiced charges were not queried. `config/pipeline.yaml` uses the verified Flint route for the development defaults. The fixed judge therefore shares the planner model. Configure a separately verified judge to make the evaluation independent. A future `config/selected.yaml` can override eligible stage defaults under `stages`. It cannot replace the fixed judge. No selected configuration has been generated.

## Later full-context planner check

On December 11, 2026, the configured `gemini-3.8-flash` planner was called once for S01 with a 32,768-token output cap and high reasoning effort. The provider returned HTTP 503 (`UNAVAILABLE`, high demand) before returning generated content or usage. The gateway did not retry the planner call. No verifier or judge ran, no case completed, and no real-model quality score is available. The saved run record classifies usage as unknown rather than assuming zero provider-side consumption; the configured route has a zero tariff and no paid billing was enabled. This is a failed provider attempt, not a successful answer or measured model result.

## Accounting assumptions

Admission reserves the UTF-8 JSON body byte count times the configured multiplier, plus fixed overhead and the maximum output tokens actually sent. The byte estimate is a conservative heuristic for ordinary text tokenizers. Provider templates, reasoning and tokenizer behavior can exceed it. Reported violations retain the measured cost, disable the model in that gateway, and fail the execution. Reservations round upward to a micro-dollar. Usage below the bound is reconciled at the configured rate. A definitive rejection releases the unused monetary reservation, while missing usage or an ambiguous outcome retains it as uncertain expenditure. Configured or notional tariffs are internal accounting values. They do not prove an invoice amount.

For rates of $0.15 input and $0.60 output per million tokens, reserving 1,000 input and 256 output tokens holds **$0.000304** after rounding. Reported usage of 800 input and 200 output tokens reconciles to **$0.000240**. A timeout with unknown usage retains the **$0.000304** as uncertain.

`BudgetStore` and `RateLimiter` are replaceable attempt-level interfaces. Their development implementations are single-process. Live synthetic probes use these same interfaces. Redis global accounting and sliding-window RPM/TPM are mandatory for multi-worker serving. Provider reset policies, advanced daily quotas, and shared cooldown machinery are deferred.
