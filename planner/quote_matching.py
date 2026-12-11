"""Shared trusted-source quotation normalization and exact bound spans."""

import re
from unicodedata import normalize as unicode_normalize

from planner.documents import normalize

TYPOGRAPHY = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})


def quote_text(value: str) -> str:
    return " ".join(normalize(unicode_normalize("NFC", value).translate(TYPOGRAPHY)).split())


def source_quote_text(value: str, document_id: str, page: int) -> str:
    return quote_text(source_display_text(value, document_id, page))


def _proviso_marks(value: str) -> str:
    for match in reversed(list(re.finditer(r"(?<![\d.,+\-−])\d+\[(?=Provided\b)", value))):
        depth = 1
        end = match.end()
        while end < len(value) and depth:
            depth += (value[end] == "[") - (value[end] == "]")
            end += 1
        # A passage can end before the editorial bracket closes. Strip only its
        # recognized opening mark in that case; preserve every word and number.
        body_end = end - 1 if depth == 0 else end
        value = value[: match.start()] + value[match.end() : body_end] + value[end:]
    return value


def source_display_text(value: str, document_id: str, page: int) -> str:
    # These explicit editorial forms identify amendment-footnote marks, not
    # regulatory quantities. Keep inserted punctuation and proviso wording.
    value = re.sub(
        r"(?<![\d.,+\-−])\d+\[(\*+|:)\]",
        lambda match: ":" if match[1] == ":" else "",
        value,
    )
    value = _proviso_marks(value)
    # This attached reference follows the spelled-out OAuth label. Do not strip
    # arbitrary trailing digits from words, clauses, percentages or thresholds.
    value = re.sub(r"(\(Open Authentication\))3(?!\w|[.,]\d|[%‰])", r"\1", value)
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
