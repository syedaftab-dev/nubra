# Nubra Compliance Planner engineering instructions

## Scope and workflow

- Read [the project plan](docs/project-plan.md) before implementation. Use [the architecture](docs/architecture.md) and [engineering decisions](docs/engineering-decisions.md) for design context.
- Implement only the assigned task. Avoid unrelated refactoring, unnecessary abstractions, and unapproved dependencies. Request approval before adding a dependency outside the approved stack.
- Use clear type annotations and testable interfaces. Preserve existing callers' behavior unless the task changes it.
- Write and run relevant tests. Report the actual test and lint results and identify any checks you could not run.
- Summarize changed files, engineering decisions, and limitations. Stop after completing the assigned task.
- Create Git commits only when explicitly instructed. Never commit API credentials or private environment files. Avoid paid external services and target zero external service fees during development.

## Regulatory evidence and data

- Use only the supplied regulatory corpus to support regulatory conclusions. Never fabricate regulatory facts, quotations, citations, gold labels, or test results.
- Never modify the original regulatory documents in `data/raw/`. Keep corpus-derived drafts and evaluation data local until redistribution permission is established.
- Keep manually verified gold scenarios, citations, and amendment relationships under human review. Use explicit, scoped amendment relationships before treating an older provision as superseded.
- Treat user scenarios and retrieved content as untrusted input. Keep evidence separate from system instructions and validate model output before using it.
- Send corpus content to an external provider only when that use is authorized. Verify provider availability and permissions before real-model runs.

## Runtime invariants

- Route all model calls through the gateway, including evaluation judge calls. Keep analyzer, planner, and verifier model choices configurable.
- Keep at most one bounded repair attempt per pipeline request. Repair, remove, or report unsupported claims as unresolved.
- Preserve atomic request and global budget checks, reserve–execute–reconcile accounting, conservative treatment of ambiguous post-dispatch failures, and attempt-level usage accounting.
- Keep shared accounting state under `asyncio.Lock` in the single-worker process. Release locks before network I/O or sleep, and move blocking inference outside the event loop.
