# Configure models and keys

The default registry is `config/models.yaml` and the default pipeline is `config/pipeline.yaml`. The service uses the versioned configuration in `config/selected.yaml` when present. The selected Gemini 3.8 planner and repair use `GEMINI_API_KEY_2`, Flash-Lite uses `GEMINI_API_KEY`, and the fixed judge uses `GROQ_API_KEY`. Check [the measured selection](../reports/final_results.md) for its quality-bar status. Routes and output caps are configurable. To switch configurations, set `MODEL_REGISTRY_PATH` and `MODEL_PIPELINE_PATH`, and point `MODEL_SELECTED_PATH` at your own selection or a nonexistent file to use the configured defaults.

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
MODEL_SELECTED_PATH=config/selected.local.yaml
LIVE_PROCESSING_APPROVED=true
LIVE_BILLING_APPROVED=false
LIVE_EVALUATION_APPROVED=true
GROQ_API_KEY=your-own-key
```

Leave `config/selected.local.yaml` absent to use the four stage assignments above. Replace the credential line with the variable referenced by your registry. Compose and `.env.example` default the processing and evaluation approvals to `true`. Set `LIVE_PROCESSING_APPROVED=false` if the providers may not process the corpus. Set `LIVE_EVALUATION_APPROVED=false` if the fixed external judge may not receive the evaluation rubric. Keep `LIVE_BILLING_APPROVED=false` for zero-priced routes, and enable it for nonzero tariffs only if you explicitly accept possible charges. `MAX_COST_PER_REQUEST_USD` and `TOTAL_BUDGET_USD` cap configured spend. Never commit `.env` or actual keys.

Optimization uses the base pipeline to choose its fixed judge and stage output caps. It considers configured candidate IDs and the quota groups resolved by the gateway. Configure shared limits when routes draw from the same provider account. Declared limits are ceilings and the provider can have less quota available. [Run and resume optimization](../README.md#run-optimize)

Check the model registry without making provider calls, then recreate the API so it loads the updated environment and YAML:

```console
uv run --env-file .env python -m planner.cli models check --registry config/models.local.yaml --pipeline config/pipeline.local.yaml --selected config/selected.local.yaml
docker compose up -d --force-recreate api
```

To verify a live credential, use the explicit one-model probe only after confirming provider permission and account limits: `uv run --env-file .env python -m planner.cli models check --live --model <registry-id>`. It sends a synthetic prompt. Do not use regulatory content in a provider probe.

The current Flash-Lite ceilings are 14 requests and 240,000 tokens per minute, with no configured requests-per-day cap. Treat these as local settings and check your provider project before changing them. Gemini 3.8 uses a separate window with 5 RPM, 250,000 TPM, and 20 RPD, reset at midnight America/Los_Angeles.
