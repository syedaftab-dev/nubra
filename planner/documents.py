"""Read-only corpus validation, conversion, extraction and offline page QA."""

from __future__ import annotations

import csv
import os
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import pymupdf
import yaml
from pydantic import BaseModel, Field

from planner.knowledge import ContentType, RegulatoryStatus, fingerprint

EXTRACTION_VERSION = 1
OCR_DPI = 220
CONVERSION_SETTINGS = ["headless", "writer_pdf_Export", "C.UTF-8", "UTC"]
OCR_OVERRIDES = {("doc_03", 2), ("doc_03", 3), ("doc_03", 4)}
LIGATURES = str.maketrans(
    {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "\u00a0": " ", "\u202f": " "}
)


class InputError(RuntimeError):
    """A corpus or local document-tool input could not be processed."""


class Source(BaseModel):
    id: str
    filename: str
    issuer: str
    authority_rank: int
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int
    page_count: int | None
    status: str
    document_type: str
    date: str | None = None
    date_kind: str | None = None
    effective_date: str | None = None
    review_status: str | None = None
    reviewer: str | None = None
    review_date: str | None = None
    priority_review_pages: list[int] = Field(default_factory=list)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load_sources(raw: Path, manifest_path: Path) -> list[Source]:
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    sources = [Source.model_validate(row) for row in manifest["documents"]]
    if (
        not sources
        or len(sources) != manifest["document_count"]
        or len({source.id for source in sources}) != len(sources)
        or len({source.filename for source in sources}) != len(sources)
    ):
        raise InputError("Corpus manifest counts or IDs are invalid")
    root = raw.resolve()
    for source in sources:
        path = root / source.filename
        if path.resolve().parent != root or not path.is_file():
            raise InputError(f"{source.id}: source file is missing or outside the corpus directory")
        if path.suffix.lower() not in {".pdf", ".docx"}:
            raise InputError(f"{source.id}: unsupported document format")
        if path.stat().st_size != source.size_bytes or digest(path) != source.sha256:
            raise InputError(f"{source.id}: source hash or size differs from the manifest")
    return sources


def load_qa_checklist(path: Path) -> dict[tuple[str, int], dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {(row["document_id"], int(row["page"])): row for row in csv.DictReader(stream)}


def validate_amendments(path: Path, sources: list[Source]) -> str:
    registry = yaml.safe_load(path.read_text(encoding="utf-8"))
    ids = {source.id for source in sources}
    for edge in registry["amendments"]:
        if not {edge["source"], edge["target"]} <= ids or not edge.get("review_status"):
            raise InputError("An amendment relationship has invalid provenance")
    for conflict in registry["conflicts"]:
        if not {anchor["document_id"] for anchor in conflict["anchors"]} <= ids:
            raise InputError("An amendment conflict references an unknown source")
    return digest(path)


def normalize(text: str) -> str:
    text = text.translate(LIGATURES).replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def tool_version(executable: str | None) -> str | None:
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "--version"], capture_output=True, check=True, timeout=20
        )
    except (subprocess.SubprocessError, OSError):
        return None
    lines = result.stdout.decode("utf-8", errors="replace").splitlines()
    return lines[0].strip() if lines else None


@dataclass(frozen=True)
class LocalTools:
    converter: str | None
    converter_version: str | None
    ocr: str | None
    ocr_version: str | None

    @classmethod
    def discover(cls) -> LocalTools:
        converter = (
            shutil.which("soffice.com") or shutil.which("libreoffice") or shutil.which("soffice")
        )
        ocr = shutil.which("tesseract")
        return cls(converter, tool_version(converter), ocr, tool_version(ocr))

    def convert(self, source: Source, raw: Path, output: Path) -> Path:
        if self.converter is None or self.converter_version is None:
            raise InputError(f"{source.id}: LibreOffice is unavailable")
        identity = fingerprint([source.sha256, self.converter_version, CONVERSION_SETTINGS])
        target = output / "converted" / f"{source.id}-{identity[:20]}.pdf"
        if target.is_file():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as directory:
            staging = Path(directory).resolve()
            profile = (staging / "profile").as_uri()
            name = Path(source.filename).stem + ".pdf"
            try:
                subprocess.run(
                    [
                        self.converter,
                        f"-env:UserInstallation={profile}",
                        "--headless",
                        "--nologo",
                        "--nodefault",
                        "--norestore",
                        "--convert-to",
                        "pdf:writer_pdf_Export",
                        "--outdir",
                        str(staging),
                        str((raw / source.filename).resolve()),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=150,
                    env={**os.environ, "LC_ALL": "C.UTF-8", "TZ": "UTC", "SOURCE_DATE_EPOCH": "0"},
                )
                # Stabilize PDF metadata and keep the generated PDF separate from the original.
                with pymupdf.open(staging / name) as document:
                    if document.needs_pass or document.page_count < 1:
                        raise InputError(f"{source.id}: invalid converted PDF")
                    document.set_metadata({})
                    # LibreOffice assigns a random trailer ID even for identical page content.
                    pdf_id = identity[:32]
                    document.xref_set_key(-1, "ID", f"[<{pdf_id}><{pdf_id}>]")
                    document.save(staging / "clean.pdf", garbage=4, no_new_id=True)
                (staging / "clean.pdf").replace(target)
            except (subprocess.SubprocessError, OSError, pymupdf.FileDataError) as exc:
                raise InputError(f"{source.id}: offline DOCX conversion failed") from exc
        return target

    def render_ocr(self, page: pymupdf.Page) -> str:
        if self.ocr is None or self.ocr_version is None:
            raise InputError("Tesseract is unavailable")
        pixels = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY, alpha=False)
        try:
            result = subprocess.run(
                [self.ocr, "stdin", "stdout", "--dpi", str(OCR_DPI), "-l", "eng", "--psm", "3"],
                input=pixels.tobytes("pnm"),
                capture_output=True,
                timeout=90,
                check=True,
                env={**os.environ, "OMP_THREAD_LIMIT": "2"},
            )
        except (subprocess.SubprocessError, OSError) as exc:
            raise InputError("Rendered-page OCR failed") from exc
        return result.stdout.decode("utf-8", errors="replace")


@dataclass(frozen=True)
class Segment:
    text: str
    content_type: ContentType
    regulatory_status: RegulatoryStatus
    bbox: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class Page:
    source: Source
    number: int
    printed_label: str | None
    basis: Literal["physical_pdf", "converted_pdf"]
    original_text: str
    text_source: str
    qa_status: str
    segments: list[Segment]
    layout: dict
    report: dict


def classify_pdf_line(
    source: Source, text: str, size: float, body_size: float
) -> tuple[ContentType, RegulatoryStatus]:
    if source.id == "doc_16" or source.document_type == "revision_marked_chapter":
        return "revision_marked", "non_operative"
    if source.id in {"doc_13", "doc_14"} and (
        size <= body_size - 0.7
        or re.search(r"^\s*\d+[.)]?\s*(?:substituted|inserted|omitted|prior to)\b", text, re.I)
    ):
        return "footnote_history", "non_operative"
    if source.document_type == "faq":
        return "faq", "candidate"
    if source.document_type == "corrigendum":
        return "amendment_note", "candidate"
    return "operative_body", "candidate"


def pdf_segments(page: pymupdf.Page, source: Source) -> tuple[list[Segment], dict]:
    layout = page.get_text(
        "dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES, sort=True
    )
    lines = [line for block in layout["blocks"] for line in block.get("lines", [])]
    measures = []
    for line in lines:
        spans = line["spans"]
        text = "".join(span["text"] for span in spans)
        if not text.strip():
            continue
        size = round(max(span["size"] for span in spans), 1)
        measures.append((tuple(line["bbox"]), text, size))
    sizes = Counter(size for _, _, size in measures)
    body_size = sorted(sizes.elements(), reverse=True)[len(measures) // 4] if measures else 0
    segments: list[Segment] = []
    table_bounds: list[pymupdf.Rect] = []
    # Restrict ruled-table reconstruction to reviewed-layout candidates.
    if source.id != "doc_16" and page.number + 1 in source.priority_review_pages:
        for table in page.find_tables(strategy="lines_strict").tables:
            rows = [[normalize(cell or "") for cell in row] for row in table.extract()]
            if len(rows) < 2 or max(map(len, rows), default=0) < 2:
                continue
            bbox = pymupdf.Rect(table.bbox)
            table_bounds.append(bbox)
            status = "review_required" if source.id in {"doc_13", "doc_14"} else "candidate"
            segments.append(
                Segment("\n".join(" | ".join(row) for row in rows), "table", status, tuple(bbox))
            )
    for bbox, text, size in measures:
        box = pymupdf.Rect(bbox)
        if any((box & table).get_area() >= box.get_area() * 0.75 > 0 for table in table_bounds):
            continue
        kind, status = classify_pdf_line(source, text, size, body_size)
        segments.append(Segment(text, kind, status, bbox))
    segments.sort(
        key=lambda segment: (segment.bbox[1], segment.bbox[0]) if segment.bbox else (0, 0)
    )
    return segments, {
        "width": page.rect.width,
        "height": page.rect.height,
        "rotation": page.rotation,
        "lines": len(measures),
        "ruled_tables": len(table_bounds),
        "line_boxes": [{"bbox": bounds, "font_size": size} for bounds, _, size in measures],
    }


def extract_pages(
    source: Source,
    path: Path,
    tools: LocalTools,
    checklist: dict[tuple[str, int], dict[str, str]],
    ocr_mode: str,
) -> list[Page]:
    basis = "physical_pdf" if Path(source.filename).suffix.lower() == ".pdf" else "converted_pdf"
    if not path.is_file():
        raise InputError(f"{source.id}: missing or corrupt PDF")
    try:
        document = pymupdf.open(path)
    except (OSError, pymupdf.FileNotFoundError, pymupdf.FileDataError) as exc:
        raise InputError(f"{source.id}: missing or corrupt PDF") from exc
    with document:
        if document.needs_pass:
            raise InputError(f"{source.id}: encrypted PDF requires a password")
        if document.page_count < 1 or (
            source.page_count is not None and document.page_count != source.page_count
        ):
            raise InputError(f"{source.id}: PDF page count differs from the manifest")
        pages = []
        for pdf_page in document:
            page_number = pdf_page.number + 1
            key = source.id, page_number
            original = pdf_page.get_text("text", sort=True)
            segments, layout = pdf_segments(pdf_page, source)
            label = pdf_page.get_label() or None if document.get_page_labels() else None
            hint = checklist.get(key, {})
            text_source = (
                "pdf_text_layer" if basis == "physical_pdf" else "converted_pdf_text_layer"
            )
            status = hint.get("status", "extracted_pending_human")
            report = {
                "document_id": source.id,
                "page": page_number,
                "page_basis": basis,
                "checklist_issue": hint.get("issue"),
                "ocr_status": "not_run",
                "normalized_similarity": None,
                "visible_negative_detected": None,
            }
            ocr_text = ""
            if ocr_mode == "all" or (ocr_mode == "review" and (hint or key in OCR_OVERRIDES)):
                try:
                    ocr_text = tools.render_ocr(pdf_page)
                    report["ocr_status"] = "compared"
                    report["normalized_similarity"] = round(
                        SequenceMatcher(
                            None, normalize(original).split(), normalize(ocr_text).split()
                        ).ratio(),
                        4,
                    )
                except InputError as exc:
                    report["ocr_status"] = "unavailable" if not tools.ocr_version else "failed"
                    report["ocr_error"] = str(exc)
            if key in OCR_OVERRIDES:
                visible_negative = bool(
                    re.search(r"wouldn[’' ]?t\s+require", normalize(ocr_text), re.I)
                )
                if key == ("doc_03", 3):
                    report["visible_negative_detected"] = visible_negative
                if ocr_text.strip() and (page_number != 3 or visible_negative):
                    segments = [Segment(ocr_text, "operative_body", "review_required")]
                    text_source, status = "rendered_page_ocr", "ocr_override_pending_human"
                else:
                    segments = []
                    text_source, status = "quarantined", "misleading_text_layer_quarantined"
            if source.id == "doc_16":
                status = "revision_review_pending_human"
                if page_number in {123, 151}:
                    segments = []
                    status = "low_text_page" if page_number == 123 else "diagram_pending_review"
            report.update(
                text_source=text_source,
                qa_status=status,
                extracted_chars=len(original),
                included_segments=len(segments),
                ruled_tables=layout["ruled_tables"],
            )
            pages.append(
                Page(
                    source,
                    page_number,
                    label,
                    basis,
                    original,
                    text_source,
                    status,
                    segments,
                    layout,
                    report,
                )
            )
        return pages


def extraction_identity(tools: LocalTools, ocr_mode: str) -> dict:
    return {
        "version": EXTRACTION_VERSION,
        "pymupdf": version("pymupdf"),
        "converter": tools.converter_version,
        "conversion_settings": CONVERSION_SETTINGS,
        "ocr": tools.ocr_version,
        "ocr_mode": ocr_mode,
        "ocr_dpi": OCR_DPI,
    }
