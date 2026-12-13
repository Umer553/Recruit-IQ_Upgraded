"""
experience_extractor.py
Deterministic work-history arithmetic: date ranges, overlap merging, gaps,
months per job and per role.

Conventions (documented so every number is auditable)
-----------------------------------------------------
* Dates are kept at month precision. A range covers its start and end month
  inclusively: "Jan 2020 - Jul 2022" = 31 months.
* "Present" / "Current" / "Now" / "till date" resolve to the month of
  ``today`` (pass ``today=`` for reproducible results; defaults to date.today()).
* Year-only dates use a mid-year convention: a start year means July, an end
  year means June, so "2017 - 2019" = Jul 2017..Jun 2019 = 24 months. These
  ranges are flagged with precision "year".
* Two-digit years ("Aug'16") pivot on the current year: 00..(yy+1) -> 20xx.
* Overlapping jobs are merged before totals are computed, so concurrent roles
  are never double counted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from rapidfuzz import fuzz

# =========================================================
# MONTHS
# =========================================================
MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_PRESENT = r"(?:present|current(?:ly)?|now|ongoing|today|till\s+date|to\s+date|date)"
_TOKEN = (
    rf"(?:{_MONTH}\s*,?\s*(?:19|20)\d{{2}}"        # Aug 2022, Sept. 2019, March, 2020
    rf"|{_MONTH}\s*['’`]\s*\d{{2}}"                  # Aug'22
    r"|(?:0?[1-9]|1[0-2])\s*[/.-]\s*(?:19|20)\d{2}"   # 01/2020, 1.2020
    r"|(?:19|20)\d{2})"                               # 2020
)
_SEP = r"\s*(?:-|–|—|−|~|to|until|till|through)\s*"

DATE_RANGE_RE = re.compile(
    rf"(?<![\w/.])(?P<start>{_TOKEN}){_SEP}(?P<end>{_TOKEN}|{_PRESENT})(?![\w/])",
    re.IGNORECASE,
)

# kept for backward compatibility with code that imported the old list
DATE_RANGE_PATTERNS = [DATE_RANGE_RE.pattern]

PRESENT_TOKENS = {"present", "current", "currently", "now", "ongoing", "today",
                  "till date", "to date", "date"}


def _month_index(d: date) -> int:
    return d.year * 12 + (d.month - 1)


def _from_index(i: int) -> date:
    return date(i // 12, i % 12 + 1, 1)


def _two_digit_year(yy: int, today: date) -> int:
    return 2000 + yy if yy <= today.year % 100 + 1 else 1900 + yy


def _parse_token(token: str, today: date) -> tuple[date, str] | None:
    """Return (first-of-month date, precision) where precision is 'month' or 'year'."""
    cleaned = re.sub(r"\s+", " ", token.strip().lower().replace(",", ""))
    if cleaned in PRESENT_TOKENS:
        return date(today.year, today.month, 1), "present"

    m = re.fullmatch(r"([a-z]+)\.? ?['’`] ?(\d{2})", cleaned)
    if m and m.group(1)[:3] in MONTH_MAP:
        return date(_two_digit_year(int(m.group(2)), today), MONTH_MAP[m.group(1)[:3]], 1), "month"

    m = re.fullmatch(r"([a-z]+)\.? ?((?:19|20)\d{2})", cleaned)
    if m and m.group(1)[:3] in MONTH_MAP:
        return date(int(m.group(2)), MONTH_MAP[m.group(1)[:3]], 1), "month"

    m = re.fullmatch(r"(\d{1,2}) ?[/.-] ?((?:19|20)\d{2})", cleaned)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1), "month"

    m = re.fullmatch(r"(19|20)\d{2}", cleaned)
    if m:
        return date(int(cleaned), 1, 1), "year"
    return None


def parse_date(date_str: str, today: date | None = None) -> date | None:
    """Parse one date token to the first day of its month (year-only -> January)."""
    if not date_str:
        return None
    parsed = _parse_token(date_str, today or date.today())
    return parsed[0] if parsed else None


@dataclass
class DateRange:
    start: date        # first day of the first month
    end: date          # first day of the last (inclusive) month
    precision: str     # "month" | "year"
    text: str

    @property
    def months(self) -> int:
        return _month_index(self.end) - _month_index(self.start) + 1


def find_date_ranges(text: str, today: date | None = None) -> list[DateRange]:
    """Every date range in ``text``, each matched exactly once, in reading order."""
    today = today or date.today()
    found: list[DateRange] = []
    for m in DATE_RANGE_RE.finditer(text):
        s = _parse_token(m.group("start"), today)
        e = _parse_token(m.group("end"), today)
        if not s or not e:
            continue
        (start, s_prec), (end, e_prec) = s, e
        if s_prec == "year" and e_prec == "year" and start.year == end.year:
            start, end = date(start.year, 4, 1), date(start.year, 9, 1)
        else:
            if s_prec == "year":
                start = date(start.year, 7, 1)
            if e_prec == "year":
                end = date(end.year, 6, 1)
            if start > end and start.year == end.year:
                start, end = (end, end) if s_prec == "year" else (start, start)
        if start > end or start.year < 1950 or end > date(today.year, today.month, 1):
            continue
        precision = "year" if "year" in (s_prec, e_prec) else "month"
        found.append(DateRange(start, end, precision, m.group(0)))
    return found


def extract_date_ranges(blocks: list[str], today: date | None = None) -> list[tuple[date, date]]:
    """(start, end) month dates for every range in every block."""
    return [(r.start, r.end) for b in blocks for r in find_date_ranges(b, today)]


# =========================================================
# INTERVAL ARITHMETIC
# =========================================================
def merge_intervals(intervals: list[tuple[date, date]]) -> list[tuple[date, date]]:
    """Merge overlapping month intervals (inclusive) so nothing is double counted."""
    if not intervals:
        return []
    idx = sorted((_month_index(s), _month_index(e)) for s, e in intervals)
    merged = [list(idx[0])]
    for s, e in idx[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(_from_index(s), _from_index(e)) for s, e in merged]


def intervals_to_months(intervals: list[tuple[date, date]]) -> int:
    return sum(_month_index(e) - _month_index(s) + 1 for s, e in merge_intervals(intervals))


def find_gaps(intervals: list[tuple[date, date]], min_months: int = 1) -> list[dict]:
    merged = merge_intervals(intervals)
    gaps = []
    for (_, prev_end), (nxt_start, _) in zip(merged, merged[1:]):
        months = _month_index(nxt_start) - _month_index(prev_end) - 1
        if months >= min_months:
            g_start = _from_index(_month_index(prev_end) + 1)
            g_end = _from_index(_month_index(nxt_start) - 1)
            gaps.append({"start": g_start.strftime("%Y-%m"), "end": g_end.strftime("%Y-%m"),
                         "months": months})
    return gaps


# =========================================================
# SECTION DETECTION (header lines only)
# =========================================================
EXPERIENCE_HEADERS = [
    "experience", "work experience", "professional experience", "employment",
    "employment history", "work history", "career history", "professional background",
    "relevant experience", "internship", "internships", "experience summary",
    "professional history", "career", "positions held",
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


def _header_kind(line: str) -> str | None:
    """'experience', 'other' or None. Only short, header-shaped lines qualify."""
    clean = _HEADER_STRIP.sub("", line).strip().lower()
    clean = clean.replace("&", "and")
    if not clean or len(clean) > 40 or len(clean.split()) > 4:
        return None
    if re.search(r"\d", clean):
        return None
    best_exp = max(fuzz.ratio(clean, h) for h in EXPERIENCE_HEADERS)
    best_stop = max(fuzz.ratio(clean, h) for h in STOP_HEADERS)
    if max(best_exp, best_stop) < 88:
        return None
    return "experience" if best_exp >= best_stop else "other"


def extract_experience_section(text: str) -> str:
    """
    Lines that belong to experience sections (several sections are joined).
    If no experience header exists, returns everything that is not inside a
    recognised non-experience section.
    """
    lines = text.split("\n")
    kinds = [_header_kind(ln) for ln in lines]
    if "experience" not in kinds:
        keep, state = [], "unknown"
        for ln, k in zip(lines, kinds):
            if k == "other":
                state = "other"
                continue
            if state != "other":
                keep.append(ln)
        return "\n".join(keep)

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


# =========================================================
# ROLE TAXONOMY - keys match domain names in domain_config
# =========================================================
ROLE_TAXONOMY = {
    "ml_engineer": [
        "machine learning engineer", "ml engineer", "ai engineer", "applied scientist",
        "mlops engineer", "ai developer", "deep learning engineer", "computer vision engineer",
        "nlp engineer", "machine learning scientist",
    ],
    "data_scientist": [
        "data scientist", "research scientist", "data analyst", "quantitative analyst",
        "statistician", "business intelligence analyst", "bi analyst",
    ],
    "data_engineer": [
        "data engineer", "etl developer", "pipeline engineer", "big data engineer",
        "bigdata engineer", "analytics engineer", "data platform engineer",
    ],
    "software_engineer": [
        "software engineer", "software developer", "backend engineer", "backend developer",
        "full stack developer", "full-stack developer", "fullstack developer", "sde", "swe",
        "programmer", "frontend developer", "front-end developer", "web developer",
        "mobile developer", "android developer", "ios developer",
    ],
    "teacher": [
        "teacher", "lecturer", "professor", "instructor", "tutor", "educator",
        "teaching assistant",
    ],
    "accountant": [
        "accountant", "accounting officer", "accounts officer", "accounts assistant",
        "accounts executive", "auditor", "audit associate", "audit senior", "audit manager",
        "tax consultant", "tax accountant", "tax advisor", "bookkeeper", "financial controller",
        "controller", "accounts payable", "accounts receivable",
    ],
    "doctor": [
        "physician", "doctor", "medical officer", "house officer", "surgeon",
        "general practitioner", "resident physician", "clinician",
    ],
    "nurse": [
        "registered nurse", "staff nurse", "charge nurse", "nurse practitioner", "nurse",
    ],
    "lawyer": [
        "lawyer", "attorney", "advocate", "legal counsel", "solicitor", "barrister",
        "legal advisor", "legal associate", "associate attorney",
    ],
    "hr_manager": [
        "hr manager", "human resources", "hr generalist", "hr officer", "hr executive",
        "hr business partner", "hr specialist", "hr assistant", "talent acquisition",
        "recruiter", "people operations",
    ],
    "graphic_designer": [
        "graphic designer", "visual designer", "ui designer", "ux designer",
        "ui/ux designer", "product designer", "brand designer", "creative designer",
        "art director", "motion designer", "web designer",
    ],
}

_ROLE_PATTERNS = {
    role: [re.compile(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])") for a in aliases]
    for role, aliases in ROLE_TAXONOMY.items()
}

# Broad title lexicon: used to decide whether a dated line already names a job.
TITLE_WORDS = {
    "engineer", "developer", "architect", "programmer", "analyst", "scientist",
    "researcher", "specialist", "manager", "director", "lead", "head", "officer",
    "coordinator", "consultant", "assistant", "associate", "executive", "advisor",
    "teacher", "lecturer", "professor", "instructor", "tutor", "educator", "intern",
    "trainee", "apprentice", "accountant", "auditor", "bookkeeper", "controller", "nurse",
    "physician", "doctor", "surgeon", "lawyer", "attorney", "advocate", "counsel",
    "solicitor", "paralegal", "designer", "recruiter", "chef", "cook", "representative",
    "clerk", "administrator", "supervisor", "technician", "therapist", "pharmacist",
    "writer", "editor", "producer", "agent", "planner", "buyer", "cashier", "driver",
    "operator", "founder", "partner", "president", "owner", "volunteer", "fellow",
    "scientist", "strategist", "marketer", "salesperson", "secretary", "receptionist",
}

_EDU_WORDS = re.compile(
    r"\b(bsc|msc|ba|ma|bs|ms|mba|phd|bcom|mcom|llb|mbbs|bachelor|master|degree|diploma|"
    r"university|college|school|gpa|cgpa|matric|intermediate|a-levels|o-levels)\b",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^\s*(?:[•●▪■►◆\-–—*·]|\d+[.)])\s")


def get_canonical_role(title: str) -> str | None:
    lower = title.lower()
    for role, patterns in _ROLE_PATTERNS.items():
        if any(p.search(lower) for p in patterns):
            return role
    return None


def _has_title_word(text: str) -> bool:
    return any(w in TITLE_WORDS for w in re.findall(r"[a-z]+", text.lower()))


# =========================================================
# JOB BLOCKS - anchored on lines that contain a date range
# =========================================================
@dataclass
class JobBlock:
    header: list[str]       # title / company / date lines
    lines: list[str]        # full block
    ranges: list[DateRange]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def split_job_blocks(exp_text: str, today: date | None = None) -> list[JobBlock]:
    lines = exp_text.split("\n")
    dated = [i for i, ln in enumerate(lines) if find_date_ranges(ln, today)]
    if not dated:
        return []

    starts = []
    prev = -1
    for d in dated:
        start = d
        stripped = DATE_RANGE_RE.sub("", lines[d])
        if not _has_title_word(stripped):
            j = d - 1
            while j > prev and d - j <= 2:
                cand = lines[j].strip()
                if (not cand or _BULLET.match(lines[j]) or len(cand) > 80
                        or find_date_ranges(cand, today) or _header_kind(cand)):
                    break
                start = j
                j -= 1
        starts.append(start)
        prev = d

    blocks = []
    for k, (start, d) in enumerate(zip(starts, dated)):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        block_lines = [ln for ln in lines[start:end]]
        while block_lines and not block_lines[-1].strip():
            block_lines.pop()
        header = [ln for ln in lines[start:d + 1] if ln.strip()]
        header_text = " ".join(header)
        # education entries that slipped into the section are not jobs
        if _EDU_WORDS.search(DATE_RANGE_RE.sub("", header_text)) and not _has_title_word(header_text):
            continue
        blocks.append(JobBlock(header=header, lines=block_lines,
                               ranges=find_date_ranges(lines[d], today)))
    return blocks


def get_job_blocks(exp_text: str, today: date | None = None) -> list[str]:
    """Backward-compatible: job blocks as text."""
    return [b.text for b in split_job_blocks(exp_text, today)]


def extract_role_intervals(blocks: list[JobBlock]) -> dict[str, list[tuple[date, date]]]:
    """{canonical_role: [(start, end), ...]} using every range in each block's header."""
    out: dict[str, list[tuple[date, date]]] = {}
    for b in blocks:
        role = get_canonical_role(DATE_RANGE_RE.sub(" ", " ".join(b.header)))
        if role:
            out.setdefault(role, []).extend((r.start, r.end) for r in b.ranges)
    return out


# =========================================================
# EXPERIENCE SCORE - the single implementation (matcher imports this)
# =========================================================
def experience_score(candidate_months: float, required_months: float) -> float:
    """
    Monotonic, 0..1. Under-qualified candidates get ratio**1.5 (a steep
    penalty); meeting or exceeding the requirement scores exactly 1.0.
    """
    if required_months <= 0:
        return 1.0
    ratio = max(candidate_months, 0.0) / required_months
    if ratio >= 1.0:
        return 1.0
    return round(ratio ** 1.5, 4)


# =========================================================
# MASTER FUNCTION
# =========================================================
@dataclass
class ExperienceResult:
    total_months: float
    total_years: float
    role_experience: dict[str, float]   # {canonical_role: months}
    date_ranges: list                    # [(start, end)] month dates
    blocks_found: int
    jobs: list[dict] = field(default_factory=list)
    gaps: list[dict] = field(default_factory=list)


def extract_work_experience(text: str, today: date | None = None) -> ExperienceResult:
    """
    1. Find experience section(s)   2. Split into date-anchored job blocks
    3. Extract each block's ranges  4. Merge overlaps, count months, find gaps
    5. Months per canonical role (from job titles)
    """
    today = today or date.today()
    exp_section = extract_experience_section(text)
    blocks = split_job_blocks(exp_section, today)
    date_ranges = [(r.start, r.end) for b in blocks for r in b.ranges]

    total_months = intervals_to_months(date_ranges)
    role_intervals = extract_role_intervals(blocks)
    role_experience = {role: intervals_to_months(iv) for role, iv in role_intervals.items()}

    jobs = []
    for b in blocks:
        title = DATE_RANGE_RE.sub("", " ".join(b.header)).strip(" ,|-–—")
        for r in b.ranges:
            jobs.append({
                "title": re.sub(r"\s+", " ", title),
                "start": r.start.strftime("%Y-%m"),
                "end": r.end.strftime("%Y-%m"),
                "months": r.months,
                "precision": r.precision,
                "date_text": r.text,
                "role": get_canonical_role(title),
            })

    return ExperienceResult(
        total_months=total_months,
        total_years=round(total_months / 12, 2),
        role_experience=role_experience,
        date_ranges=date_ranges,
        blocks_found=len(blocks),
        jobs=jobs,
        gaps=find_gaps(date_ranges),
    )


if __name__ == "__main__":
    import sys

    from pdf_parser import extract_text

    for path in sys.argv[1:]:
        result = extract_work_experience(extract_text(path).text)
        print(f"{path}: {result.total_years} years, {result.blocks_found} jobs")
        for job in result.jobs:
            print(f"  {job['start']}..{job['end']} ({job['months']} mo) {job['title']}")
