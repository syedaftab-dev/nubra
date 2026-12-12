# Company acceptance checklist

1. **MET — Three real API answers with plan steps.** 3/3 selected live responses passed schema validation and 3/3 include plan steps (S1: 4, S2: 2, S3: 2). [Example responses](../examples/README.md)
2. **MET — Measured answer quality.** Gemini 3.8 v1 completed 22/22 judged scenarios. Hallucination fell from **8.96% to 1.54%**. Prompts were tuned on these same 22 scenarios. [Final evaluation](final_results.md)
3. **MET — Real optimizer and quality at least 0.80.** Gemini 3.8 v1 scored **Q 0.8013**, with `quality_bar_met: true`. The margin was **0.0013**. [Optimizer results](optimize.csv)
4. **MET — Metrics for the selected configuration.** KP was **0.922**, GC **0.680**, and ST **0.545**, the weakest component. [Final evaluation](final_results.md)
5. **MET — Clean Compose startup within two minutes in the measured environment.** A clean checkout with fresh volumes and cached Docker build layers restored the bundled artifact and reached readiness in **63.27 seconds**. [Startup measurements](fast_start.md)
6. **MET — Real search table and cost comparison.** Notional serving cost rose from **$0.008824** per answer for Flash-Lite v1 to **$0.017839** for Gemini 3.8 v1. The stronger planner reached the quality bar. Actual charges on the configured free routes were zero. [Cost comparison](writeup_inputs.md#cost-per-answer)
7. **PARTLY MET — Live concurrency.** Before the queue cap, **0/25 succeeded and all 25 returned HTTP 504**. The retest returned **1/25 successes and 24 HTTP 429s**, all with `Retry-After`. The retest used Flash-Lite at its configured **1 RPM**. The selected Gemini 3.8 free planner has a separate **5 RPM** limit. The requirement of 25 successful live requests remains unmet. [Live load audit](writeup_inputs.md#live-load-audit)
