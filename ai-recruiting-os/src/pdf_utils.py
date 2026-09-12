"""
Shared PDF text extraction.

Day 1's baseline (see docs/day1_scope.md) confirmed that naive
`pdftotext` extraction silently drops body text on two-column /
Canva-style resumes (08_ali_raza_canva.pdf). To make sure that failure
mode can't quietly reappear anywhere in the pipeline, every PDF read in
this project — JDs in Day 2 Session 1, resumes from Session 2 onward —
goes through this one layout-aware extractor instead of each module
calling pdftotext/pdfplumber on its own.

Day 4 / Session 3 update: the Day 1-3 fix (word x/y-position sorting)
stopped text from being silently DROPPED, but it still banded words into
lines purely by vertical position, with no awareness of column
boundaries. On a genuine two-column layout (sidebar + main body sharing
the same vertical range), that merges words from both columns into the
same "line" whenever they happen to sit at the same height — which is
exactly what was corrupting 08_ali_raza_canva.pdf downstream in
resume_parser.py (see docs/day4_failure_analysis.md): the name line
merged with the next column's header ("Ali Raza EXPERIENCE"), and
CONTACT/SKILLS sidebar lines interleaved mid-paragraph into the main
column, which meant resume_parser.py could never find a header sitting
alone on its own line.

The fix: before line-banding, check whether the page has a genuine
column gutter — a vertical strip with no word content, wide enough and
tall enough (spanning most of the page height on both sides) to indicate
two real columns rather than just normal paragraph margins. If so,
extract each column's words independently (in reading order: left column
in full, then right column in full) instead of interleaving by row. If
no such gutter is found, behavior is unchanged from Day 1-3 — this is
additive, not a rewrite of the single-column path, so the 7 other CVs and
the JD (all single-column) are unaffected.
"""
from __future__ import annotations

from pathlib import Path

import pdfplumber

# A candidate gutter must be at least this wide (points) to count as a
# real column boundary rather than incidental word spacing.
_MIN_GUTTER_WIDTH = 15.0
# The gutter's midpoint must fall within this central band of the page
# width — a gap near either edge is just a margin, not a column split.
_GUTTER_SEARCH_MIN_FRAC = 0.15
_GUTTER_SEARCH_MAX_FRAC = 0.85
# Each side of the gutter must have words spanning at least this fraction
# of the page's vertical content range, or it isn't a real parallel
# column (e.g. a single indented pull-quote wouldn't qualify).
_MIN_COLUMN_VERTICAL_COVERAGE = 0.4


def _find_column_gutter(words: list[dict], page_width: float) -> float | None:
    """
    Returns the x-coordinate of a genuine column gutter's midpoint, or
    None if this page looks single-column.
    """
    if not words:
        return None

    intervals = sorted((w["x0"], w["x1"]) for w in words)
    merged: list[list[float]] = []
    for x0, x1 in intervals:
        if merged and x0 <= merged[-1][1] + 2.0:
            merged[-1][1] = max(merged[-1][1], x1)
        else:
            merged.append([x0, x1])

    candidates: list[tuple[float, float]] = []
    for (_, gap_start), (gap_end, _) in zip(merged, merged[1:]):
        gap_width = gap_end - gap_start
        mid = (gap_start + gap_end) / 2
        if gap_width < _MIN_GUTTER_WIDTH:
            continue
        if not (_GUTTER_SEARCH_MIN_FRAC * page_width <= mid <= _GUTTER_SEARCH_MAX_FRAC * page_width):
            continue
        candidates.append((gap_width, mid))
    if not candidates:
        return None

    # Widest qualifying gap wins if there happen to be several.
    candidates.sort(reverse=True)
    _, split_x = candidates[0]

    left_words = [w for w in words if w["x1"] <= split_x]
    right_words = [w for w in words if w["x0"] >= split_x]
    if not left_words or not right_words:
        return None

    all_tops = [w["top"] for w in words]
    all_bottoms = [w["bottom"] for w in words]
    page_content_height = max(all_bottoms) - min(all_tops)
    if page_content_height <= 0:
        return None

    def _vertical_coverage(ws: list[dict]) -> float:
        span = max(w["bottom"] for w in ws) - min(w["top"] for w in ws)
        return span / page_content_height

    if _vertical_coverage(left_words) < _MIN_COLUMN_VERTICAL_COVERAGE:
        return None
    if _vertical_coverage(right_words) < _MIN_COLUMN_VERTICAL_COVERAGE:
        return None

    return split_x


def _words_to_lines(words: list[dict]) -> list[str]:
    """Bands a flat word list into lines by vertical position, then sorts each line left-to-right."""
    if not words:
        return []
    words_sorted = sorted(words, key=lambda w: (round(w["top"], 1), w["x0"]))

    lines: list[list[dict]] = []
    current_line: list[dict] = []
    current_top: float | None = None
    for w in words_sorted:
        top = round(w["top"], 1)
        if current_top is None or abs(top - current_top) <= 2.0:
            current_line.append(w)
            current_top = top if current_top is None else current_top
        else:
            lines.append(current_line)
            current_line = [w]
            current_top = top
    if current_line:
        lines.append(current_line)

    return [
        " ".join(w["text"] for w in sorted(line, key=lambda w: w["x0"]))
        for line in lines
    ]


def extract_text_from_pdf(path: str | Path) -> str:
    """
    Extract text from a PDF using word x/y-position sorting, so multi-column
    layouts (sidebars, two-column resumes) don't get their text order
    scrambled or silently dropped the way default pdftotext does.

    If a page has a genuine column gutter, each column is extracted
    independently (left column fully, then right column fully) instead of
    being banded into rows together — otherwise sidebar and main-column
    text at the same height get merged into one interleaved line. Pages
    without a detected gutter behave exactly as before (single reading
    order by row).

    Raises FileNotFoundError if the path doesn't exist, and ValueError if
    the PDF has no extractable text at all (e.g. a scanned image-only PDF —
    explicitly out of scope per docs/day1_scope.md).
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    pages_text: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
            if not words:
                continue

            split_x = _find_column_gutter(words, page.width)
            if split_x is None:
                pages_text.extend(_words_to_lines(words))
            else:
                left_words = [w for w in words if w["x1"] <= split_x]
                right_words = [w for w in words if w["x0"] >= split_x]
                pages_text.extend(_words_to_lines(left_words))
                pages_text.extend(_words_to_lines(right_words))

    text = "\n".join(pages_text).strip()
    if not text:
        raise ValueError(
            f"No extractable text in {path}. Scanned/image-only PDFs are out of scope "
            "per docs/day1_scope.md (no OCR in v1)."
        )
    return text
