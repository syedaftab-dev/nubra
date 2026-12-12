# Nubra final measured results

## Approved retrieval follow-up (both PARTIAL)

| Planner | Scored | S05 outcome | Input / visible output tokens | Wall time | Groq judge tokens |
|---|---:|---|---:|---:|---:|
| Gemini 3.5 Flash-Lite | 0/22 | First request failed planner schema validation. One structured-output fix produced a verified answer, but the judge labelled the key-point IDs instead of the raw/final claim IDs. The scoring validator rejected the result. | 11,634 / 1,261 | 123.422s | 1,656 |
| Gemini 3.8 Flash, medium | 0/22 | Planner and verifier succeeded. Local judge admission blocked the packet above 8,000 TPM before sending it to Groq. This was not a provider quota error. | 11,015 / 1,278 | 131.495s | 0 |

S05 metrics for both configurations are unscored, including KP, GC, ST, Q, and hallucination. S19 and S01?S04/S06?S22 were not run. No per-key-point outcome can be assigned without a valid judgment. The first Flash-Lite attempt recorded 7,887 input and 648 visible output tokens in 63.833s.
Gemini 3.8 used 32,768 output tokens as its cap and reserved 65,032 tokens on the actual planner call. S05 completed planning within that reservation. This follow-up used **one** Gemini 3.8 request, bringing known workspace requests that day to **four** including the earlier synthetic check and two earlier RAG calls. External account usage is unverified.
Groq received gold only on Flash-Lite's authorized judge call. Both Vaaya free GPT-OSS probes passed and both routes were approved for scenario processing. They have no complete evaluation and remain unevaluated for optimization. NVIDIA's catalog listed no DeepSeek V4. See [provider preflight](rag-provider-preflight.md).
Stage F and the live optimizer did not run. There is no complete scored RAG configuration, no measured selection, and no written selected configuration. The [optimizer CSV](optimize.csv) retains the mock rows and records these checkpoint outcomes.

## Earlier retrieval attempts (PARTIAL)

**Retrieval baseline PARTIAL (0/22 scored).** The evaluation stopped at S05 before judging after the one recovery attempt. No RAG KP, GC, ST, Q, hallucination, or p50/p95 is available. S19 and all other retrieval cases were not reached.

| RAG case | KP | GC | ST | Q | Outcome |
|---|---:|---:|---:|---:|---|
| S05 | ? | ? | ? | ? | Planner timed out at 20 s; then HTTP 200 with output exhausted at the 8,192-token cap |
| S01?S04, S06?S22 | ? | ? | ? | ? | Checkpoint gate stopped the run before these cases |

S05 evaluation wall time was 80.217 s on the first attempt and 129.240 s on the recovery. The planner's second response recorded 8,405 input and 328 visible output tokens. The two attempts recorded 8,861 input and 745 visible output tokens across both stages. One dispatched planner request has unknown usage.
Known-token list-price lower bound across the two failed attempts: USD 0.008713. Confirmed dollar charges recorded by the free route were USD 0. No completed-answer cost, before/after optimizer cost, or RAG latency percentile can be estimated from these attempts.

## Optimizer and targeted retrieval fix

| Planner | Flash-Lite verifier | Vaaya 20B verifier |
|---|---|---|
| Gemini 3.8 Flash | PARTIAL, 0/22, no Q | not evaluated |
| NVIDIA DeepSeek V4 Flash | not evaluated | not evaluated |
| Vaaya GPT-OSS 120B | not evaluated | not evaluated |
| Groq GPT-OSS 120B | not evaluated | not evaluated |

The requested live search has no complete scored configuration. The optimizer command was not dispatched, no search spend was incurred, and no qualifying combination or best measured RAG Q exists. The candidate combinations and blockers are recorded in [optimize.csv](optimize.csv). No selected configuration was written.
Stage F was not triggered because there is no scored RAG result or RAG miss distribution. The sparse context remained at 12 chunks.

## Provider and reproducibility notes

- Four synthetic JSON checks returned HTTP 200. Gemini 3.8 used one synthetic request and two RAG planner requests in this task. No new full-context call was dispatched. Account-wide use outside this run is unknown.
- NVIDIA's hosted route is deprecated. Vaaya has no workspace credential and its 200k shared TPD covers at most 20 requests at 10k tokens each before output. Groq's published 8k TPM excludes the 10k-token planner envelope. The fixed Groq judge's 22 first attempts could reserve up to 176k of its 200k TPD. See [provider preflight](rag-provider-preflight.md).
- The prior full-context Gemini 3.8 run completed 0 cases and dispatched 0 requests in the recorded launches. Launch one hit unavailable Redis. Launch two hit a shared-credential quota-group conflict. Freeze commit: `841cad96c0a6cbe5a6f33d704d9f1f55900b1bee`.
- The earlier committed diagnosis and full-context fixes were reused. The retrieval prompt did not receive a second tuning round. The earlier full-context prompt was tuned on these same 22 scenarios. These results do not establish holdout performance.
- Retrieval configuration fingerprint (mode, dataset, prompts and model configuration): `e95ed996d18804292cdaa212c86a9ea8eece555f3602faf988f5face24109879`.

## Flash-Lite full-context backup (PARTIAL, 21/22)

Q 0.496, KP 0.556, GC 0.267, ST 0.548. Hallucination was 25% before verification (12/48) and 25% after verification (8/32). Full-context repair was disabled.
Recorded tokens 3,771,204 input and 22,201 output. Answer latency p50 122.9 s and p95 194.1 s. Recorded free-tier cost USD 0.00.
S03 was unscored because its 8,198-token estimate exceeded the 8,000 TPM limit. S01, S04, S10 and S11 scored zero. Other citation and judge mapping failures are detailed in [diagnosis.md](diagnosis.md).

## Manual-check sample from the scored Flash-Lite reference

Seed 42 sampled 15 final affirmative claims with citations and saved Groq labels. Quotes are shortened to the first 12 words for this table.

| Case / claim | Claim excerpt | Cited quote excerpt and anchor | Judge label |
|---|---|---|---|
| S05 plan 2 | Ensure the deposit is held in the specified permissible forms and marked as a lien in? | ?The deposit shall be marked as lien in favour of Research Analyst?? (doc_15 p7) | supported |
| S01 plan 1 | Establish Secure API Access and Whitelisting | ?not permit open APIs and allow access only through a unique vendor?? (doc_01 p3) | unsupported |
| S14 not_allowed 1 | Failing to tag below-threshold client algorithmic orders or incorrectly assuming individual registration applications are necessary for? | ?client will not be required to register for algorithmic trading from the?? (doc_03 p3) | supported |
| S06 plan 1 | Provide a primary static IP address and an additional static IP address for connectivity redundancy. | ?The client may give only one static IP address (primary), or provide?? (doc_03 p2) | supported |
| S21 not_allowed 1 | Providing every algorithmic trading customer with a single shared API key and disregarding regulatory requirements is? | ?not permit open APIs and allow access only through a unique vendor?? (doc_01 p3) | supported |
| S18 plan 1 | Apply for provisional empanelment with the exchange since applicants lacking completed ISO 27001:2022 certification may be? | ?provisional empanelment subject to completion of the ISO certification within 3 months?? (doc_08 p3) | supported |
| S04 plan 1 | Report modifications to the exchange and obtain prior registration or approval before effecting any changes to? | ?the broker shall seek approval from the Exchange for any modification or?? (doc_01 p3) | partial |
| S19 plan 1 | Do not retain call recordings for institutional investor communications because institutional clients are explicitly exempt from? | ?Provided that the requirement to maintain call recordings of communications with clients?? (doc_14 p21) | supported |
| S02 plan 2 | Host the retail algorithmic strategy on the respective trading member's (broker's) server environment so that order? | ?All Retail Algorithms, including those provided by empanelled Algo providers should be?? (doc_11 p46) | supported |
| S13 plan 1 | Apply for fresh registration and maintain an updated research report when changing black-box algorithm decision logic. | ?In case of any change in the logic governing the algo, register?? (doc_01 p5) | supported |
| S09 plan 1 | The fintech app must register as an exchange-empanelled Algo Provider acting as an agent to the? | ?For the purpose of provision of algo trading through APIs, brokers shall?? (doc_01 p2) | supported |
| S02 plan 1 | Register as a Research Analyst with SEBI and get empanelled as an Algo Provider with the? | ?Register as a Research Analyst and maintain a detailed research report for?? (doc_01 p5) | supported |
| S09 not_allowed 1 | Placing user orders through a broker API using one shared API key without individual client identification? | ?not permit open APIs and allow access only through a unique vendor?? (doc_01 p3) | supported |
| S08 plan 1 | An individual tech-savvy client is exempt from personally attending monthly mock trading sessions. | ?Individual Tech savvy client is not required to participate in the monthly?? (doc_11 p21) | supported |
| S01 not_allowed 1 | Permitting open APIs or allowing retail clients to connect via API without a unique API key? | ?not permit open APIs and allow access only through a unique vendor?? (doc_01 p3) | unsupported |

The remaining assignment gaps are a complete real retrieval evaluation, calibrated cost and latency on that run, and a cheapest qualifying configuration. Saved raw artifacts remain local.
