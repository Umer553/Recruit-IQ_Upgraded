"""
Layout-aware PDF text extraction.

Pages are read word by word (pdfplumber) and grouped into visual rows. A page
is split into columns only when a real vertical gutter exists: an empty x-band
that almost no row crosses, with substantial, left-aligned text on both sides.
A narrow column made mostly of dates (a "timeline" layout) is not split, so
dates stay on the same line as their job. Without a gutter each row is read
left to right, which keeps right-aligned dates next to job titles.

OCR is a fallback only for pages without a usable text layer, and its output
never replaces a better text layer.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from statistics import median

from recruitiq.config import pdf_ocr_available, resolve_poppler_path, resolve_tesseract_cmd
from recruitiq.parsing.document import ParsedDocument
from recruitiq.parsing.text import assess_text_quality, clean_ocr_noise, clean_text

log = logging.getLogger(__name__)

_DATE_TOKEN = (r"(?:(?:19|20)\d{2}[-/.](?:0[1-9]|1[0-2])|[A-Za-z]{3,9}\.?\s*['’`]?\s*\d{2,4}"
               r"|\d{1,2}[/.]\d{2,4}|(?:19|20)\d{2})")
_DATE_LIKE = re.compile(
    rf"^{_DATE_TOKEN}(?:\s*(?:-|–|—|to|until)\s*(?:{_DATE_TOKEN}|present|current|now|date))?$",
    re.IGNORECASE,
)

MIN_GUTTER = 10.0          # points of empty space between columns
MAX_CROSSING_SHARE = 0.12  # rows allowed to span the gutter (name line, contact line)
MIN_SIDE_ROW_SHARE = 0.15  # each column needs text on at least this share of rows
MIN_SIDE_ROWS = 4


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------
def _group_rows(words: list[dict], y_tol: float = 3.0) -> list[dict]:
    """Group words into visual rows by baseline (bottom), each sorted left to right."""
    rows: list[dict] = []
    for w in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        if rows and abs(w["bottom"] - rows[-1]["bottom"]) <= y_tol:
            rows[-1]["words"].append(w)
        else:
            rows.append({"bottom": w["bottom"], "top": w["top"], "words": [w]})
    for r in rows:
        r["words"].sort(key=lambda w: w["x0"])
        r["top"] = min(w["top"] for w in r["words"])
    return rows


def _row_text(words: list[dict]) -> str:
    return " ".join(w["text"] for w in words)


# ---------------------------------------------------------------------------
# Column detection
# ---------------------------------------------------------------------------
def _find_gutter(rows: list[dict], page_width: float) -> float | None:
    """x position of a real column gutter, or None."""
    n = len(rows)
    if n < 2 * MIN_SIDE_ROWS:
        return None
    half = MIN_GUTTER / 2
    max_crossing = max(1, int(n * MAX_CROSSING_SHARE))
    candidates: list[tuple[float, int]] = []
    x = page_width * 0.15
    while x <= page_width * 0.85:
        crossing = 0
        for r in rows:
            if any(w["x0"] - half < x < w["x1"] + half for w in r["words"]):
                crossing += 1
                if crossing > max_crossing:
                    break
        if crossing <= max_crossing:
            candidates.append((x, crossing))
        x += 1.0
    if not candidates:
        return None

    runs: list[list[tuple[float, int]]] = [[candidates[0]]]
    for c in candidates[1:]:
        if c[0] - runs[-1][-1][0] <= 1.01:
            runs[-1].append(c)
        else:
            runs.append([c])

    best = None
    for run in runs:
        # centre the gutter on the widest stretch with the fewest crossing rows
        least = min(c[1] for c in run)
        stretches: list[list[float]] = []
        for x_pos, crossing in run:
            if crossing == least:
                if stretches and x_pos - stretches[-1][-1] <= 1.01:
                    stretches[-1].append(x_pos)
                else:
                    stretches.append([x_pos])
        widest = max(stretches, key=len)
        gx = (widest[0] + widest[-1]) / 2
        if _columns_are_real(rows, gx):
            score = (-least, len(widest))
            if best is None or score > best[0]:
                best = (score, gx)
    return best[1] if best else None


def _spans(row: dict, gx: float) -> bool:
    """A row spans the gutter when any word reaches into the gutter margin
    (the same test used to find the gutter), e.g. a full-width contact line
    whose word gap happens to fall on the gutter."""
    half = MIN_GUTTER / 2
    return any(w["x0"] - half < gx < w["x1"] + half for w in row["words"])


def _side_segments(rows: list[dict], gx: float) -> tuple[list[list[dict]], list[list[dict]]]:
    left, right = [], []
    for r in rows:
        if _spans(r, gx):
            continue
        lw = [w for w in r["words"] if w["x1"] <= gx]
        rw = [w for w in r["words"] if w["x0"] >= gx]
        if lw:
            left.append(lw)
        if rw:
            right.append(rw)
    return left, right


def _columns_are_real(rows: list[dict], gx: float) -> bool:
    n = len(rows)
    left, right = _side_segments(rows, gx)
    for side in (left, right):
        if len(side) < max(MIN_SIDE_ROWS, n * MIN_SIDE_ROW_SHARE):
            return False
        texts = [_row_text(seg) for seg in side]
        # a column made mostly of dates is a timeline, not a column of content
        if sum(1 for t in texts if _DATE_LIKE.match(t.strip())) / len(texts) >= 0.4:
            return False
    # the right column must start at a common x (not right-aligned dates)
    starts = [seg[0]["x0"] for seg in right]
    anchor = median(starts)
    return sum(1 for s in starts if abs(s - anchor) <= 4.0) / len(starts) >= 0.6


# ---------------------------------------------------------------------------
# Page -> lines
# ---------------------------------------------------------------------------
def _emit_rows(rows: list[dict]) -> list[str]:
    """Rows to lines, with a blank line where the vertical gap is large."""
    if not rows:
        return []
    gaps = [b["top"] - a["bottom"] for a, b in zip(rows, rows[1:])]
    typical = median(gaps) if gaps else 0.0
    lines = [_row_text(rows[0]["words"])]
    for gap, row in zip(gaps, rows[1:]):
        if typical > 0 and gap > max(typical * 1.8, typical + 4):
            lines.append("")
        lines.append(_row_text(row["words"]))
    return lines


def _title_lines(rows: list[dict]) -> list[str]:
    """Text set in the page's largest font (usually the candidate's name)."""
    sizes = [w.get("size", 0) for r in rows for w in r["words"]]
    if not sizes:
        return []
    top = max(sizes)
    if top <= median(sizes) + 1:      # nothing distinctly larger on the page
        return []
    out = []
    for r in rows:
        big = [w for w in r["words"] if w.get("size", 0) >= top - 0.5]
        if big:
            out.append(_row_text(big))
    return out[:3]


def page_lines(page) -> tuple[list[str], str, list[str]]:
    """(lines, layout, title_lines) for one pdfplumber page."""
    words = page.extract_words(x_tolerance=2, y_tolerance=3, keep_blank_chars=False,
                               extra_attrs=["size"])
    if not words:
        return [], "empty", []
    rows = _group_rows(words)
    titles = _title_lines(rows)
    gx = _find_gutter(rows, float(page.width))
    if gx is None:
        return _emit_rows(rows), "single", titles

    # vertical bands separated by rows that span the gutter (e.g. a header)
    lines: list[str] = []
    band: list[dict] = []

    def flush():
        if not band:
            return
        left = [{**r, "words": [w for w in r["words"] if w["x1"] <= gx]} for r in band]
        right = [{**r, "words": [w for w in r["words"] if w["x0"] >= gx]} for r in band]
        left = [r for r in left if r["words"]]
        right = [r for r in right if r["words"]]
        lines.extend(_emit_rows(left))
        if left and right:
            lines.append("")
        lines.extend(_emit_rows(right))
        band.clear()

    for r in rows:
        if _spans(r, gx):
            flush()
            lines.append(_row_text(r["words"]))
        else:
            band.append(r)
    flush()
    return lines, "columns", titles


def extract_pages(pdf_path) -> tuple[list[str], list[str], list[str]]:
    """(page_texts, page_layouts, title_lines_of_page_1)."""
    import pdfplumber

    texts, layouts, titles = [], [], []
    # open the file ourselves so the handle is always closed, even when
    # pdfplumber raises (an open handle blocks deleting the file on Windows)
    with open(pdf_path, "rb") as fh, pdfplumber.open(fh) as pdf:
        for i, page in enumerate(pdf.pages):
            lines, layout, page_titles = page_lines(page)
            texts.append("\n".join(lines))
            layouts.append(layout)
            if i == 0:
                titles = page_titles
    return texts, layouts, titles


def extract_text_pdfplumber(pdf_path) -> str:
    """Layout-aware text for a PDF ('' if it can't be read)."""
    try:
        texts, _, _ = extract_pages(pdf_path)
    except Exception as e:  # corrupt or encrypted PDF
        log.warning("pdfplumber could not read %s: %s", Path(pdf_path).name, e)
        return ""
    return "\n\n".join(t for t in texts if t)


# ---------------------------------------------------------------------------
# OCR fallback (optional)
# ---------------------------------------------------------------------------
def extract_text_ocr(pdf_path) -> str:
    """OCR every page; '' when OCR tools are not installed."""
    if not pdf_ocr_available():
        return ""
    import pytesseract
    from pdf2image import convert_from_path

    pytesseract.pytesseract.tesseract_cmd = resolve_tesseract_cmd()
    parts = []
    try:
        images = convert_from_path(str(pdf_path), dpi=300, poppler_path=resolve_poppler_path())
        for img in images:
            # PSM 3 = automatic page segmentation (copes with multi-column scans)
            parts.append(pytesseract.image_to_string(img, lang="eng", config="--oem 3 --psm 3"))
    except Exception as e:
        log.warning("OCR failed for %s: %s", Path(pdf_path).name, e)
    return "\n".join(parts)


def extract_text_from_pdf(pdf_path) -> ParsedDocument:
    """Text layer first; OCR only if the text layer is missing or garbled."""
    warnings: list[str] = []
    try:
        texts, layouts, titles = extract_pages(pdf_path)
        text = "\n\n".join(t for t in texts if t)
    except Exception as e:
        layouts, titles, text = [], [], ""
        warnings.append(f"text layer unreadable: {e}")

    is_broken, confidence = assess_text_quality(text)
    method = "pdfplumber"
    if is_broken:
        if pdf_ocr_available():
            log.info("Text layer looks broken, trying OCR: %s", Path(pdf_path).name)
            ocr_text = clean_ocr_noise(extract_text_ocr(pdf_path))
            ocr_broken, ocr_conf = assess_text_quality(ocr_text)
            if ocr_text.strip() and (not ocr_broken or ocr_conf > confidence):
                text, confidence, method = ocr_text, ocr_conf, "ocr"
            else:
                warnings.append("OCR did not improve the text; kept the text layer")
        else:
            warnings.append("text layer missing or garbled and OCR is not available "
                            "(install the [ocr] extra plus Tesseract and Poppler)")

    return ParsedDocument(
        text=clean_text(text), extraction_method=method, confidence=confidence,
        page_count=len(layouts), layouts=layouts, warnings=warnings,
        title_lines=titles if method == "pdfplumber" else [],
    )
