"""Resume section detection. Headers are recognised only on short, header-shaped lines."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

EXPERIENCE_HEADERS = [
    "experience", "work experience", "professional experience", "employment",
    "employment history", "employment record", "work history", "career history",
    "professional background", "relevant experience", "internship", "internships",
    "experience summary", "professional history", "career", "positions held",
]

STOP_HEADERS = [
    "education", "academic background", "academic qualifications", "qualifications",
    "projects", "personal projects", "skills", "technical skills", "key skills",
    "core competencies", "competencies", "expertise", "tools", "certifications",
    "certificates", "licenses", "licenses and certifications", "training", "courses",
    "summary", "professional summary", "profile", "objective", "career objective",
    "about me", "awards", "honors", "achievements", "accomplishments", "publications",
    "research", "languages", "interests", "hobbies", "references", "volunteering",
    "volunteer experience", "activities", "extracurricular activities", "leadership",
    "memberships", "affiliations", "personal details", "personal information",
    "contact", "declaration", "additional information",
]

_HEADER_STRIP = re.compile(r"^[\s•●▪■►◆\-–—*#]+|[\s:|\-–—]+$")


def header_kind(line: str) -> str | None:
    """'experience', 'other' or None. A sentence that merely mentions
    'experience' or a bullet mentioning 'skills' is never a header."""
    raw = _HEADER_STRIP.sub("", line).strip()
    # wrapped sentence fragments ("leadership.") are not headers: headers don't
    # start lowercase or end with sentence punctuation
    if not raw or raw[0].islower() or raw.endswith((".", ",", ";")):
        return None
    clean = raw.lower().replace("&", "and")
    if len(clean) > 40 or len(clean.split()) > 4 or re.search(r"\d", clean):
        return None
    best_exp = max(fuzz.ratio(clean, h) for h in EXPERIENCE_HEADERS)
    best_stop = max(fuzz.ratio(clean, h) for h in STOP_HEADERS)
    if max(best_exp, best_stop) < 88:
        return None
    return "experience" if best_exp >= best_stop else "other"


def extract_experience_section(text: str) -> str:
    """
    Lines inside experience sections (several sections are joined). Without
    an experience header, returns everything outside recognised
    non-experience sections, or the whole text if that leaves no dated lines.
    """
    lines = text.split("\n")
    kinds = [header_kind(ln) for ln in lines]

    if "experience" not in kinds:
        keep, inside_other = [], False
        for ln, k in zip(lines, kinds):
            if k == "other":
                inside_other = True
                continue
            if not inside_other:
                keep.append(ln)
        candidate = "\n".join(keep)
        from recruitiq.extraction.experience import find_date_ranges

        return candidate if find_date_ranges(candidate) else text

    keep, inside = [], False
    for ln, k in zip(lines, kinds):
        if k == "experience":
            inside = True
        elif k == "other":
            inside = False
        if inside:
            keep.append(ln)
    while keep and not keep[-1].strip():
        keep.pop()
    return "\n".join(keep)
