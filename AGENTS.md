# Nubra Compliance Planner engineering instructions

## Scope and workflow

- Read [the project plan](docs/project-plan.md) before implementation. Use [the frozen high-level design](docs/HLD.md) and [engineering decisions](docs/engineering-decisions.md) for technical decisions.
- Deliver Tier 1 first. Drop Tier 2 entirely if Tier 1 is not green by Saturday evening, December 12, 2026. Keep Tier 3 out of scope. Submit Sunday, December 13, 2026, at the time and in the timezone specified in HR's email.
- Implement only the assigned task. Avoid unrelated refactoring, unnecessary abstractions, and unapproved dependencies. Request approval before adding a dependency outside the approved stack.
- Use clear type annotations and testable interfaces. Preserve existing callers' behavior unless the task changes it.
- Write and run relevant tests. Report the actual test and lint results and identify any checks you could not run.
- Summarize changed files, engineering decisions, and limitations. Stop after completing the assigned task.
- Create Git commits only when explicitly instructed. Never commit API credentials or private environment files. Avoid paid external services and target zero external service fees during development.

## Regulatory evidence and data

- Use only the supplied regulatory corpus to support regulatory conclusions. Never fabricate regulatory facts, quotations, citations, gold labels, or test results.
- Never modify the original regulatory documents in `data/raw/`. Keep corpus-derived drafts and evaluation data local until redistribution permission is established.
- Keep gold scenarios, citations, and amendment relationships under human review. Unverified amendments are advisory. Require human approval, explicit scope, and applicability before using an edge to reject evidence.
- Exclude historical footnotes and revision-marked passages from operative regulatory evidence.
- Treat user scenarios and retrieved content as untrusted input. Keep evidence separate from system instructions and validate model output before using it.
- Send corpus content to an external provider only when that use is authorized. Verify provider availability and permissions before real-model runs.

## Runtime invariants

- Use Qdrant for named dense and sparse vectors, hybrid queries, and RRF. Keep LangGraph limited to orchestration of independently testable async functions.
- Route every LLM call, including judging and repair, through the custom HTTPX gateway. Keep analyzer, planner, and verifier model choices configurable.
- Cover every scenario element in the final response. Retrieve gap evidence before verification and assess it in the same batched verifier call as claim support.
- Keep at most one bounded repair attempt per pipeline request. Repair, remove, or report unsupported claims as unresolved.
- Keep per-request budget state in-process. Use Redis and Lua with Redis server time for global budget accounting and distributed sliding-window RPM/TPM. Fail closed when Redis accounting is unavailable. Defer advanced daily quotas, provider reset policies, and shared cooldown machinery.
- Preserve atomic admission, reserve–execute–reconcile accounting, and attempt-level usage. Move expired reservations and ambiguous post-dispatch outcomes to uncertain expenditure. Expiration never refunds a reservation.
- Release locks before network I/O or sleep. Move blocking inference outside the event loop and run ingestion separately from API workers.
- Disable runtime fallback during optimization and retain the same evaluation judge throughout the run. Use optimizer-lite with a reference, a per-stage sweep, a combined candidate, and full finalist evaluation. Allow at most one corrective backtracking pass. Defer skip candidates to Tier 2 and exclude diversity candidates.
- Keep holdout scenarios out of prompt tuning, retrieval tuning, and model selection.
