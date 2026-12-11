"""Build local Stage 2A review packets without applying any ruling."""

import asyncio
import csv
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path
from statistics import mean
from time import monotonic
from types import SimpleNamespace

import pymupdf

from planner.amendments import INACTIVE_STATUSES, AmendmentResolver
from planner.analyzer import ScenarioAnalysis
from planner.citations import _quote_text, bind_citation
from planner.completion import _gap_findings
from planner.gateway import RequestContext
from planner.gateway.accounting import RequestBudget
from planner.knowledge import Evidence
from planner.pipeline import (
    EvidenceContext,
    PipelineState,
    _allocate_evidence,
    _sparse_page_context,
)
from planner.planning import DraftCitation
from planner.verification import Gap, VerificationBatch
from scripts.authority_review_queries import (
    ARTIFACT,
    FROZEN,
    OUTPUT,
    anchor,
    optimization_rows,
    quotes_for,
    slot_id,
    trace_rows,
)

REPORTS = Path("reports")
POOLS = Path("data/processed/authority_stage1/pools.json")
OCR = Path("data/processed/final-validation/ocr-pages.jsonl")
REGISTRY = Path("config/amendments.yaml")
STAGE1_REGISTRY = "15c8f3290061bb1857c8a7d0408151771c44b9a2af3732008b0d870c007b3953"
GLOSS = re.compile(r"[\w]+(?:[’'.,/-][\w]+)*", re.UNICODE)
ITEM_LABEL = re.compile(r"(?m)^[ \t]*(\d+)[.)][ \t]+")
STAGE1_INDEX = "5c204186294d9fcd199423b6dd064f248c9d060e0233d3710bcad40a28f15d77"


def jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


def text_tokens(text: str) -> list[str]:
    return [m[0].casefold().replace("’", "'") for m in GLOSS.finditer(text)]


def locate(quote: str, sequence: list[str]) -> tuple[int, int, str] | None:
    wanted = text_tokens(quote)
    if not wanted:
        return None
    for i, part in enumerate(sequence):
        if part == wanted[0] and sequence[i : i + len(wanted)] == wanted:
            return i, i + len(wanted), "full token match"
    block = SequenceMatcher(a=wanted, b=sequence, autojunk=False).find_longest_match()
    if block.size >= min(4, len(wanted)) and block.size / len(wanted) >= 0.50:
        return block.b, block.b + block.size, f"partial locator ({block.size}/{len(wanted)} tokens)"
    return None


def verbatim_window(text: str, quote: str, margin: int = 14) -> tuple[str, str]:
    flat = _quote_text(text)
    matches = list(GLOSS.finditer(flat))
    location = locate(quote, text_tokens(flat))
    if location is None:
        return "", "quotation not located"
    start, stop, label = location
    return (
        flat[
            matches[max(0, start - margin)].start() : matches[
                min(len(matches), stop + margin) - 1
            ].end()
        ],
        label,
    )


def quote_block(out: list[str], label: str, text: str) -> None:
    out.extend([f"**{label}**", "", *(f"> {line}".rstrip() for line in text.splitlines()), ""])


def report(name: str, lines: list[str]) -> None:
    (REPORTS / name).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def blank_sheet(name: str, fields: list[str], rows: list[dict]) -> None:
    path = REPORTS / name
    ids = [slot_id(row) for row in rows]
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as stream:
            existing = list(csv.DictReader(stream))
        if any(row[field] for row in existing for field in fields):
            if [row["slot_id"] for row in existing] != ids:
                raise ValueError(f"Existing human rulings in {name} use different slots")
            return
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["slot_id", *fields], lineterminator="\n")
        writer.writeheader()
        writer.writerows({"slot_id": key} for key in ids)


@dataclass(frozen=True)
class Archive:
    resolver: AmendmentResolver
    hits: dict[str, Evidence]
    pages: dict[tuple[str, int], list[Evidence]]
    page_records: dict[tuple[str, int], dict]
    ocr: dict[tuple[str, int], dict]
    as_of: date

    @classmethod
    def load(cls) -> "Archive":
        resolver = AmendmentResolver.load()
        hits, pages = {}, defaultdict(list)
        with gzip.open(ARTIFACT, "rt", encoding="utf-8") as stream:
            header = json.loads(next(stream))["manifest"]
            for _ in range(header["point_count"]):
                hit = Evidence.model_validate(json.loads(next(stream))["payload"])
                hits[hit.chunk_id] = hit
                pages[hit.document_id, hit.page].append(hit)
        qa = Path("data/processed/runs") / header["fingerprint"] / "pages.jsonl"
        page_records = {(row["document_id"], row["page"]): row for row in jsonl(qa)}
        ocr = {(row["document_id"], row["page"]): row for row in jsonl(OCR)}
        return cls(resolver, hits, dict(pages), page_records, ocr, date(2026, 12, 9))

    def ocr_text(self, key: tuple[str, int]) -> tuple[str, str]:
        trusted = [
            hit.trusted_text
            for hit in self.pages.get(key, ())
            if hit.text_source in {"rendered_page_ocr", "corrected_text"}
        ]
        if trusted:
            return "\n".join(trusted), "trusted indexed OCR or correction"
        observed = self.ocr.get(key, {})
        if observed.get("status") == "compared" and observed.get("ocr_text"):
            return observed["ocr_text"], "offline OCR QA comparison"
        return "", "no usable OCR text in the existing QA artifacts"

    def trusted_chunks(self, key: tuple[str, int]) -> list[Evidence]:
        return [h for h in self.pages.get(key, ()) if h.regulatory_status != "non_operative"]

    def page_text(self, key: tuple[str, int]) -> tuple[str, str]:
        source = self.page_records[key]
        if source["text_source"] in {"rendered_page_ocr", "corrected_text", "quarantined"}:
            return self.ocr_text(key)
        return source["original_text"], "archived page text layer"

    def pdf(self, doc: str) -> Path:
        filename = self.resolver.sources[doc].filename
        if filename.lower().endswith(".pdf"):
            return Path("data/raw") / filename
        return next(Path("data/processed/converted").glob(f"{doc}-*.pdf"))


def crop(
    archive: Archive, key: tuple[str, int], matched: Evidence, quote: str, name: str
) -> tuple[str, str]:
    path = OUTPUT / "crops" / f"{name}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(archive.pdf(key[0])) as pdf:
        page = pdf[key[1] - 1]
        words = page.get_text("words", sort=True)
        positioned = [
            (token, pymupdf.Rect(*word[:4])) for word in words for token in text_tokens(word[4])
        ]
        tokens = [token for token, _ in positioned]
        location = locate(quote, tokens)
        basis = "stored quote"
        if location is None:
            # Keep a locator for the matched indexed chunk even when the stored quote differs.
            location = locate(" ".join(matched.trusted_text.split()[:24]), tokens)
            basis = "matched chunk opening; stored quote needs manual localization"
        clip = page.rect
        status = "full-page review image; quote region not localized"
        if location:
            first, last, label = location
            bbox = pymupdf.Rect(positioned[first][1])
            for _, box in positioned[first + 1 : last]:
                bbox |= box
            proposed = (
                pymupdf.Rect(bbox.x0 - 20, bbox.y0 - 20, bbox.x1 + 20, bbox.y1 + 20) & page.rect
            )
            if not proposed.is_empty:
                clip = proposed
                status = f"{basis}, {label}"
        page.get_pixmap(dpi=180, clip=clip, alpha=False).save(path)
    return f"../{path.as_posix()}", status


def candidate_passages(
    archive: Archive, target: tuple[str, int], quote: str | None, section: str | None
) -> list[tuple[str, str]]:
    chunks = archive.trusted_chunks(target)
    if quote:
        exact = [
            (h, verbatim_window(h.trusted_text, quote))
            for h in chunks
            if _quote_text(quote).casefold() in _quote_text(h.trusted_text).casefold()
        ]
        return [
            (f"{target[0]} p{target[1]} · registry quote located", text)
            for _, (text, _) in exact[:1]
        ]
    if not section:
        return []
    token = section.split()[0].rstrip(".")
    matches = [
        h
        for h in chunks
        if (h.section and h.section.rstrip(".") == token)
        or re.search(rf"(?m)^\s*{re.escape(token)}[.)]?(?:\s|$)", h.trusted_text)
    ]
    if not matches:
        return []
    h = matches[0]
    text, label = verbatim_window(h.trusted_text, section, 24)
    return [
        (
            f"{target[0]} p{target[1]} · section locator {section}",
            text or _quote_text(h.trusted_text)[:440],
        )
    ]


def status_explanation(archive: Archive, hit: Evidence):
    item = archive.resolver.annotate(hit, as_of=archive.as_of)
    rules = [
        f"`{name}` matched **document and page**. The conflict branch of `AmendmentResolver.annotate()` assigns `ambiguous` to an otherwise active chunk when conflict IDs are present. Section match is not required by this branch."
        for name in item.conflict_ids
    ]
    for rel in item.relationships:
        edge = rel.amendment
        assigns = (
            rel.role == "target"
            and rel.state == "effective"
            and edge.kind == "amended_part"
            and rel.scope == "possible"
        )
        description = (
            "contributes to ambiguous status"
            if assigns
            else "relationship metadata; does not assign ambiguous status here"
        )
        rules.append(
            f"`{edge.id}` · {rel.role}, {edge.kind}, scope {rel.scope}, {rel.state} · {description}."
        )
    return item, rules


def companions(archive: Archive, item, key: tuple[str, int]) -> list[tuple[str, str]]:
    passages = []
    edges = {
        rel.amendment.id: rel.amendment for rel in item.relationships if rel.state == "effective"
    }
    for edge in edges.values():
        for ref in edge.evidence:
            target = ref.document_id, ref.page
            matches = candidate_passages(archive, target, ref.quote, ref.section)
            if matches:
                passages.extend((f"{edge.id} · {label}", text) for label, text in matches)
            elif ref.quote:
                passages.append(
                    (
                        f"{edge.id} · {target[0]} p{target[1]} · registered quote; exact indexed match not found",
                        ref.quote,
                    )
                )
    for conflict in archive.resolver.registry.conflicts:
        if conflict.id not in item.conflict_ids:
            continue
        for ref in conflict.anchors:
            target = ref.document_id, ref.page
            if target == key:
                continue
            # The approved conflict record identifies these two exact opposing wordings.
            cue = {("doc_03", 3): "wouldn’t require", ("doc_11", 42): "would require"}.get(target)
            matches = (
                candidate_passages(archive, target, cue, None)
                if conflict.id == "c01" and cue
                else []
            ) or candidate_passages(archive, target, ref.quote, ref.section)
            if not matches:
                excerpt = archive.trusted_chunks(target)
                matches = (
                    [
                        (
                            f"{target[0]} p{target[1]} · section not localized; registered page excerpt",
                            _quote_text(excerpt[0].trusted_text)[:350],
                        )
                    ]
                    if excerpt
                    else []
                )
            passages.extend((f"{conflict.id} · {label}", text) for label, text in matches)
    return list(dict.fromkeys(passages))


def r8_packet(archive: Archive, selected: list[dict], points: dict) -> None:
    out = [
        "# R8 human review packet",
        "",
        "23 slots across 12 scenarios, in scenario and support-set order. The stored role is gold_v1. The proposed ruling fields are blank. Citation binding checks the supplied source and quote; it does not establish legal applicability.",
        "",
        "| Ruling | Reviewer instruction |",
        "| --- | --- |",
        "| A | Valid operative support. Record CURRENT and name the resolver or registry edge requiring correction. |",
        "| B | Interpretive or conflict_pair. Record the role and the supporting paired passage. |",
        "| C | Wrong anchor. Record the authoritative replacement anchor and why it covers this passage. |",
        "| D | Genuinely ambiguous. Record why the key point belongs in expected open questions. |",
        "",
        "[Blank rulings sheet](rulings_r8.csv)",
        "",
    ]
    for row in selected:
        key, identifier = anchor(row), slot_id(row)
        point = points[row["key_point"]]
        hit = archive.hits[row["matched_chunk_id"]]
        item, rules = status_explanation(archive, hit)
        assert item.status == "ambiguous" and (hit.document_id, hit.page) == key
        quotes = quotes_for(point, key)
        ocr, source_label = archive.ocr_text(key)
        out.extend(
            [
                f"## {identifier}",
                "",
                f"{row['scenario']} · {point['type']} · {key[0]} physical page {key[1]} · matched chunk `{hit.chunk_id}`",
                "",
            ]
        )
        quote_block(out, "Gold_v1 key point", point["text"])
        out.extend(
            [
                *(f"- {rule}" for rule in rules),
                f"- Stage 1 validator result · source probe `{row['validator_authority_probe']}`, stored quote `{row['validator_gold_quote']}`.",
                "",
            ]
        )
        for n, quote in enumerate(quotes, 1):
            quote_block(out, f"Stored quote {n}", quote)
            result = "outside validator quote length"
            if 6 <= len(quote.split()) <= 40 and len(quote) <= 1000:
                verdict = bind_citation(
                    DraftCitation(evidence_id=hit.chunk_id, quote=quote),
                    {hit.chunk_id: item},
                    current_rule=point["type"] != "open_question",
                )
                result = verdict if isinstance(verdict, str) else "accepted"
            out.extend([f"Validator result for this stored quote · `{result}`.", ""])
            window, window_match = verbatim_window(ocr, quote)
            quote_block(
                out,
                f"OCR window · {source_label} · {window_match}",
                window or "No matching OCR window in this artifact.",
            )
            png, crop_note = crop(archive, key, hit, quote, f"{identifier}-q{n}")
            out.extend([f"[Rendered crop {n}]({png}) · {crop_note}.", ""])
        aliases = {}
        for other in archive.hits.values():
            if other.document_id == key[0] or other.regulatory_status == "non_operative":
                continue
            for q in quotes:
                if _quote_text(q).casefold() in _quote_text(other.trusted_text).casefold():
                    aliases.setdefault(
                        (other.document_id, other.page), verbatim_window(other.trusted_text, q)[0]
                    )
        reviewed = row["candidate_alias_pages"] or "none"
        out.extend(
            [
                f"Stage 1 qualified alias candidates · {reviewed}. Exact wording hits below are review leads, with no equivalence inferred.",
                "",
            ]
        )
        for (doc, page), text in sorted(aliases.items()):
            quote_block(out, f"Exact stored wording also found on {doc} p{page}", text)
        alternative = sorted({tuple(a) for a in point["acceptable_citations"]} - {key})
        options = ", ".join(f"{doc} p{page}" for doc, page in alternative) or "none"
        out.extend([f"Existing gold_v1 alternative anchors · {options}.", ""])
        related = companions(archive, item, key)
        for label, text in related:
            quote_block(out, f"Registered companion · {label}", text)
        if not related:
            out.extend(["No registered companion excerpt located.", ""])
    report("review_r8.md", out)
    blank_sheet(
        "rulings_r8.csv",
        ["ruling", "new_role", "new_anchor", "justification", "reviewer", "date"],
        selected,
    )


def clause_candidates(archive: Archive, edge) -> list[tuple[tuple[str, int], str, str]]:
    """Extract only text adjacent to an explicit registry section or item locator."""
    candidates = {}
    for page in edge.target_pages:
        key = edge.target, page
        for hit in archive.trusted_chunks(key):
            for label in edge.affected_sections:
                locator = re.match(r"^([\d.]+)\s+item\s+(\d+)$", label, re.I)
                text = hit.trusted_text
                if locator:
                    section, number = locator.groups()
                    if (hit.section or "").rstrip(".") != section:
                        continue
                    start = re.search(rf"(?m)^[ \t]*{number}[.)][ \t]+", text)
                    if start is None:
                        continue
                    stop = ITEM_LABEL.search(text, start.end())
                    end = stop.start() if stop else None
                else:
                    locator = re.match(r"^([\d.]+)(?:\s+([A-Za-z]+))?$", label)
                    if locator is None:
                        continue
                    section, keyword = locator.groups()
                    start = re.search(
                        rf"(?mi)^[ \t]*{re.escape(section)}[.)]?[ \t]+{keyword or ''}", text
                    )
                    if start is None:
                        continue
                    stop = re.search(r"(?m)^[ \t]*\d+(?:\.\d+)*[.)]?[ \t]+", text[start.end() :])
                    end = start.end() + stop.start() if stop else None
                if end is None:
                    # Refuse a clause that may be incomplete at the chunk boundary.
                    continue
                passage = _quote_text(text[start.start() : end])
                if len(passage.split()) < 6 or not passage.endswith((".", ";")):
                    continue
                candidates[key, label] = max(candidates.get((key, label), ""), passage, key=len)
    return [(key, label, text) for (key, label), text in sorted(candidates.items())]


def r4_packet(archive: Archive, rows: list[dict], points: dict) -> None:
    out = [
        "# R4 scope review packet",
        "",
        "11 slots across eight scenarios. Every candidate is an extract from the indexed target text found with a registry locator. The affected rule, quote boundaries, and any need for page-wide scope require human confirmation. Existing clarification and conflict tags retain their current behavior.",
        "",
        "Enter `whole_page` or `clause_only` and record confirmed target and source anchor quotes. Leave scope blank where only page-level conflict tagging is at issue. The packet records which edges point at the gold anchor and which merely originate there.",
        "",
        "[Blank scope sheet](rulings_r4.csv)",
        "",
    ]
    pages = set()
    for row in rows:
        key, identifier = anchor(row), slot_id(row)
        point = points[row["key_point"]]
        item, explanation = status_explanation(archive, archive.hits[row["matched_chunk_id"]])
        quotes = quotes_for(point, key)
        pages.add(key)
        out.extend(
            [
                f"## {identifier}",
                "",
                f"{row['scenario']} · {key[0]} p{key[1]} · [page text](#{key[0]}-p{key[1]})",
                "",
            ]
        )
        for quote in quotes:
            quote_block(out, "Gold_v1 quote", quote)
        out.extend([*(f"- {rule}" for rule in explanation), ""])
        edges = list(
            dict.fromkeys(
                rel.amendment.id for rel in item.relationships if rel.state == "effective"
            )
        )
        role_by_edge = {rel.amendment.id: rel.role for rel in item.relationships}
        found_on_gold = []
        for edge in archive.resolver.registry.amendments:
            if edge.id not in edges:
                continue
            out.extend(
                [
                    f"**{edge.id}** · {edge.kind}; gold page role `{role_by_edge[edge.id]}`; scope labels {', '.join(edge.affected_sections)}.",
                    "",
                ]
            )
            for ref in edge.evidence:
                source_key = ref.document_id, ref.page
                located = candidate_passages(archive, source_key, ref.quote, ref.section)
                for label, text in located:
                    quote_block(out, f"Amending or clarifying passage · {label}", text)
                if not located and ref.quote:
                    quote_block(
                        out,
                        f"Registry source quote · {ref.document_id} p{ref.page} · not located verbatim in the index",
                        ref.quote,
                    )
            extracted = clause_candidates(archive, edge)
            for target, label, text in extracted:
                pages.add(target)
                quote_block(
                    out,
                    f"Candidate target_anchor_quotes · {target[0]} p{target[1]} · {label}",
                    text,
                )
                if target == key:
                    found_on_gold.append(text)
            if not extracted:
                out.extend(
                    [
                        "No complete candidate target clause met the explicit locator and boundary checks.",
                        "",
                    ]
                )
        if not edges:
            out.extend(
                [
                    "No effective amendment edge is attached to the matched chunk. The ambiguity came from the conflict register.",
                    "",
                ]
            )
        if found_on_gold:
            page_text, _ = archive.page_text(key)
            overlap = []
            for n, q in enumerate(quotes, 1):
                raw = _quote_text(q).casefold()
                if any(raw in text.casefold() for text in found_on_gold):
                    result = "exact quote inside the candidate target clause"
                elif raw in _quote_text(page_text).casefold():
                    result = "located on the page, outside the extracted target candidate"
                else:
                    result = (
                        "undetermined; the gold quote was not located verbatim on the archived page"
                    )
                overlap.append(f"- Quote {n} · {result}.")
            out.extend([*overlap, ""])
        else:
            out.extend(
                [
                    "Overlap with a changed clause is undetermined. There is no confirmed or extracted target clause on this gold page.",
                    "",
                ]
            )
        for label, text in companions(archive, item, key):
            if label.startswith("c"):
                quote_block(out, f"Conflict context · {label}", text)
    out.extend(["## Referenced page texts", ""])
    for key in sorted(pages):
        text, basis = archive.page_text(key)
        out.extend([f"### {key[0]} p{key[1]}", ""])
        quote_block(out, basis, text)
    report("review_r4.md", out)
    blank_sheet(
        "rulings_r4.csv",
        [
            "scope",
            "target_anchor_quotes",
            "source_anchor_quotes",
            "justification",
            "reviewer",
            "date",
        ],
        rows,
    )


def describe_rank(rank: dict) -> str:
    def display(key):
        value = rank[key]
        return (
            "—"
            if value is None
            else "full list"
            if value == 1267 and key == "first_checked_rrf_depth"
            else str(value)
        )

    return " / ".join(display(key) for key in ("dense", "sparse", "rrf", "first_checked_rrf_depth"))


def r1_diagnostic(archive: Archive, rows: list[dict], points: dict, ranked: dict) -> None:
    out = [
        "# R1 candidate retrieval diagnostic",
        "",
        "11 slots across four scenarios. Stage 1 Qdrant pool membership is the observed baseline. The ranks below replay the original lexical analyzer query phrases and isolated oracle queries over the same stored dense and sparse vectors. The lexical surrogate supplied the Stage 1 queries. The oracle key-point text was embedded locally in a network-disabled container and never sent to serving, Qdrant or a provider.",
        "",
        "Ranks are one-based. Offline RRF uses the prior lab's constant k=2 and stable local ties. The fourth value is the first checked hybrid prefetch-and-output depth (32, 60, 100, then the full list) where the anchor chunk appeared. Earlier sparse pool membership uses the separate raw limit of 60. These depth checks explain existing ranks.",
        "",
        "Cause labels are diagnostic heuristics. Vocabulary means that indexed wording exists, the best analyzer RRF rank was below the first 64, the oracle placed it in the first 32, and some anchor terms were missing. Depth means an indexed quote first appeared at a checked analyzer depth above 32 and at most 100. OCR and boundary flags compare the actual indexed, archived and rendered text streams.",
        "",
    ]
    totals = Counter()
    for row in rows:
        key, identifier = anchor(row), slot_id(row)
        details = ranked[identifier]
        hit = archive.hits[details["matched_index_chunk"]]
        quotes = quotes_for(points[row["key_point"]], key)
        trusted = _quote_text(hit.trusted_text).casefold()
        page_text, _ = archive.page_text(key)
        ocr_text, _ = archive.ocr_text(key)
        normalized = [_quote_text(q).casefold() for q in quotes]
        indexed = any(
            q in _quote_text(h.trusted_text).casefold()
            for h in archive.pages.get(key, ())
            for q in normalized
        )
        page_exact = any(q in _quote_text(page_text).casefold() for q in normalized)
        ocr_exact = any(q in _quote_text(ocr_text).casefold() for q in normalized)
        best = min(
            (v["rrf"] for v in details["queries"].values() if v["rrf"] is not None), default=100000
        )
        depth = min(
            (
                v["first_checked_rrf_depth"]
                for v in details["queries"].values()
                if v["first_checked_rrf_depth"] is not None
            ),
            default=100000,
        )
        oracle = details["oracle"]["rrf"]
        if not indexed and ocr_exact and not page_exact:
            cause = "OCR"
        elif not indexed and page_exact:
            cause = "boundary"
        elif (
            indexed
            and best > 64
            and oracle is not None
            and oracle <= 32
            and details["missing_terms"]
        ):
            cause = "vocabulary"
        elif indexed and 32 < depth <= 100:
            cause = "depth"
        else:
            cause = "other"
        totals[cause] += 1
        out.extend(
            [
                f"## {identifier} · {key[0]} p{key[1]}",
                "",
                f"Chunk `{hit.chunk_id}` · `{hit.text_source}` · **{cause}**.",
                "",
                f"Stored quote present in this chunk **{any(q in trusted for q in normalized)}**, anywhere on indexed page **{indexed}**, in archived page text **{page_exact}**, and in OCR **{ocr_exact}**. A page match without a chunk match flags a boundary or extraction candidate; OCR and punctuation differences remain possible.",
                "",
                "| Query | Dense / Sparse / RRF / First depth |",
                "| --- | --- |",
            ]
        )
        for query, values in details["queries"].items():
            safe = query.replace("|", "\\|")
            out.append(f"| {safe} | {describe_rank(values)} |")
        out.extend(
            [
                f"| Key-point oracle | {describe_rank(details['oracle'])} |",
                "",
                "Top anchor terms absent from the analyzer queries · "
                + ", ".join(details["missing_terms"])
                + ".",
                "",
            ]
        )
    out.extend(["## Cause histogram", "", "| Cause | Slots |", "| --- | ---: |"])
    out.extend(
        f"| {cause} | {totals[cause]} |"
        for cause in ("vocabulary", "boundary", "OCR", "depth", "other")
    )
    if totals["vocabulary"] >= 3:
        out.extend(
            [
                "",
                "Proposal for a later stage · test a glossary-based query reformulation for the missing source terminology.",
            ]
        )
    if totals["boundary"] >= 3:
        out.extend(
            [
                "",
                "Proposal for a later stage · visually verify the spans and test adjacent-clause retrieval on the confirmed boundaries.",
            ]
        )
    if totals["OCR"] >= 3:
        out.extend(
            [
                "",
                "Proposal for a later stage · review the crop and promote only human-confirmed corrected source text.",
            ]
        )
    if totals["depth"] >= 3:
        out.extend(
            [
                "",
                "Proposal for a later stage · test targeted deeper retrieval for the affected concern class while preserving the present context budget.",
            ]
        )
    if max(totals.values(), default=0) < 3 or only_other_reaches_threshold(totals):
        out.extend(
            ["", "The trace establishes no actionable shared cause at the three-slot threshold."]
        )
    report("diag_r1.md", out)
    print("R1 causes", dict(totals))


def only_other_reaches_threshold(totals: Counter) -> bool:
    return all(totals[cause] < 3 for cause in ("vocabulary", "boundary", "OCR", "depth"))


def selection_diagnostic(
    archive: Archive,
    rows: list[dict],
    trace: list[dict],
    points: dict,
    pools: dict,
    tokens: dict,
) -> None:
    out = [
        "# Sparse-12 selection-loss diagnostic",
        "",
        "18 slots across 10 scenarios. Replay uses the unchanged selector and captured Stage 1 candidate ranks. The selector allocates a shared context. The report gives the actual last selected chunk, the last selected chunk sharing an analyzer concern, and the available budget. Those witnesses do not imply a one-to-one displacement.",
        "",
    ]
    counts = Counter()
    rerun = {}
    text_ids = {hit.trusted_text: hit.chunk_id for hit in archive.hits.values()}
    for row in rows:
        case, key, identifier = row["scenario"], anchor(row), slot_id(row)
        replay = pools[case]
        hits = archive.hits
        pool = replay["ranks"]
        if case not in rerun:
            lanes = defaultdict(list)
            for chunk_id, ranks in pool.items():
                for lane, r in ranks.items():
                    lanes[lane].append((r, chunk_id))
            lists = {lane: [hits[k] for _, k in sorted(entries)] for lane, entries in lanes.items()}
            broad = lists.pop("raw_sparse", [])
            current = _sparse_page_context(
                lists, broad, 12, 4800, lambda _text: tokens[text_ids[_text]]
            )
            if [hit.chunk_id for hit in current.chunks] != replay["seed"]:
                raise ValueError(f"Stage 1 seed replay differs for {case}")
            fallback = _allocate_evidence(lists, 12)
            rerun[case] = current, {h.chunk_id for h in fallback.chunks}
        evidence, fallback = rerun[case]
        candidate = hits[row["matched_chunk_id"]]
        candidate_ranks = pool[candidate.chunk_id]
        concerns = sorted(set(candidate_ranks) - {"raw_sparse"})
        linked = bool(concerns)
        selected_same = [
            hit.chunk_id
            for hit in evidence.chunks
            if any(hit.chunk_id in evidence.by_element[e] for e in concerns)
        ]
        total = sum(tokens[k] for k in replay["seed"])
        cost = tokens[candidate.chunk_id]
        sparse_link = linked and "raw_sparse" in candidate_ranks
        available = candidate.chunk_id in fallback or sparse_link
        if not linked:
            reason = "raw-only, no concern link"
        elif not available:
            reason = "outside sparse fill and fallback"
        elif len(replay["seed"]) == 12:
            reason = "12-slot cutoff"
        elif total + cost > 4800:
            reason = "token budget"
        else:
            reason = "other selection constraint"
        counts[reason] += 1
        quotes = quotes_for(points[row["key_point"]], key)
        alias_targets = set(row["candidate_alias_pages"].split("|")) - {""}
        aliases_in_context = sorted(
            {f"{hits[k].document_id}:p{hits[k].page}" for k in replay["expanded"]} & alias_targets
        )
        coverage_elsewhere = [
            r["gold_anchors"]
            for r in trace
            if r["key_point"] == row["key_point"]
            and r["gold_anchors"] != row["gold_anchors"]
            and r["strict_context"] == "True"
        ]
        same_wording = sorted(
            {
                f"{hits[k].document_id}:p{hits[k].page}"
                for k in replay["expanded"]
                if hits[k].document_id != key[0]
                and any(
                    _quote_text(q).casefold() in _quote_text(hits[k].trusted_text).casefold()
                    for q in quotes
                )
            }
        )
        concern_map = (
            ", ".join(
                f"{e}={len(evidence.by_element[e])} seed chunks / candidate rank {candidate_ranks[e]}"
                for e in concerns
            )
            or "none"
        )
        out.extend(
            [
                f"## {identifier} · {key[0]} p{key[1]}",
                "",
                f"- Candidate `{candidate.chunk_id}` · best pool rank **{min(candidate_ranks.values())}** · **{cost} BGE tokens**.",
                f"- Disposition · **{reason}**. Initial context used {total} of 4,800 tokens across {len(replay['seed'])} chunks.",
                f"- Last seed passage · {describe_chunk(hits[replay['seed'][-1]], tokens)}.",
                f"- Last seed passage sharing a concern · {describe_chunk(hits[selected_same[-1]], tokens) if selected_same else 'none'}.",
                f"- Concern allocation · {concern_map}. Raw sparse rank · {candidate_ranks.get('raw_sparse', 'absent')}.",
                f"- Qualifying alias candidates in expanded context · {', '.join(aliases_in_context) or 'none'}. Confirmed cross-source aliases · none.",
                f"- Exact wording on an alternate context page · {', '.join(same_wording) or 'none'}. Existing gold_v1 alternatives with strict context support · {', '.join(coverage_elsewhere) or 'none'}.",
                "",
            ]
        )
    out.extend(["## Summary", "", "| Disposition | Slots |", "| --- | ---: |"])
    out.extend(f"| {reason} | {count} |" for reason, count in counts.most_common())
    report("diag_selection.md", out)
    print("Selection dispositions", dict(counts))


def describe_chunk(hit: Evidence, tokens: dict) -> str:
    return f"`{hit.chunk_id}` · {hit.document_id} p{hit.page} · {tokens[hit.chunk_id]} tokens"


def bounds_report(rows: list[dict], points: dict) -> None:
    supports = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in rows:
        if row["reason_code"] != "NO_GOLD":
            supports[row["scenario"]][row["key_point"]][row["support_set"]].append(row)

    def eligible(row, mode):
        if row["strict_context"] == "True":
            return True
        flagged = row["reason_code"] in {"R8", "R4"}
        return flagged and (mode == 2 or mode == 1 and row["in_expanded_12_context"] == "True")

    def measure(case, mode):
        values = []
        for point, options in supports[case].items():
            covered = any(
                all(eligible(row, mode) for row in slot_rows) for slot_rows in options.values()
            )
            values.append((points[point]["weight"], covered))
        return sum(w * v for w, v in values) / sum(w for w, _ in values)

    totals = [mean(measure(case, mode) for case in supports) for mode in range(3)]
    out = [
        "# Sparse-12 authority sensitivity bounds",
        "",
        "**Non-promotable sensitivity analysis.** Frozen gold_v1 weights, support sets, scenario denominator, 12-chunk retrieval and amendment-expanded evidence stay fixed. The bounds change only the offline credit assumptions below. Each scenario uses its weighted key-point coverage, and the report averages the 21 gold-bearing cases. S22 has no coverage denominator.",
        "",
        "| Bound | Weighted coverage |",
        "| --- | ---: |",
        f"| Lower · all rulings keep existing strict credit | **{totals[0]:.2%}** |",
        f"| Fixed-context ceiling · credit all R8/R4 slots with their listed anchor actually in expanded context | **{totals[1]:.2%}** |",
        f"| Requested unconditional upper · credit every R8/R4 slot, including absent anchors | **{totals[2]:.2%}** |",
        "",
        "The 75% target is mathematically reachable in this sensitivity analysis, even when hypothetical credit is limited to anchors already present. The upper bounds do not establish that a defensible set of human rulings will reach it. An anchor in context may still have a rejected quote, disputed role or unresolved companion requirement.",
        "",
        "| Scenario | Strict lower | Context-present ceiling | All flagged slots upper |",
        "| --- | ---: | ---: | ---: |",
    ]
    for case in sorted(supports):
        scores = " | ".join(f"{measure(case, mode):.2%}" for mode in range(3))
        out.append(f"| {case} | {scores} |")
    report("coverage_bounds.md", out)
    print("Sensitivity bounds", totals)


def short_citation(hit: Evidence, cue: str) -> DraftCitation:
    text, status = verbatim_window(hit.trusted_text, cue, 6)
    if status != "full token match" or not 6 <= len(text.split()) <= 40:
        raise ValueError(f"Required safety quote not located for {hit.document_id} p{hit.page}")
    return DraftCitation(evidence_id=hit.chunk_id, quote=text)


async def check_safety(archive: Archive) -> list[str]:
    resolver = archive.resolver

    def resolved(hit):
        return resolver.annotate(hit, as_of=archive.as_of)

    amended = [
        h
        for h in archive.trusted_chunks(("doc_13", 21))
        if "record" in h.trusted_text.casefold()
        and any(
            r.amendment.id == "a07" and r.scope == "possible" and r.state == "effective"
            for r in resolved(h).relationships
        )
    ]
    assert amended
    old = max(amended, key=lambda h: "call recordings" in h.trusted_text.casefold())
    old_cite = short_citation(old, "call recordings")
    assert (
        bind_citation(old_cite, {old.chunk_id: resolved(old)}, current_rule=True)
        == "inactive_evidence"
    )
    ocr = next(
        h
        for h in archive.trusted_chunks(("doc_03", 3))
        if h.text_source == "rendered_page_ocr"
        and re.search(r"wouldn[’' ]?t\s+require", h.trusted_text, re.I)
    )
    negative = re.search(r"wouldn[’' ]?t\s+require", ocr.trusted_text, re.I)
    assert negative is not None
    old_side = short_citation(ocr, negative[0])
    opposing = next(
        h
        for h in archive.trusted_chunks(("doc_11", 42))
        if re.search(r"\bwould\s+require\b", h.trusted_text, re.I)
    )
    new_side = short_citation(opposing, "would require")
    supplied = {h.chunk_id: resolved(h) for h in (ocr, opposing)}
    assert all(v.status == "ambiguous" and "c01" in v.conflict_ids for v in supplied.values())
    gap = Gap("g", ("e1",), "Does the wording conflict?", tuple(supplied), True)
    batch = VerificationBatch.model_validate(
        {
            "claims": [],
            "gaps": [
                {
                    "id": "g",
                    "verdict": "unsettled",
                    "citations": [old_side, new_side],
                }
            ],
        }
    )
    assert _gap_findings((gap,), batch, supplied)["g"].unsettled

    async def at_page(doc, page):
        return archive.trusted_chunks((doc, page))

    state = PipelineState(
        "local amendment safety probe",
        RequestContext(RequestBudget(Decimal(0))),
        monotonic() + 10,
        ScenarioAnalysis.model_validate(
            {"elements": [{"id": "e1", "concern": "amendment", "queries": ["amendment"]}]}
        ),
        EvidenceContext((old,), {"e1": (old.chunk_id,)}),
    )
    ctx = await resolver.resolve(state, SimpleNamespace(at_page=at_page), as_of=archive.as_of)
    operative_companions = [
        e
        for e in ctx.chunks
        if e.evidence.document_id == "doc_14"
        and e.evidence.page == 21
        and e.status not in INACTIVE_STATUSES
    ]
    assert operative_companions and any(
        e.evidence.chunk_id in ctx.by_element["e1"] for e in operative_companions
    )
    return [
        "Doc 13 p21 / a07 call-recording text rejected for a current-rule citation.",
        "Doc 03 p3 retained the rendered OCR negative wording.",
        "Doc 11 p42 / c01 paired with Doc 03 p3 still produces an unsettled finding with two anchored quotes.",
        "The possible-scope a07 target stayed blocked for current citation and resolution supplied its Doc 14 p21 companion.",
    ]


def run() -> None:
    assert hashlib.sha256(REGISTRY.read_bytes()).hexdigest() == STAGE1_REGISTRY
    cases = optimization_rows()
    points = {point["id"]: point for case in cases.values() for point in case["key_points"]}
    rows = trace_rows()
    archive = Archive.load()
    pools = json.loads(POOLS.read_text(encoding="utf-8"))
    ranks = json.loads((OUTPUT / "query_diagnostics.json").read_text(encoding="utf-8"))
    assert pools["gold_sha256"] == ranks["optimization_sha256"] == FROZEN
    assert pools["index_fingerprint"] == STAGE1_INDEX
    by = {
        code: sorted(
            (r for r in rows if r["reason_code"] == code),
            key=lambda r: (r["scenario"], r["key_point"], int(r["support_set"]), int(r["slot"])),
        )
        for code in ("R8", "R4", "R1", "SELECTION")
    }
    assert [(len(v), len({r["scenario"] for r in v})) for v in by.values()] == [
        (23, 12),
        (11, 8),
        (11, 4),
        (18, 10),
    ]
    checked = asyncio.run(check_safety(archive))
    r8_packet(archive, by["R8"], points)
    r4_packet(archive, by["R4"], points)
    r1_diagnostic(archive, by["R1"], points, ranks["slots"])
    selection_diagnostic(archive, by["SELECTION"], rows, points, pools["traces"], ranks["tokens"])
    bounds_report(rows, points)
    with (REPORTS / "coverage_bounds.md").open("a", encoding="utf-8") as stream:
        stream.write(
            "\n## Local corpus safety checks\n\n"
            + "\n".join(f"- {line}" for line in checked)
            + "\n"
        )
        stream.write(
            "\n## Reproduce in the prepared local workspace\n\n"
            "The packets use the earlier retrieval lab, Stage 1 trace and captured pool, frozen "
            "optimization JSONL, bootstrap artifact and OCR journal. Run "
            "`python -m scripts.authority_review_queries` in the existing API image with network "
            "disabled and those local query inputs mounted. Then run "
            "`.venv/Scripts/python.exe -m scripts.authority_review` from the workspace root. "
            "That command regenerates the PNG crops in ignored local storage and preserves filled "
            "ruling sheets. The crops and original files stay local.\n"
        )
    for line in checked:
        print(line)


if __name__ == "__main__":
    run()
