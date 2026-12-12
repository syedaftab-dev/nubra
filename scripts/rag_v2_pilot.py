"""Compare unwanted draft items on the five Flash-Lite pilot cases offline."""

import json
from pathlib import Path

from planner.evaluation import load_cases
from scripts.rag_final_evaluation import ROOT

PILOT_IDS = ("S01", "S02", "S04", "S06", "S07")


def main() -> bool:
    cases = {case.id: case for case in load_cases(Path("eval/scenarios.jsonl"))}
    lines = [
        "# Flash-Lite v2 pilot",
        "",
        "Raw draft items in the two categories whose expected presence is false. No judge calls.",
        "",
        "| Case | v1 extra prohibitions / questions | v2 extra prohibitions / questions |",
        "|---|---:|---:|",
    ]
    totals = [0, 0]
    complete = 0
    for case_id in PILOT_IDS:
        expect = cases[case_id].expect
        cells = []
        for index, name in enumerate(("flashlite", "flashlite-v2")):
            path = ROOT / name / f"{case_id}-result.json"
            archived = ROOT / "flashlite-v2-pilot" / path.name
            if index and archived.exists():
                path = archived
            row = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not row.get("schema_valid"):
                cells.append(row.get("error", "pending"))
                continue
            complete += index
            count = [
                len(row["draft"][field]) if not getattr(expect, field) else 0
                for field in ("not_allowed", "open_questions")
            ]
            totals[index] += sum(count)
            cells.append(" / ".join(map(str, count)))
        lines.append(f"| {case_id} | {' | '.join(cells)} |")
    passed = complete == len(PILOT_IDS) and totals[1] < totals[0]
    lines += [
        "",
        f"v2 complete: {complete}/{len(PILOT_IDS)}. Total extra items: {totals[0]} → {totals[1]}. Full-run gate: {'passed' if passed else 'pending or unmet'}.",
    ]
    Path("reports/v2_pilot.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[-1].replace("→", "->"), flush=True)
    return passed


if __name__ == "__main__":
    raise SystemExit(0 if main() else 2)
