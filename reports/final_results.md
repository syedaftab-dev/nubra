# Nubra retrieval evaluation

Gold went only to the fixed Groq GPT-OSS 120B judge. Retrieval collection ran without judging. Models and judgments are reported separately.

Authorized retries recovered S09, S10, S11, S12, S13, S14, S21 among archived failures.

Fixed Groq judge: key1 31 scored cases, 119,399 used or conservatively reserved tokens; key2 35 scored cases, 122,974 used or conservatively reserved tokens. Each account has its own 150,000-token rolling quota ledger. A case can use both keys. Token totals also include the targeted S17 rerun, agreement when available, and synthetic probes.
Key2 quota probe returned HTTP 200 with 999 daily requests and 7887 minute tokens remaining. Account separation was confirmed by the operator.
Cross-key agreement: 0/3 completed. No agreement measurements yet.
Groq rejected 4 native strict-schema packets with HTTP 400. The single format recovery used Groq JSON mode with the same exact local ID checks and unchanged rubric. The rejected records are preserved.

- **flashlite v1 COMPLETE**. 22/22 verified answers saved, 22/22 scored. Serving tokens 356,335 input / 23,742 output. Groq judge tokens 54,850 input / 8,284 output. Mean serving list-price estimate USD 0.008824 per saved answer.
  KP 0.560, GC 0.218, ST 0.530, Q 0.493. Hallucination 20%→10% (7/35→3/31). End-to-end serving p50/p95 180.3s/244.2s. Provider calls p50/p95 7.8s/13.0s, excluding quota waits.
  Missed key-point cause estimates: planner omitted 17, evidence not in context 7, judge mismatch 7.
- **gemini38 v1 COMPLETE**. 22/22 verified answers saved, 22/22 scored. Serving tokens 405,636 input / 43,106 output. Groq judge tokens 97,415 input / 10,461 output. Mean serving list-price estimate USD 0.017839 per saved answer.
  KP 0.922, GC 0.680, ST 0.545, Q 0.801. Hallucination 9%→2% (6/67→1/65). End-to-end serving p50/p95 180.1s/244.9s. Provider calls p50/p95 63.2s/122.0s, excluding quota waits.
  Missed key-point cause estimates: judge mismatch 4, evidence not in context 2, planner omitted 2.
- **flashlite v2 COMPLETE**. 22/22 verified answers saved, 22/22 scored. Serving tokens 351,870 input / 24,995 output. Groq judge tokens 57,375 input / 7,777 output. Mean serving list-price estimate USD 0.011474 per saved answer.
  KP 0.605, GC 0.360, ST 0.629, Q 0.567. Hallucination 34%→11% (11/32→3/28). End-to-end serving p50/p95 180.2s/450.1s. Provider calls p50/p95 7.8s/16.1s, excluding quota waits.
  Missed key-point cause estimates: planner omitted 11, judge mismatch 9, evidence not in context 3, binder rejected 1.
- **gemini38 v2 PARTIAL**. 1/22 verified answers saved, 0/22 scored. Serving tokens 17,782 input / 1,936 output. Groq judge tokens 0 input / 0 output. Mean serving list-price estimate USD 0.017427 per saved answer.

Gemini 3.8 recorded 35 new attempted dispatches (v1 recorded 30 reservations), after four previously reported requests. Case-completion quota windows (Pacific date): 2026-12-11 key1: 9, 2026-12-12 key1: 20, 2026-12-12 key2: 4, unknown key1: 2. Completed verified IDs: S01, S02, S03, S04, S05, S06, S07, S08, S09, S10, S11, S12, S13, S14, S15, S16, S17, S18, S19, S20, S21, S22.
Hallucination is measured before and after verifier/repair processing using the unchanged scorer. Cause labels use saved context anchors and citation issues; they are diagnostic estimates.

Per case: KP/GC/ST/Q, hallucination before→after, judge key and missed-point causes.
| Case | Flash-Lite v1 | Gemini 3.8 v1 | Flash-Lite v2 | Gemini 3.8 v2 targeted |
|---|---|---|---|---|
| S01 | 0.143/0.000/0.250/0.136; 0%→0%; key1; context 2, planner 4 | 0.286/0.286/0.250/0.279; 0%→0%; key1; context 1, judge 2, planner 2 | 0.143/0.143/0.500/0.214; 33%→0%; key2; binder 1, context 1, judge 2, planner 2 | not attempted |
| S02 | 0.000/0.000/0.000/0.000; 0%→0%; key1; context 3, planner 3 | 1.000/0.500/0.333/0.767; 17%→0%; key1 | 1.000/0.167/0.333/0.700; 0%→0%; key2 | not attempted |
| S03 | 0.000/0.000/0.333/0.067; 100%→100%; key1; context 1, judge 1, planner 1 | 1.000/0.333/0.333/0.733; 20%→0%; key1 | 0.667/0.333/0.333/0.533; 100%→0%; key2; planner 1 | not attempted |
| S04 | 1.000/0.000/0.333/0.667; 0%→0%; key1 | 1.000/0.500/0.333/0.767; 0%→0%; key1 | 1.000/0.000/1.000/0.800; 0%→0%; key2 | not attempted |
| S05 | 1.000/1.000/1.000/1.000; 0%→0%; key1 | 1.000/1.000/0.333/0.867; 0%→0%; key1 | 1.000/1.000/1.000/1.000; 0%→0%; key2 | not attempted |
| S06 | 0.333/0.000/0.000/0.200; 0%→0%; key1; planner 2 | 1.000/0.667/0.333/0.800; 17%→0%; key1 | 1.000/1.000/0.333/0.867; 0%→0%; key2 | not attempted |
| S07 | 0.333/0.333/0.000/0.267; 0%→0%; key1; judge 1, planner 1 | 0.333/0.333/0.000/0.267; 0%→0%; key1; judge 2 | 0.667/0.667/0.000/0.533; 0%→0%; key2; planner 1 | answer saved; judge pending |
| S08 | 0.500/0.500/0.500/0.500; 0%→0%; key1; judge 1 | 1.000/1.000/0.500/0.900; 0%→0%; key1 | 0.500/0.500/0.500/0.500; 0%→0%; key2; judge 1 | not attempted |
| S09 | 1.000/0.000/0.667/0.733; 0%→0%; key1 | 0.667/0.667/0.667/0.667; 0%→0%; key2; context 1 | 0.333/0.000/0.667/0.333; 0%→0%; key2; context 1, planner 1 | not attempted |
| S10 | 0.500/0.500/0.500/0.500; 0%→0%; key1; planner 1 | 1.000/1.000/0.750/0.950; 0%→0%; key2 | 0.500/0.500/0.500/0.500; 0%→0%; key2; planner 1 | not attempted |
| S11 | 0.500/0.500/1.000/0.600; 0%→0%; key1; planner 1 | 1.000/0.500/0.667/0.833; 0%→0%; key2 | 0.500/0.500/1.000/0.600; 0%→0%; key2; judge 1 | not attempted |
| S12 | 1.000/0.000/0.667/0.733; 0%→0%; key1 | 1.000/0.500/0.667/0.833; 0%→0%; key2 | 0.500/0.500/0.667/0.533; 0%→0%; key2; planner 1 | not attempted |
| S13 | 0.500/0.500/1.000/0.600; 0%→0%; key1; planner 1 | 1.000/0.500/0.667/0.833; 0%→0%; key2 | 0.500/0.500/1.000/0.600; 100%→0%; key2; planner 1 | not attempted |
| S14 | 0.500/0.500/0.667/0.533; 50%→0%; key1; judge 1 | 1.000/1.000/0.667/0.933; 50%→0%; key2 | 1.000/1.000/1.000/1.000; 50%→0%; key2 | not attempted |
| S15 | 0.500/0.000/0.750/0.450; 100%→100%; key1; judge 1 | 1.000/0.500/1.000/0.900; 50%→0%; key1 | 0.500/0.000/0.750/0.450; 100%→—; key2; judge 1 | not attempted |
| S16 | 0.500/0.250/0.667/0.483; 0%→0%; key1; context 1, judge 1 | 1.000/0.500/0.667/0.833; 0%→0%; key2 | 0.500/0.250/0.333/0.417; 50%→50%; key2; context 1, judge 1 | not attempted |
| S17 | 0.500/0.000/0.667/0.433; 50%→50%; key1; judge 1 | 1.000/0.500/0.667/0.833; 0%→0%; key2 | 0.500/0.000/1.000/0.500; 100%→100%; key2; judge 1 | not attempted |
| S18 | 0.000/0.000/0.250/0.050; 100%→—; key1; planner 2 | 1.000/1.000/0.500/0.900; 0%→0%; key2 | 0.500/0.500/0.750/0.550; 50%→0%; key2; judge 1 | not attempted |
| S19 | 1.000/0.000/0.500/0.700; 0%→0%; key1 | 1.000/1.000/0.500/0.900; 50%→50%; key2 | 0.000/0.000/0.250/0.050; 0%→0%; key2; planner 2 | not attempted |
| S20 | 0.500/0.500/0.250/0.450; 50%→0%; key1; planner 1 | 1.000/1.000/0.500/0.900; 0%→0%; key2 | 0.000/0.000/0.250/0.050; 100%→100%; key2; judge 1, planner 1 | not attempted |
| S21 | 1.000/0.000/0.667/0.733; 0%→0%; key1 | 1.000/1.000/0.667/0.933; 0%→0%; key2 | 1.000/0.000/0.667/0.733; 0%→0%; key2 | not attempted |
| S22 | 1.000/—/1.000/1.000; —→—; key1 | 1.000/—/1.000/1.000; —→—; key2 | 1.000/—/1.000/1.000; —→—; key2 | not attempted |

## Selection

Saved-results optimizer returned **selected**. Total notional search expenditure USD 1.66292955, budget USD 5, provider calls during selection 0.
Selected combination: gemini38. Quality and hallucination gates met: True. A fallback is a measured complete configuration below one or more gates. [Optimizer table](optimize.csv).

Demo: bars chosen after seeing results; below the 0.80 target. Other gates remain unchanged.

| Comparison | Model | Q | Hallucination | USD/answer |
|---|---|---:|---:|---:|
| Before (strongest complete) | gemini-3.8-flash | 0.801 | 1.5% | 0.017839 |
| After (service selection) | gemini-3.8-flash | 0.801 | 1.5% | 0.017839 |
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
| gemini38 S13 | Submit an application for fresh registration for the black-box algorithm before altering and deploying… | “Algo Provider shall be required to apply for fresh registration in case…” (doc_11 p19) | supported |
| flashlite S09 | Use unique vendor client specific API keys and whitelisted static IPs for each user… | “access is being provided only through a unique vendor client specific API…” (doc_03 p6) | supported |
| flashlite S02 | Using a client API/algo facility to execute transactions on behalf of other persons or… | “The client shall ensure that API/ALGO PROVIDER facility provided by the Broker…” (doc_07 p1) | supported |
| gemini38 S20 | Rely on the April 30, 2026 consolidated circular for Non-Neat Frontend facilities and the… | “This consolidated circular replaces earlier consolidated circular NSE/MSD/67753 dated April 29, 2025,…” (doc_11 p1) | supported |
| gemini38 S16 | Disclose research service terms and fee structures clearly and obtain written client consent before… | “RA or research entity shall ensure that neither any research service is…” (doc_15 p16) | supported |
| gemini38 S09 | Empanel the fintech app with the broker as an authorized algo provider acting as… | “While algo providers shall not be regulated by SEBI, for better oversight,…” (doc_01 p3) | supported |
| flashlite S19 | Treating call recording retention as strictly mandatory for communications with institutional investors. | “Provided that the requirement to maintain call recordings of communications with clients…” (doc_14 p21) | supported |
| flashlite S11 | The broker enabling algorithmic trading for submitting IOC and market orders in the commodity… | “Immediate Or Cancel (IOC) and Market orders shall not be allowed to…” (doc_11 p40) | supported |
| flashlite S08 | Shifting the responsibility for Risk Management Systems (RMS) to the client or assuming the… | “the responsibility of outcome (Profit/Loss) is with the Tach-savvy client itself since…” (doc_11 p21) | supported |
| gemini38 S14 | Trading members must not subject client-developed algorithms operating at 8 OPS to individual strategy… | “If the flow of algo orders from the client to the broker…” (doc_11 p42) | supported |
| flashlite-v2 S14 | For a self-developed client trading at 8 OPS (below the 10 OPS threshold), ensure… | “In such case members shall be required to send the value in…” (doc_11 p45) | supported |
| gemini38 S07 | Obtain exchange registration and unique algo tagging for the retail strategy, ensuring it is… | “The facility of algo trading shall be provided by the broker only…” (doc_05 p12) | supported |
| flashlite S07 | Offering a joint retail strategy without prominent and complete fee disclosures or creating a… | “prominent and complete disclosures of all the charges shall be made to…” (doc_01 p4) | supported |
| gemini38 S10 | Verify that the client independently develops their own trading algorithms using programming knowledge and… | “Trading Members who are registering such “Tech-Savvy Retail Client” shall take an…” (doc_12 p2) | supported |
| gemini38 S03 | Deploying the registered self-coded algorithm on behalf of third-party investors outside the investor's defined… | “Further, the same registered Algo shall be permitted to be used by…” (doc_11 p40) | supported |

Missing or failed judgments remain outside the averages. See [per-case usage, cost and latency](evaluation_cases.csv).
