# Retrieval provider preflight

| Provider | Model ID | Base URL | Context | Free limits and terms |
|---|---|---|---:|---|
| Google | gemini-3.8-flash | https://generativelanguage.googleapis.com/v1beta/openai | 1,048,576 input | Limits are project and model specific. Supplied project ceiling 5 RPM, 250k TPM, 20 RPD. Midnight Pacific is 13:30 IST in December. Free prompts may be used for product improvement. Use only authorized public excerpts. |
| Google | gemini-3.5-flash-lite | same Google URL | 1,048,576 input | Project dashboard limits unverified. Local config conservatively limits the shared Gemini credential to 1 RPM and 250k TPM. Same free-data terms. |
| Groq | openai/gpt-oss-120b | https://api.groq.com/openai/v1 | 131,072 | 30 RPM, 8k TPM, 1k RPD, 200k TPD. User confirmed ZDR and authorized this exact judge to receive the rubric and cited excerpts. The 10k-token serving planner prompt exceeds 8k TPM. |
| Groq | openai/gpt-oss-20b | same Groq URL | 131,072 | Same public free ceilings. Public excerpts only. The requested 10k-token serving envelope exceeds 8k TPM. |
| Vaaya | openai/gpt-oss-120b:free | https://vaaya.ai/api/llm/v1 | 131,072 | 30 RPM and 200k tokens/day shared per account, midnight IST. Published free-route terms say prompts are not retained or used for training. Credential present; explicitly approved for regulatory excerpts on December 12. |
| Vaaya | openai/gpt-oss-20b:free | same Vaaya URL | 131,072 | Same limits and terms. Credential present; explicitly approved for regulatory excerpts on December 12. |
| Vaaya | deepseek/deepseek-v4-flash:free | same Vaaya URL | 1,000,000 | Same limits and terms. Credential present; explicitly approved for regulatory excerpts on December 12. |
| NVIDIA | deepseek-ai/deepseek-v4-flash | https://integrate.api.nvidia.com/v1 (hosted API) | 1,000,000 | NVIDIA marks this free hosted model deprecated. No verified active free allowance, applicable hosted per-token price, or corpus approval. Excluded. |

Vaaya's shared daily ceiling can cover at most 20 requests consuming 10k tokens each before output or other stages, so a 22-case run would require at least two quota days at that size. Gemini 3.8's 20 RPD also requires two quota days for 22 successful cases even with no retries.

Official sources: [Gemini models](https://aistudio.google.com/docs/models), [limits](https://aistudio.google.com/docs/rate-limits), [pricing](https://aistudio.google.com/docs/pricing), [terms](https://aistudio.google.com/docs/terms), [Groq limits](https://console.groq.com/docs/rate-limits), [Groq data controls](https://console.groq.com/docs/your-data), [Vaaya free routes](https://getvaaya.com/free-llm-api), [Vaaya list prices](https://vaaya.ai/catalog/llms), [NVIDIA model and partner terms of sale](https://build.nvidia.com/deepseek-ai/deepseek-v4-flash/deploy).

Notional prices are in [rag-notional-prices.yaml](../config/rag-notional-prices.yaml). The live registry keeps zero prices so existing billing authorization checks continue to fail closed on paid routes.

Synthetic structured-output checks passed over HTTP 200 for both Gemini routes and both Groq routes. Gemini 3.8 consumed one request. Gemini Flash-Lite's published limits are project-specific, so eligibility for the complete 22-case run is conditional on actual project allowance. Groq 120B serves as the fixed judge only. Its RAG judge budget is 176k reserved tokens for 22 first attempts at the 8k limit, leaving 24k against the published daily ceiling before other use. The runner caps its own judge reservations at 195k and stops on a daily or unclassified provider rejection. Other clients' token use is unavailable.

## December 12 follow-up

- All nine requested variables were present and non-empty in the Compose API service. The template lists each with an empty value. Credentials are read directly from the service environment by the model registry.
- Synthetic checks: vaaya-oss120: HTTP 200, 146 input / 94 output tokens; vaaya-oss20: HTTP 200, 146 input / 167 output tokens. Each returned the expected object and quantity. The two routes subsequently received data-terms approval. Only synthetic Vaaya calls were made.
- NVIDIA model-list HTTP 200, zero DeepSeek V4 family IDs. The published deprecated V4 routes were skipped. No NVIDIA completion was sent.
- Existing synthetic passes for both Gemini and both Groq routes remain recorded above. No excluded provider was called in the follow-up.

Gemini 3.8 and Flash-Lite received explicit approval for retrieval scenario text and public corpus excerpts. Only the fixed Groq judge may receive gold.
