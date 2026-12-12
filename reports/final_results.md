# Nubra retrieval evaluation

Gold went only to the fixed Groq GPT-OSS 120B judge. Retrieval collection ran without judging. Models and judgments are reported separately.

Authorized retries recovered S09, S10, S11, S12, S13, S14 among archived failures.

Fixed Groq judge: key1 31 scored cases, 119,399 used or conservatively reserved tokens; key2 0 scored cases, 202 used or conservatively reserved tokens. A case can use both keys. Totals include agreement and synthetic probes.
Key2 quota probe returned HTTP 200 with 999 daily requests and 7887 minute tokens remaining. Daily-token independence was unconfirmed; the shared guard remains active.
Cross-key agreement: 0/3 completed. No agreement measurements yet.
Groq rejected 4 native strict-schema packets with HTTP 400. The single format recovery used Groq JSON mode with the same exact local ID checks and unchanged rubric. The rejected records are preserved.

- **flashlite v1 COMPLETE**. 22/22 verified answers saved, 22/22 scored. Serving tokens 356,335 input / 23,742 output. Groq judge tokens 54,850 input / 8,284 output. Mean serving list-price estimate USD 0.008824 per saved answer.
  KP 0.560, GC 0.218, ST 0.530, Q 0.493. Hallucination 20%→10% (7/35→3/31). End-to-end serving p50/p95 180.3s/244.2s. Provider calls p50/p95 7.8s/13.0s, excluding quota waits.
  Missed key-point cause estimates: planner omitted 17, evidence not in context 7, judge mismatch 7.
- **gemini38 v1 PARTIAL**. 22/22 verified answers saved, 9/22 scored. Serving tokens 405,636 input / 43,106 output. Groq judge tokens 50,768 input / 5,497 output. Mean serving list-price estimate USD 0.017839 per saved answer.
  KP 0.847, GC 0.569, ST 0.380, Q 0.698. Hallucination 11%→0% (4/38→0/36). End-to-end serving p50/p95 179.2s/294.3s. Provider calls p50/p95 63.2s/114.7s, excluding quota waits.
  Missed key-point cause estimates: judge mismatch 4, planner omitted 2, evidence not in context 1.
- **flashlite v2 PARTIAL**. 22/22 verified answers saved, 0/22 scored. Serving tokens 351,870 input / 24,995 output. Groq judge tokens 0 input / 0 output. Mean serving list-price estimate USD 0.011474 per saved answer.
- **gemini38 v2 PARTIAL**. 0/22 verified answers saved, 0/22 scored. Serving tokens 0 input / 0 output. Groq judge tokens 0 input / 0 output.
- The judge paused at gemini38 S09 under the rolling quota guard. Next local quota release estimate: 12 Dec 22:54 IST.

Gemini 3.8 recorded 32 new attempted dispatches (v1 recorded 30 reservations), after four previously reported requests. Case-completion quota windows (Pacific date): 2026-12-11 key1: 9, 2026-12-12 key1: 20, 2026-12-12 key2: 3. Completed verified IDs: S01, S02, S03, S04, S05, S06, S07, S08, S09, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22.
Hallucination is measured before and after verifier/repair processing using the unchanged scorer. Cause labels use saved context anchors and citation issues; they are diagnostic estimates.

Per case: KP/GC/ST/Q, hallucination before→after, judge key and missed-point causes.
| Case | Flash-Lite v1 | Gemini 3.8 v1 | Flash-Lite v2 | Gemini 3.8 v2 targeted |
|---|---|---|---|---|
| S01 | 0.143/0.000/0.250/0.136; 0%→0%; key1; context 2, planner 4 | 0.286/0.286/0.250/0.279; 0%→0%; key1; context 1, judge 2, planner 2 | answer saved; judge pending | not attempted |
| S02 | 0.000/0.000/0.000/0.000; 0%→0%; key1; context 3, planner 3 | 1.000/0.500/0.333/0.767; 17%→0%; key1 | answer saved; judge pending | not attempted |
| S03 | 0.000/0.000/0.333/0.067; 100%→100%; key1; context 1, judge 1, planner 1 | 1.000/0.333/0.333/0.733; 20%→0%; key1 | answer saved; judge pending | not attempted |
| S04 | 1.000/0.000/0.333/0.667; 0%→0%; key1 | 1.000/0.500/0.333/0.767; 0%→0%; key1 | answer saved; judge pending | not attempted |
| S05 | 1.000/1.000/1.000/1.000; 0%→0%; key1 | 1.000/1.000/0.333/0.867; 0%→0%; key1 | answer saved; judge pending | not attempted |
| S06 | 0.333/0.000/0.000/0.200; 0%→0%; key1; planner 2 | 1.000/0.667/0.333/0.800; 17%→0%; key1 | answer saved; judge pending | not attempted |
| S07 | 0.333/0.333/0.000/0.267; 0%→0%; key1; judge 1, planner 1 | 0.333/0.333/0.000/0.267; 0%→0%; key1; judge 2 | answer saved; judge pending | not attempted |
| S08 | 0.500/0.500/0.500/0.500; 0%→0%; key1; judge 1 | 1.000/1.000/0.500/0.900; 0%→0%; key1 | answer saved; judge pending | not attempted |
| S09 | 1.000/0.000/0.667/0.733; 0%→0%; key1 | pending_quota (local rolling 24h token ceiling) | answer saved; judge pending | not attempted |
| S10 | 0.500/0.500/0.500/0.500; 0%→0%; key1; planner 1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S11 | 0.500/0.500/1.000/0.600; 0%→0%; key1; planner 1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S12 | 1.000/0.000/0.667/0.733; 0%→0%; key1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S13 | 0.500/0.500/1.000/0.600; 0%→0%; key1; planner 1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S14 | 0.500/0.500/0.667/0.533; 50%→0%; key1; judge 1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S15 | 0.500/0.000/0.750/0.450; 100%→100%; key1; judge 1 | 1.000/0.500/1.000/0.900; 50%→0%; key1 | answer saved; judge pending | not attempted |
| S16 | 0.500/0.250/0.667/0.483; 0%→0%; key1; context 1, judge 1 | pending_quota (local rolling 24h token ceiling) | answer saved; judge pending | not attempted |
| S17 | 0.500/0.000/0.667/0.433; 50%→50%; key1; judge 1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S18 | 0.000/0.000/0.250/0.050; 100%→—; key1; planner 2 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S19 | 1.000/0.000/0.500/0.700; 0%→0%; key1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S20 | 0.500/0.500/0.250/0.450; 50%→0%; key1; planner 1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S21 | 1.000/0.000/0.667/0.733; 0%→0%; key1 | answer saved; judge pending | answer saved; judge pending | not attempted |
| S22 | 1.000/—/1.000/1.000; —→—; key1 | answer saved; judge pending | answer saved; judge pending | not attempted |

## Selection

Saved-results optimizer returned **fallback_selected**. Total notional search expenditure USD 1.60255255, budget USD 5, provider calls during selection 0.
Selected combination: flashlite. Quality and hallucination gates met: False. A fallback is a measured complete configuration below one or more gates. [Optimizer table](optimize.csv).

Demo: bars chosen after seeing results; below the 0.80 target. Other gates remain unchanged.

| Comparison | Model | Q | Hallucination | USD/answer |
|---|---|---:|---:|---:|
| Before (strongest complete) | gemini-3.5-flash-lite | 0.493 | 9.7% | 0.008824 |
| After (service selection) | gemini-3.5-flash-lite | 0.493 | 9.7% | 0.008824 |
| After demo 0.45 | No qualifying selection | N/A | N/A | N/A |
| After demo 0.60 | No qualifying selection | N/A | N/A | N/A |

Gemini 3.8 v2 is a targeted run and is excluded from selection. See [Flash-Lite prompt pilot](v2_pilot.md), [v1 item provenance](extra_item_diagnosis.md), and [demo optimizer trials](optimize_demo.csv).

Serving cost uses dated list prices and recorded usage, excluding judging. Unreported reasoning may increase this estimate. Unknown attempt usage uses the reserved amount. Actual free-route cost recorded by the gateway was USD 0.

## Reference and manual check

Earlier full-context Flash-Lite is a separate **PARTIAL 21/22** reference, mean Q 0.496 and hallucination 25%→25%. S03 exceeded the original Groq limit. No new full-context inference ran. See [diagnosis](diagnosis.md).
Prompt choices were previously tuned against these same 22 scenarios. The runs are optimization-split measurements.

Seed 42 sampled 15 affirmative claims from live retrieval answers. Displayed quotes are excerpts.

| Run / case | Claim excerpt | Quote excerpt | Judge |
|---|---|---|---|
| flashlite S09 | Use unique vendor client specific API keys and whitelisted static IPs for each user… | “access is being provided only through a unique vendor client specific API…” (doc_03 p6) | supported |
| flashlite S02 | Using a client API/algo facility to execute transactions on behalf of other persons or… | “The client shall ensure that API/ALGO PROVIDER facility provided by the Broker…” (doc_07 p1) | supported |
| gemini38 S01 | Allowing algorithmic strategies to place or execute orders using the Market Order order type. | “Algo orders with order type as Market Order are not permitted.” (doc_11 p40) | supported |
| gemini38 S01 | Route all API-driven retail algorithmic orders through an electronic risk management system enforcing mandatory… | “Trading member shall ensure that all algorithmic orders are routed through electronic…” (doc_11 p48) | supported |
| gemini38 S15 | Subject to regulatory qualification regarding co-development, trading members must verify that the client qualifies… | “such clients meet the requirements of the SEBI definition of ‘Tech-savvy’ Retail…” (doc_12 p2) | supported |
| flashlite S06 | Map the client's multiple API keys to the primary and secondary static IP addresses… | “The client may give only one static IP address (primary), or provide…” (doc_03 p2) | supported |
| gemini38 S04 | Submit the proposed logic modifications to the stock exchange and obtain prior exchange registration… | “If there are any changes to the logic of a broker-generated algorithm,…” (doc_03 p4) | supported |
| flashlite S04 | Releasing changes to an algorithm logic without prior registration or approval from the exchange. | “Any modifications / Change to the registered decision support tool / Algorithm…” (doc_11 p39) | supported |
| gemini38 S03 | Provide the broker with the mandatory tech-savvy client undertakings and host the algorithm using… | “Trading Members who are registering such "Tech-Savvy Retail Client" shall take an…” (doc_12 p2) | supported |
| gemini38 S07 | Obtain exchange registration and unique algo tagging for the retail strategy, ensuring it is… | “The facility of algo trading shall be provided by the broker only…” (doc_05 p12) | supported |
| gemini38 S01 | Providing static IP API connectivity to retail clients who do not qualify as Tech-savvy… | “Trading Members and Algo Providers must not, under any circumstances, provide Static…” (doc_12 p2) | supported |
| flashlite S04 | Report modifications to the exchange and update necessary approvals | “If there are any changes to the logic of a broker-generated algorithm,…” (doc_03 p4) | supported |
| gemini38 S02 | Maintain a detailed research report for the algorithm, confirm maintenance to exchanges, and qualify… | “Register as a Research Analyst and maintain a detailed research report for…” (doc_01 p5) | supported |
| flashlite S19 | Maintain records of interactions for institutional investor clients to support potential client grievances. | “Hence, RAs/research entities shall ensure compliance with the provision for maintenance of…” (doc_15 p97) | supported |
| flashlite S02 | Route all algorithmic orders through broker servers located in India with proper systems and… | “The Algorithmic orders are routed through broker servers located in India.” (doc_11 p39) | supported |

Missing or failed judgments remain outside the averages. See [per-case usage, cost and latency](evaluation_cases.csv).
