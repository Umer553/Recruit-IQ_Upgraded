"""
Deterministic work-history arithmetic: date ranges, overlap merging, gaps,
months per job and per role.

Conventions (documented so every number is auditable)
-----------------------------------------------------
* Dates have month precision. A range covers its start and end month
  inclusively: "Jan 2020 - Jul 2022" = 31 months.
* "Present" / "Current" / "Now" / "till date" resolve to the month of
  ``today`` (pass ``today=`` for reproducible results; default date.today()).
* Year-only dates use a mid-year convention: a start year means July and an
  end year means June, so "2017 - 2019" = Jul 2017..Jun 2019 = 24 months; a
  same-year range ("2021 - 2021") is Apr..Sep. These are flagged precision="year".
* Two-digit years ("Aug'16") pivot on the current year.
* Overlapping jobs are merged before totals, so concurrent roles are never
  double counted. Gaps are reported as information only; they are not scored.
* Ranges ending after ``today`` are ignored (future or mis-parsed dates).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from recruitiq.extraction.sections import extract_experience_section, header_kind
from recruitiq.parsing.text import two_digit_year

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
    r"(?:(?:19|20)\d{2}\s?[-/.]\s?(?:0[1-9]|1[0-2])(?!\d)"   # 2019-08, 2019/08
    rf"|{_MONTH}\s*,?\s*(?:19|20)\d{{2}}"          # Aug 2022, Sept. 2019, March, 2020
    rf"|{_MONTH}\s*['’`]\s*\d{{2}}"                   # Aug'22
    r"|(?:0?[1-9]|1[0-2])\s*[/.-]\s*(?:19|20)\d{2}"    # 01/2020, 1.2020
    r"|(?:19|20)\d{2})"                                # 2020
)
_SEP = r"\s*(?:-|–|—|−|~|to|until|till|through)\s*"

DATE_RANGE_RE = re.compile(
    rf"(?<![\w/.])(?P<start>{_TOKEN}){_SEP}(?P<end>{_TOKEN}|{_PRESENT})(?![\w/])",
    re.IGNORECASE,
)

PRESENT_TOKENS = {"present", "current", "currently", "now", "ongoing", "today",
                  "till date", "to date", "date"}


def month_index(d: date) -> int:
    return d.year * 12 + (d.month - 1)


def _from_index(i: int) -> date:
    return date(i // 12, i % 12 + 1, 1)


def _parse_token(token: str, today: date) -> tuple[date, str] | None:
    """(first-of-month date, precision) with precision 'month', 'year' or 'present'."""
    cleaned = re.sub(r"\s+", " ", token.strip().lower().replace(",", ""))
    if cleaned in PRESENT_TOKENS:
        return date(today.year, today.month, 1), "present"
    m = re.fullmatch(r"([a-z]+)\.? ?['’`] ?(\d{2})", cleaned)
    if m and m.group(1)[:3] in MONTH_MAP:
        return date(two_digit_year(int(m.group(2)), today), MONTH_MAP[m.group(1)[:3]], 1), "month"
    m = re.fullmatch(r"([a-z]+)\.? ?((?:19|20)\d{2})", cleaned)
    if m and m.group(1)[:3] in MONTH_MAP:
        return date(int(m.group(2)), MONTH_MAP[m.group(1)[:3]], 1), "month"
    m = re.fullmatch(r"((?:19|20)\d{2}) ?[/.-] ?(\d{2})", cleaned)
    if m and 1 <= int(m.group(2)) <= 12:
        return date(int(m.group(1)), int(m.group(2)), 1), "month"
    m = re.fullmatch(r"(\d{1,2}) ?[/.-] ?((?:19|20)\d{2})", cleaned)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1), "month"
    if re.fullmatch(r"(?:19|20)\d{2}", cleaned):
        return date(int(cleaned), 1, 1), "year"
    return None


def parse_date(date_str: str, today: date | None = None) -> date | None:
    """One date token -> first day of its month (year-only -> January)."""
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
        return month_index(self.end) - month_index(self.start) + 1


def find_date_ranges(text: str, today: date | None = None) -> list[DateRange]:
    """Every date range in ``text``, each matched exactly once, in reading order."""
    today = today or date.today()
    this_month = date(today.year, today.month, 1)
    found: list[DateRange] = []
    for m in DATE_RANGE_RE.finditer(text):
        s, e = _parse_token(m.group("start"), today), _parse_token(m.group("end"), today)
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
        if start > end or start.year < 1950 or end > this_month:
            continue
        precision = "year" if "year" in (s_prec, e_prec) else "month"
        found.append(DateRange(start, end, precision, m.group(0)))
    return found


def extract_date_ranges(blocks: list[str], today: date | None = None) -> list[tuple[date, date]]:
    """(start, end) month dates for every range in every block."""
    return [(r.start, r.end) for b in blocks for r in find_date_ranges(b, today)]


# ---------------------------------------------------------------------------
# Interval arithmetic
# ---------------------------------------------------------------------------
def merge_intervals(intervals: list[tuple[date, date]]) -> list[tuple[date, date]]:
    """Merge overlapping inclusive month intervals."""
    if not intervals:
        return []
    idx = sorted((month_index(s), month_index(e)) for s, e in intervals)
    merged = [list(idx[0])]
    for s, e in idx[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(_from_index(s), _from_index(e)) for s, e in merged]


def intervals_to_months(intervals: list[tuple[date, date]]) -> int:
    return sum(month_index(e) - month_index(s) + 1 for s, e in merge_intervals(intervals))


def find_gaps(intervals: list[tuple[date, date]], min_months: int = 1) -> list[dict]:
    merged = merge_intervals(intervals)
    gaps = []
    for (_, prev_end), (nxt_start, _) in zip(merged, merged[1:]):
        months = month_index(nxt_start) - month_index(prev_end) - 1
        if months >= min_months:
            gaps.append({
                "start": _from_index(month_index(prev_end) + 1).strftime("%Y-%m"),
                "end": _from_index(month_index(nxt_start) - 1).strftime("%Y-%m"),
                "months": months,
            })
    return gaps


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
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
    "nurse": ["registered nurse", "staff nurse", "charge nurse", "nurse practitioner", "nurse"],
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

# Broad title lexicon: decides whether a dated line already names a job.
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
    "strategist", "marketer", "salesperson", "secretary", "receptionist", "generalist",
    "practitioner", "attendant", "worker", "nanny", "caregiver", "mechanic", "electrician",
}

# Degree words only: employers can be schools, colleges and universities.
_EDU_WORDS = re.compile(
    r"\b(bsc|msc|ba|ma|bs|ms|mba|phd|bcom|mcom|llb|mbbs|bachelor'?s?|master'?s?|degree|diploma|"
    r"gpa|cgpa|matric|intermediate|a-levels|o-levels)\b",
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


# ---------------------------------------------------------------------------
# Job blocks - anchored on lines that contain a date range
# ---------------------------------------------------------------------------
@dataclass
class JobBlock:
    header: list[str]        # title / company / date lines
    lines: list[str]         # full block
    ranges: list[DateRange]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def title(self) -> str:
        t = DATE_RANGE_RE.sub("", " ".join(self.header))
        t = re.sub(r"\(\s*\)|\[\s*\]", "", t)
        return re.sub(r"\s+", " ", t).strip(" ,|-–—")


def split_job_blocks(exp_text: str, today: date | None = None) -> list[JobBlock]:
    lines = exp_text.split("\n")
    dated = [i for i, ln in enumerate(lines) if find_date_ranges(ln, today)]
    if not dated:
        return []

    starts, prev = [], -1
    for d in dated:
        start = d
        if not _has_title_word(DATE_RANGE_RE.sub("", lines[d])):
            # the title is probably on the line(s) just above the dates
            j = d - 1
            while j > prev and d - j <= 2:
                cand = lines[j].strip()
                if (not cand or _BULLET.match(lines[j]) or len(cand) > 80
                        or cand.endswith((".", ";")) or len(cand.split()) > 8
                        or find_date_ranges(cand, today) or header_kind(cand)):
                    break
                start = j
                j -= 1
        starts.append(start)
        prev = d

    blocks = []
    for k, (start, d) in enumerate(zip(starts, dated)):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        block_lines = list(lines[start:end])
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
    return [b.text for b in split_job_blocks(exp_text, today)]


def extract_role_intervals(blocks: list[JobBlock]) -> dict[str, list[tuple[date, date]]]:
    """{canonical_role: [(start, end), ...]} using every range in each block's header."""
    out: dict[str, list[tuple[date, date]]] = {}
    for b in blocks:
        role = get_canonical_role(b.title)
        if role:
            out.setdefault(role, []).extend((r.start, r.end) for r in b.ranges)
    return out


# ---------------------------------------------------------------------------
# Master function
# ---------------------------------------------------------------------------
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
    """Section -> date-anchored job blocks -> ranges -> merged months, roles and gaps."""
    today = today or date.today()
    blocks = split_job_blocks(extract_experience_section(text), today)
    date_ranges = [(r.start, r.end) for b in blocks for r in b.ranges]
    total_months = intervals_to_months(date_ranges)
    role_experience = {role: intervals_to_months(iv)
                       for role, iv in extract_role_intervals(blocks).items()}

    jobs = [{
        "title": b.title,
        "start": r.start.strftime("%Y-%m"),
        "end": r.end.strftime("%Y-%m"),
        "months": r.months,
        "precision": r.precision,
        "date_text": r.text,
        "role": get_canonical_role(b.title),
    } for b in blocks for r in b.ranges]

    return ExperienceResult(
        total_months=total_months,
        total_years=round(total_months / 12, 2),
        role_experience=role_experience,
        date_ranges=date_ranges,
        blocks_found=len(blocks),
        jobs=jobs,
        gaps=find_gaps(date_ranges),
    )
