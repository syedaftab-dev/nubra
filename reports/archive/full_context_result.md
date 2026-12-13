# Full-context mode — bounded first run

December 11, 2026. Exactly one regulatory question (S01) was attempted with Gemini 3.8 Flash. No second strong-model attempt or subsequent scenario was run. No amendment record was changed. Changes remain uncommitted.

## Implementation

- `PLANNER_MODE=retrieval` remains default. `full_context` scrolls all Qdrant payloads, applies the probe exclusions and resolver inactive-status exclusions, bypasses evidence chunk/token limits, and retains amendment resolution and citation checks. It uses one typed scenario element because query decomposition is unnecessary when supplying every passage.
- The planner prompt adapts the probe instruction to the project schema and requires one fact per claim, each fact supported by its quotation. Short IDs map back to trusted chunks; a suffix such as `E276 p2` is accepted only if its page agrees with trusted metadata. A wrong suffix stays unknown.
- Full-context mode disables repair inference and makes planner dispatch single-attempt, with no fallback or JSON reask. Redis server time supplies a 65-second planner start-spacing gate. The long demo deadline is 7,200 seconds and its gateway attempt timeout is 600 seconds.
- Configurations use Gemini `gemini-3.8-flash`, reasoning effort high; Groq `openai/gpt-oss-20b` verifier and fixed `openai/gpt-oss-120b` judge. Conservative Groq request preflight includes output reservation and schema overhead against 8,000 TPM. Verification packets are split by claim/gap and include only referenced supplied passages. A single packet that cannot fit fails closed. No Groq regulatory dispatch occurred in this run, so live verification/judge integration is UNVERIFIED.
- Durable per-call files save successful results, input messages and attempt usage. Raw response sidecars are captured before schema parsing, with credential values redacted. Started calls without a validated result are not automatically repeated; this includes truncated or malformed completed responses. This cache must be retained between runs.

Relevant files: [full-context module](../planner/full_context.py), [workflow](../planner/workflow.py), [planner](../planner/planning.py), [configuration](../config/models-full-context.yaml), [stage routes](../config/pipeline-full-context.yaml), [bounded demo](../scripts/full_context_demo.py), [tests](../tests/test_full_context.py).

Final regression: **226 tests passed in 13.37 seconds** with real Redis integration enabled. Ruff lint/format checks and `git diff --check` passed. Five focused full-context tests cover cap bypass/exclusions, short IDs/page suffixes, durable finished-call reuse, no JSON reasks/repetition after failure, and the Redis planner-spacing integration. These deterministic checks do not establish live Groq semantic quality. The amendment YAML has no diff.

## Wiring and actual calls

Metadata checks returned HTTP 200 for both requested Gemini model IDs and reported 1,048,576 input / 65,536 output limits. These are model limits, not independently verified account TPM quotas. Registry Gemini TPM is a local admission bound; actual account free allowance must still be respected. The user confirmed free accounts; no paid billing was enabled.

Docker initially rejected whitespace in an unrelated `.env` variable name. The demo used a sanitized ignored environment file containing only the two requested provider keys; no credential values were printed or added to Git.

The first synthetic wiring invocation failed before dispatch because of a Redis-client attribute mismatch. That confirmed no-dispatch marker was removed after fixing the integration. The next Flash-Lite response failed schema validation and was not repeated. A distinct explicit-shape synthetic format check then succeeded. Its actual reported usage was **104 prompt tokens / 59 completion tokens**. This was a small format check, not a full-corpus performance measurement. Files are local under `data/processed/full-context/`.

## Exactly one Gemini 3.8 regulatory call

| Field | Actual result |
| --- | --- |
| Scenario | S01, broker enabling retail Python strategies |
| Model | gemini-3.8-flash, high reasoning |
| Eligible chunks in matching local artifact | 529 |
| Eligible trusted text | 584,410 characters, approximately 146,102 tokens by characters/4 |
| Actual provider prompt tokens | **174,630** including prompt/annotations |
| Configured output cap | **8,192** |
| Provider reported completion tokens | **325** |
| Provider reported total tokens | **182,818** |
| Total minus prompt minus completion | **7,863**; inferred difference, not a separately reported reasoning-token field |
| Finish reason | **length** |
| Gateway result | **output_exhausted** |
| Valid project draft | No; response was fenced and truncated |
| Complete raw item objects recoverable offline | Two, explicitly unvalidated |
| Claims after verification | None produced; verification was not reached |
| Groq verifier calls / judge calls | **0 / 0** |
| Q / KP / GC / ST / hallucination | **UNAVAILABLE**, not zero |

The distinction between reported completion tokens and total-minus-input matters: the existing adapter's normalized completion field does not explain the 7,863-token difference. Raw usage is preserved so reasoning/internal token accounting is not misrepresented. There is no verified invoice or real cost comparison.

## Claims before and after

Two complete raw objects could be recovered with a JSON decoder from the truncated text. They were saved for inspection only and were never passed to serving, verification or scoring:

1. “Ensure the broker's server that routes API orders to the stock exchange trading system is physically located in India.”
2. “Submit an API registration request to the Exchange for the broker's API interface and fulfill Base Minimum Capital requirements for brokers with algorithmic trading.”

These are **model-generated, unvalidated statements**, not conclusions of this report. The second combines multiple facts despite the instruction. The partial response also used singular `element_id` and omitted the project's mandatory `why` field in recovered objects. Increasing output alone would not prove schema correctness. No missing fields were invented or repaired offline.

**After verification:** unavailable because no valid full draft reached that stage. No support verdict, quality score, successful answer or harmless-hallucination claim is asserted.

Local artifacts: `data/processed/full-context/summary.json`, `S01-raw-planner.txt`, `S01-partial-claims.json`, `one-error.json`, `wiring.json`, and `calls/*.wire.json`. The full response remains available for manual examination. The unsuccessful strong-model marker is preserved so rerunning the same finished call does not dispatch it again.

## OAuth applicability finding

[Exact source passages and resolver relationships](oauth_applicability.md) show:

- Doc_01 physical p3 explicitly requires OAuth-based authentication only, discontinues other mechanisms, and separately requires two-factor authentication. Its authentication chunk has status `candidate` with no registered relationship rejecting that clause.
- Doc_11 physical p46 §8.4.8.9 allows OAuth / SEBI-mandated 2FA, or another mechanism allowed/communicated by the Exchange/SEBI. This is broader wording on its face. The chunk has possible-scope a09, which concerns static IP and does not amend doc_01's authentication clause.
- Doc_11 physical p47 §8.4.8.21 independently requires two-factor authentication.

The resolver labels doc_01 current/candidate because the registry contains no approved authentication-specific relationship making its quoted clause inactive. It does not infer repeal from a later date. Whether later NSE language authoritatively broadens the earlier higher-authority SEBI requirement needs a human scope/authority ruling. No amendment record was changed and no supersession was inferred automatically.

## Stop point

The requested single strong-model attempt is finished. No additional real calls will be made without further instruction. The next decision is whether to authorize a fresh attempt with a larger thinking/output allowance and a clearer project-schema instruction, while addressing total-token accounting. That would be a new inference call, not a replay of a finished cached call.
