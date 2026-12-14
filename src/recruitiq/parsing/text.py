"""Text cleaning, quality scoring, OCR clean-up and plain-text resumes."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from recruitiq.parsing.document import ParsedDocument


def clean_text(text: str) -> str:
    """
    Normalise whitespace while keeping one line per visual line. Runs of blank
    lines collapse to one blank line. Nothing is merged, reordered or
    de-duplicated, so section detection and job splitting still work.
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


def assess_text_quality(text: str) -> tuple[bool, float]:
    """
    (is_broken, confidence 0-1). Broken means the text layer is missing or
    garbled: too few words, mostly single characters, many unmapped glyphs, or
    low alphanumeric density. Bullets and separators are normal and not
    penalised.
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


def two_digit_year(yy: int, today: date | None = None) -> int:
    """'22 -> 2022, '98 -> 1998 (pivot: current two-digit year + 1)."""
    pivot = (today or date.today()).year % 100 + 1
    return 2000 + yy if yy <= pivot else 1900 + yy


OCR_CORRECTIONS = [
    (r"\b([A-Za-z]{3,9})\s?['’`](\d{2})\b", lambda m: f"{m.group(1)} {two_digit_year(int(m.group(2)))}"),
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
