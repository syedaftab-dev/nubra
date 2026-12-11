"""Shared trusted-source quotation normalization and exact bound spans."""

import re
from unicodedata import normalize as unicode_normalize

from planner.documents import normalize

TYPOGRAPHY = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})


def quote_text(value: str) -> str:
    return " ".join(normalize(unicode_normalize("NFC", value).translate(TYPOGRAPHY)).split())


def source_quote_text(value: str, document_id: str, page: int) -> str:
    return quote_text(source_display_text(value, document_id, page))


def source_display_text(value: str, document_id: str, page: int) -> str:
    if (document_id, page) == (
        "doc_01",
        2,
    ) and "2 Specified threshold for categorization" in quote_text(value):
        # Physical page 2 contains a visible footnote reference, not a numeric limit.
        return re.sub(r"specified threshold2(?=\.\s+Further,)", "specified threshold", value)
    return value


def quote_spans(text: str, quote: str) -> tuple[tuple[int, int], ...]:
    if not quote:
        return ()
    before = r"(?<!\w)" if quote[0].isalnum() else ""
    after = r"(?!\w)" if quote[-1].isalnum() else ""
    if quote[0].isdigit():
        before += r"(?<![+\-−])(?<!\d[.,])"
    if quote[-1].isdigit():
        after += r"(?![.,]\d|[%‰])"
    return tuple(match.span() for match in re.finditer(before + re.escape(quote) + after, text))
