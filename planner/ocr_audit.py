"""Resumable local OCR comparison. Diagnostic flags require human review."""

import argparse
import json
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from difflib import SequenceMatcher
from pathlib import Path
from time import perf_counter

import pymupdf

from planner.documents import LocalTools, load_sources, normalize
from planner.indexer import CorpusPaths, write_json

NEGATIVE = re.compile(r"\b(?:not|no|never|without|neither|prohibited|shalln't|\w+n['’]t)\b", re.I)
NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)*(?:\s*%)?(?!\w)")


def compare_text(layer: str, ocr: str) -> dict:
    left, right = normalize(layer).casefold(), normalize(ocr).casefold()
    return {
        "similarity": round(SequenceMatcher(None, left.split(), right.split()).ratio(), 4),
        "negative_count_differs": len(NEGATIVE.findall(left)) != len(NEGATIVE.findall(right)),
        "numbers_differ": Counter(NUMBER.findall(left)) != Counter(NUMBER.findall(right)),
        "text_layer_empty": not left,
        "ocr_empty": not right,
    }


def inspect_page(tools: LocalTools, path: Path, doc: str, page: int, tables: bool) -> dict:
    row = {"document_id": doc, "page": page}
    try:
        with pymupdf.open(path) as pdf:
            original = pdf[page - 1].get_text("text", sort=True)
            ocr = tools.render_ocr(pdf[page - 1])
    except Exception as exc:
        return {**row, "status": "error", "error_type": type(exc).__name__}
    flags = compare_text(original, ocr)
    return {
        **row,
        "status": "compared",
        **flags,
        "table_discrepancy_candidate": tables
        and (flags["numbers_differ"] or flags["similarity"] < 0.8),
        "revision_marked_source": doc == "doc_16",
        "text_layer": original,
        "ocr_text": ocr,
    }


def records(path: Path, *, recover_tail: bool = False) -> dict:
    if not path.exists():
        return {}
    result = {}
    lines = path.read_bytes().splitlines(keepends=True)
    for index, raw in enumerate(lines):
        if not raw.strip():
            continue
        unfinished = recover_tail and index == len(lines) - 1 and not raw.endswith(b"\n")
        try:
            row = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            if not unfinished:
                raise
            with path.open("r+b") as stream:
                stream.truncate(sum(map(len, lines[:-1])))
            break
        if unfinished:
            with path.open("ab") as stream:
                stream.write(b"\n")
        result[(row["document_id"], row["page"])] = row
    return result


def run(output: Path, previous: Path, workers: int) -> None:
    start = perf_counter()
    paths = CorpusPaths()
    output.mkdir(parents=True, exist_ok=True)
    journal = output / "ocr-pages.jsonl"
    old = records(previous)
    completed = records(journal, recover_tail=True)
    tools = LocalTools.discover()
    if not tools.ocr or not tools.ocr_version:
        raise RuntimeError("The ingestion image must provide Tesseract")
    jobs = []
    for source in load_sources(paths.raw, paths.manifest):
        path = paths.raw / source.filename
        if path.suffix.lower() == ".docx":
            path = tools.convert(source, paths.raw, paths.output)
        with pymupdf.open(path) as pdf:
            for page in range(1, pdf.page_count + 1):
                key = (source.id, page)
                baseline = old.get(key, {})
                if (
                    baseline.get("ocr_status") == "compared"
                    or completed.get(key, {}).get("status") == "compared"
                ):
                    continue
                jobs.append((path, source.id, page, bool(baseline.get("ruled_tables", 0))))
    # Run the revision-marked chapter after the other documents.
    with journal.open("a", encoding="utf-8", newline="\n") as stream:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for group in (False, True):
                futures = [
                    pool.submit(inspect_page, tools, *job)
                    for job in jobs
                    if (job[1] == "doc_16") == group
                ]
                for future in as_completed(futures):
                    row = future.result()
                    completed[(row["document_id"], row["page"])] = row
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    stream.flush()
    diagnostics = [row for row in completed.values() if row["status"] == "compared"]
    summary = {
        "baseline_comparisons": sum(row.get("ocr_status") == "compared" for row in old.values()),
        "new_comparisons": len(diagnostics),
        "new_comparisons_document_16": sum(row["document_id"] == "doc_16" for row in diagnostics),
        "errors": [
            {"document_id": doc, "page": page, "error_type": row["error_type"]}
            for (doc, page), row in completed.items()
            if row["status"] == "error"
        ],
        "diagnostic_counts": {
            key: sum(row[key] for row in diagnostics)
            for key in (
                "negative_count_differs",
                "numbers_differ",
                "table_discrepancy_candidate",
                "ocr_empty",
            )
        },
        "tesseract_version": tools.ocr_version,
        "seconds_this_execution": round(perf_counter() - start, 3),
    }
    write_json(output / "ocr-summary.json", summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    args = parser.parse_args()
    run(args.output, args.previous, args.workers)
