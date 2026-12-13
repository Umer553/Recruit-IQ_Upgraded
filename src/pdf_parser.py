"""
pdf_parser.py
Text extraction for resumes: PDF (layout-aware), DOCX, images (optional OCR)
and plain text. Every parser returns a ParsedDocument and keeps line breaks,
because section detection and job splitting downstream depend on them.

Layout handling
---------------
PDF pages are read word by word with pdfplumber and grouped into rows. A page
is only split into columns when a real vertical gutter exists: an empty x-band
that almost no row crosses, with substantial, left-aligned text on both sides.
A narrow column made mostly of dates (a "timeline" layout) is *not* split, so
dates stay on the same line as the job they belong to. Without a gutter each
row is read left to right, which keeps right-aligned dates next to job titles.

OCR is optional. Tesseract and Poppler are found through environment
variables or PATH (see resolve_tesseract_cmd / resolve_poppler_path); nothing
is hardcoded. If OCR is unavailable or produces worse text, the text layer is
kept.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

log = logging.getLogger(__name__)


# ---------------------------------------------------------
# ParsedDocument - structured output with confidence
# ---------------------------------------------------------
@dataclass
class ParsedDocument:
    text: str
    extraction_method: str   # "pdfplumber" | "ocr" | "docx" | "image_ocr" | "text" | "*_unavailable"
    confidence: float        # 0.0 - 1.0 (used by ranker for flagging)
    page_count: int
    layouts: list[str] = field(default_factory=list)   # per page: "single" | "columns" | "empty"
    warnings: list[str] = field(default_factory=list)
    title_lines: list[str] = field(default_factory=list)  # largest-font lines on page 1 (name hints)


# =========================================================
# 0) EXTERNAL TOOL RESOLUTION (no hardcoded OS paths)
# =========================================================
def resolve_tesseract_cmd() -> str | None:
    """Tesseract binary from $RECRUITIQ_TESSERACT_CMD / $TESSERACT_CMD, else PATH."""
    for var in ("RECRUITIQ_TESSERACT_CMD", "TESSERACT_CMD"):
        value = os.environ.get(var)
        if value and Path(value).exists():
            return value
    return shutil.which("tesseract")


def resolve_poppler_path() -> str | None:
    """Poppler bin dir from $RECRUITIQ_POPPLER_PATH / $POPPLER_PATH. None means 'use PATH'."""
    for var in ("RECRUITIQ_POPPLER_PATH", "POPPLER_PATH"):
        value = os.environ.get(var)
        if value and Path(value).is_dir():
            return value
    return None


def ocr_available() -> bool:
    """True when pytesseract is importable and a tesseract binary was found."""
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return resolve_tesseract_cmd() is not None


def pdf_ocr_available() -> bool:
    """OCR of PDFs additionally needs pdf2image + Poppler's pdftoppm."""
    if not ocr_available():
        return False
    try:
        import pdf2image  # noqa: F401
    except ImportError:
        return False
    return bool(resolve_poppler_path() or shutil.which("pdftoppm"))


def _tesseract():
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = resolve_tesseract_cmd()
    return pytesseract


# =========================================================
# 1) LAYOUT-AWARE EXTRACTION (pdfplumber)
# =========================================================
_DATE_LIKE = re.compile(
    r"^(?:[A-Za-z]{3,9}\.?\s*['’`]?\s*\d{2,4}|\d{1,2}/\d{2,4}|(?:19|20)\d{2})"
    r"(?:\s*(?:-|–|—|to|until)\s*"
    r"(?:[A-Za-z]{3,9}\.?\s*['’`]?\s*\d{2,4}|\d{1,2}/\d{2,4}|(?:19|20)\d{2}|present|current|now|date))?$",
    re.IGNORECASE,
)

MIN_GUTTER = 10.0          # points of empty space needed between columns
MAX_CROSSING_SHARE = 0.12  # rows allowed to span the gutter (headers, name line)
MIN_SIDE_ROW_SHARE = 0.25  # each column must have text on at least this share of rows
MIN_SIDE_ROWS = 4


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


def _find_gutter(rows: list[dict], page_width: float) -> float | None:
    """Return the x position of a real column gutter, or None."""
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

    # contiguous runs of candidate x positions -> pick the widest, least-crossed run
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


def _side_segments(rows: list[dict], gx: float) -> tuple[list[list[dict]], list[list[dict]]]:
    left, right = [], []
    for r in rows:
        lw = [w for w in r["words"] if w["x1"] <= gx]
        rw = [w for w in r["words"] if w["x0"] >= gx]
        if lw and len(lw) + len(rw) == len(r["words"]):
            left.append(lw)
        if rw and len(lw) + len(rw) == len(r["words"]):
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
    # the right column must be left-aligned (a real column start, not right-aligned dates)
    starts = [seg[0]["x0"] for seg in right]
    anchor = median(starts)
    aligned = sum(1 for s in starts if abs(s - anchor) <= 4.0) / len(starts)
    return aligned >= 0.6


def _emit_rows(rows: list[dict]) -> list[str]:
    """Rows to lines, inserting a blank line where the vertical gap is large."""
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
    if top <= median(sizes) + 1:      # no distinctly larger text on the page
        return []
    out = []
    for r in rows:
        big = [w for w in r["words"] if w.get("size", 0) >= top - 0.5]
        if big:
            out.append(_row_text(big))
    return out[:3]


def _page_lines(page) -> tuple[list[str], str]:
    lines, layout, _ = _page_lines_and_titles(page)
    return lines, layout


def _page_lines_and_titles(page) -> tuple[list[str], str, list[str]]:
    words = page.extract_words(x_tolerance=2, y_tolerance=3, keep_blank_chars=False,
                               extra_attrs=["size"])
    if not words:
        return [], "empty", []
    rows = _group_rows(words)
    titles = _title_lines(rows)
    gx = _find_gutter(rows, float(page.width))
    if gx is None:
        return _emit_rows(rows), "single", titles

    # Split into vertical bands at rows that span the gutter (e.g. a header).
    lines: list[str] = []
    band: list[dict] = []

    def flush():
        if not band:
            return
        left = [{**r, "words": [w for w in r["words"] if w["x1"] <= gx]} for r in band]
        right = [{**r, "words": [w for w in r["words"] if w["x0"] >= gx]} for r in band]
        left = [r for r in left if r["words"]]
        right = [r for r in right if r["words"]]
        if left:
            lines.extend(_emit_rows(left))
        if left and right:
            lines.append("")
        if right:
            lines.extend(_emit_rows(right))
        band.clear()

    for r in rows:
        spans = any(w["x0"] < gx < w["x1"] for w in r["words"])
        if spans:
            flush()
            lines.append(_row_text(r["words"]))
        else:
            band.append(r)
    flush()
    return lines, "columns", titles


def extract_pages_pdfplumber(pdf_path) -> tuple[list[str], list[str], list[str]]:
    """Returns (page_texts, page_layouts, title_lines_of_page_1)."""
    import pdfplumber

    texts, layouts, titles = [], [], []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for i, page in enumerate(pdf.pages):
            lines, layout, page_titles = _page_lines_and_titles(page)
            texts.append("\n".join(lines))
            layouts.append(layout)
            if i == 0:
                titles = page_titles
    return texts, layouts, titles


def extract_text_pdfplumber(pdf_path) -> str:
    """Layout-aware text for a PDF (empty string if the file can't be read)."""
    try:
        texts, _, _ = extract_pages_pdfplumber(pdf_path)
    except Exception as e:  # corrupt or encrypted PDF
        log.warning("pdfplumber could not read %s: %s", Path(pdf_path).name, e)
        return ""
    return "\n\n".join(t for t in texts if t)


# =========================================================
# 2) OCR (optional)
# =========================================================
def extract_text_ocr(pdf_path) -> str:
    """OCR every page. Returns '' when OCR tools are not installed."""
    if not pdf_ocr_available():
        return ""
    from pdf2image import convert_from_path

    pytesseract = _tesseract()
    text_parts = []
    try:
        images = convert_from_path(str(pdf_path), dpi=300, poppler_path=resolve_poppler_path())
        for img in images:
            # PSM 3 = automatic page segmentation (handles multi-column scans)
            text_parts.append(pytesseract.image_to_string(img, lang="eng", config="--oem 3 --psm 3"))
    except Exception as e:
        log.warning("OCR failed for %s: %s", Path(pdf_path).name, e)
    return "\n".join(text_parts)


def _two_digit_year(yy: int) -> int:
    from datetime import date

    pivot = date.today().year % 100 + 1
    return 2000 + yy if yy <= pivot else 1900 + yy


OCR_CORRECTIONS = [
    (r"\b([A-Za-z]{3,9})\s?['’`](\d{2})\b", lambda m: f"{m.group(1)} {_two_digit_year(int(m.group(2)))}"),
    (r"\b(\d{4})\s*[-–]\s*[Pp]re[sc]ent", r"\1 - Present"),
    (r"\bCun?ent\b", "Current"),
    (r"\bPiesent\b", "Present"),
    (r"\bTill [Dd]ate\b", "Present"),
    (r"\b([12])\s(\d{3})\b", r"\1\2"),          # "2 023" -> "2023"
    (r"\brn\b", "m"),
    (r"\bI{2,}\b", ""),
]


def clean_ocr_noise(text: str) -> str:
    for pattern, replacement in OCR_CORRECTIONS:
        text = re.sub(pattern, replacement, text)
    return text


# =========================================================
# 3) QUALITY / CONFIDENCE
# =========================================================
def assess_text_quality(text: str) -> tuple[bool, float]:
    """
    Returns (is_broken, confidence 0-1).

    'Broken' means the text layer is missing or garbled (too few words, mostly
    single characters, unmapped glyphs, or low alphanumeric density). Bullets
    and separators such as • and | are normal in resumes and are not penalised
    as breakage.
    """
    if not text or not text.strip():
        return True, 0.0
    words = text.split()
    if len(words) < 30:
        return True, 0.1

    single = sum(1 for w in words if len(w) == 1 and w.isalnum()) / len(words)
    # unmapped glyphs as a share of all characters: a few (cid:N) bullets are
    # normal, a page that is mostly (cid:N) is not
    glyphs = re.sub(r"\s", "", re.sub(r"\(cid:\d+\)", "\x00", text))
    cid = (glyphs.count("\x00") + glyphs.count("�")) / max(len(glyphs), 1)
    stripped = glyphs.replace("\x00", "")
    alnum = sum(c.isalnum() for c in stripped) / max(len(stripped), 1)

    penalty = single * 0.5 + cid * 0.8 + max(0.0, 0.75 - alnum) * 1.0
    confidence = round(max(0.0, min(1.0, 1.0 - penalty)), 2)
    is_broken = single > 0.3 or cid > 0.05 or alnum < 0.55
    return is_broken, confidence


# =========================================================
# 4) TEXT CLEANER - keeps line structure
# =========================================================
def clean_text(text: str) -> str:
    """
    Normalise whitespace while keeping one line per visual line.
    Runs of blank lines collapse to a single blank line. Nothing is merged,
    reordered or de-duplicated, so downstream section detection still works.
    """
    text = re.sub(r"\(cid:\d+\)", "•", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    out: list[str] = []
    for raw in text.split("\n"):
        line = re.sub(r"[ \t\f\v]+", " ", raw).strip()
        if line:
            out.append(line)
        elif out and out[-1] != "":
            out.append("")
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


# =========================================================
# 5) PDF ENTRY POINT
# =========================================================
def extract_text_from_pdf(pdf_path) -> ParsedDocument:
    """Text layer first; OCR only if the text layer is missing or garbled."""
    warnings: list[str] = []
    try:
        texts, layouts, titles = extract_pages_pdfplumber(pdf_path)
        text = "\n\n".join(t for t in texts if t)
    except Exception as e:
        texts, layouts, titles, text = [], [], [], ""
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
            warnings.append(
                "text layer missing or garbled and OCR is not available "
                "(install the [ocr] extra plus Tesseract and Poppler)"
            )

    return ParsedDocument(
        text=clean_text(text),
        extraction_method=method,
        confidence=confidence,
        page_count=len(layouts),
        layouts=layouts,
        warnings=warnings,
        title_lines=titles if method == "pdfplumber" else [],
    )


# =========================================================
# 6) WORD DOCUMENT PARSER (.docx) - body order preserved
# =========================================================
def extract_text_from_docx(docx_path) -> ParsedDocument:
    """
    Paragraphs and tables in document order (resume templates often use
    tables for layout). Merged cells are read once. Headers and footers
    follow the body. python-docx has no page count; page_count is 1.
    """
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(docx_path))
    parts: list[str] = []

    def walk(container):
        body = container.element.body if hasattr(container, "element") else container._element
        for child in body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                parts.append(Paragraph(child, container).text)
            elif tag == "tbl":
                table = Table(child, container)
                seen = set()
                for row in table.rows:
                    for cell in row.cells:
                        if id(cell._tc) in seen:
                            continue
                        seen.add(id(cell._tc))
                        parts.extend(p.text for p in cell.paragraphs)
                    parts.append("")

    walk(doc)
    for section in doc.sections:
        for hf in (section.header, section.footer):
            try:
                if not hf.is_linked_to_previous:
                    parts.extend(p.text for p in hf.paragraphs)
            except Exception:
                pass

    text = clean_text("\n".join(parts))
    _, confidence = assess_text_quality(text)
    return ParsedDocument(text=text, extraction_method="docx", confidence=confidence,
                          page_count=1, layouts=["single"])


# =========================================================
# 7) IMAGE PARSER (optional OCR)
# =========================================================
def extract_text_from_image(image_path) -> ParsedDocument:
    if not ocr_available():
        return ParsedDocument(
            text="", extraction_method="image_ocr_unavailable", confidence=0.0, page_count=1,
            layouts=["empty"],
            warnings=["image resumes need OCR: install the [ocr] extra and Tesseract"],
        )
    from PIL import Image, ImageFilter

    img = Image.open(str(image_path))
    if img.mode != "L":
        img = img.convert("L")
    w, h = img.size
    if w < 1200:
        scale = 1200 / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    img = img.filter(ImageFilter.SHARPEN)

    raw_text = _tesseract().image_to_string(img, lang="eng", config="--oem 3 --psm 3")
    text = clean_text(clean_ocr_noise(raw_text))
    _, confidence = assess_text_quality(text)
    return ParsedDocument(text=text, extraction_method="image_ocr", confidence=confidence,
                          page_count=1, layouts=["single"])


# =========================================================
# 8) PLAIN TEXT
# =========================================================
def extract_text_from_txt(path) -> ParsedDocument:
    raw = Path(path).read_bytes()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1252", errors="replace")
    text = clean_text(content)
    _, confidence = assess_text_quality(text)
    return ParsedDocument(text=text, extraction_method="text", confidence=confidence,
                          page_count=1, layouts=["single"])


# =========================================================
# 9) UNIVERSAL ROUTER - dispatches by file extension
# =========================================================
_EXTENSION_MAP = {
    ".pdf": extract_text_from_pdf,
    ".docx": extract_text_from_docx,
    ".txt": extract_text_from_txt,
    ".md": extract_text_from_txt,
    ".jpg": extract_text_from_image,
    ".jpeg": extract_text_from_image,
    ".png": extract_text_from_image,
    ".bmp": extract_text_from_image,
    ".tiff": extract_text_from_image,
    ".tif": extract_text_from_image,
    ".webp": extract_text_from_image,
}

SUPPORTED_EXTENSIONS = set(_EXTENSION_MAP.keys())


def extract_text(file_path) -> ParsedDocument:
    """Universal entry point. Raises ValueError for unsupported file types."""
    ext = Path(file_path).suffix.lower()
    parser = _EXTENSION_MAP.get(ext)
    if parser is None:
        raise ValueError(
            f"Unsupported file format '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )
    return parser(file_path)
