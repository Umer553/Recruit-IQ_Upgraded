#!/usr/bin/env python3
"""Work-history date arithmetic for the recruitiq-resume-screener skill.

Usage:
  python experience.py --documents blind.json [--today YYYY-MM-DD] > experience.json
  python experience.py --documents blind.json --relevant relevant.json > experience.json

Finds date-anchored jobs in each resume's experience section and computes
months of experience deterministically. relevant.json maps candidate IDs to
the job numbers that count towards the role, e.g. {"C01": [1, 3], "C02": []};
the agent decides which job titles fit the role, this script does the maths.

Conventions: months are inclusive ("Jan 2020 - Jul 2022" = 31); overlapping
jobs are merged, never double counted; "Present" means the month of --today;
year-only dates use mid-year (a start year = July, an end year = June, a
same-year range = Apr-Sep) and are flagged; ranges ending after --today are
ignored. Employment gaps are not computed or reported. No network calls.
"""
import argparse
import re
import sys
from datetime import date
from difflib import SequenceMatcher

# --- BEGIN shared: common ---
SKILL_NAME = "recruitiq-resume-screener"
SKILL_VERSION = "1.0.0"
NOTICE = ("Decision support only: results reflect the stated requirements and the text in each "
          "resume. A human reviewer makes every hiring decision.")
NOT_FOUND = "not found in the resume"


def setup_stdout():
    """UTF-8 stdout on every OS, including Windows consoles and redirects."""
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def emit(obj):
    """Print JSON to stdout (ASCII-escaped, so any console encoding works)."""
    import json
    import sys

    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=True, default=str) + "\n")


def fail(message, hint=None, code=2):
    import sys

    out = {"error": message}
    if hint:
        out["hint"] = hint
    emit(out)
    sys.exit(code)
# --- END shared: common ---

# --- BEGIN shared: inputs ---
def read_text(path, what="input"):
    """Text of a file saved as UTF-8 (with or without BOM), UTF-16 (Windows PowerShell 5.1
    redirects) or, failing those, cp1252."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        fail("cannot read %s file %s: %s" % (what, path, e))
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_json(path, what="input"):
    import json

    try:
        return json.loads(read_text(path, what))
    except ValueError as e:
        fail("%s file %s is not valid JSON: %s" % (what, path, e))


_CHAR_MAP = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
             "—": "-", "−": "-", " ": " ", "•": " ", "●": " ",
             "▪": " ", "·": " ", "…": "..."}


def normalize(text):
    """Casefold, unify quotes/dashes/bullets, collapse whitespace (for quote matching)."""
    import re

    text = "".join(_CHAR_MAP.get(ch, ch) for ch in text or "").casefold()
    return re.sub(r"\s+", " ", text).strip()


def documents_by_id(data):
    """{id: document} from parse_resumes.py or redact.py output."""
    docs = data.get("documents") if isinstance(data, dict) else None
    if not isinstance(docs, list):
        fail("expected the JSON printed by parse_resumes.py or redact.py (a 'documents' list)")
    return {d["id"]: d for d in docs if isinstance(d, dict) and "id" in d}


def document_text(doc):
    return "\n".join(c.get("text", "") for c in doc.get("chunks", []))
# --- END shared: inputs ---

MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
          "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
        r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
_PRESENT = r"(?:present|current(?:ly)?|now|ongoing|today|till\s+date|to\s+date|date)"
_TOK = (r"(?:(?:19|20)\d{2}\s?[-/.]\s?(?:0[1-9]|1[0-2])(?!\d)"
        r"|" + _MON + r"\s*,?\s*(?:19|20)\d{2}"
        r"|" + _MON + r"\s*['’`]\s*\d{2}"
        r"|(?:0?[1-9]|1[0-2])\s*[/.-]\s*(?:19|20)\d{2}"
        r"|(?:19|20)\d{2})")
_SEP = r"\s*(?:-|–|—|−|~|to|until|till|through)\s*"
DATE_RANGE_RE = re.compile(r"(?<![\w/.])(?P<start>" + _TOK + r")" + _SEP + r"(?P<end>" + _TOK
                           + "|" + _PRESENT + r")(?![\w/])", re.IGNORECASE)
PRESENT_WORDS = {"present", "current", "currently", "now", "ongoing", "today", "till date",
                 "to date", "date"}


def mi(d):
    return d.year * 12 + d.month - 1


def from_mi(i):
    return date(i // 12, i % 12 + 1, 1)


def parse_token(tok, today):
    t = re.sub(r"\s+", " ", tok.strip().lower().replace(",", ""))
    if t in PRESENT_WORDS:
        return date(today.year, today.month, 1), "present"
    m = re.fullmatch(r"([a-z]+)\.? ?['’`] ?(\d{2})", t)
    if m and m.group(1)[:3] in MONTHS:
        yy = int(m.group(2))
        year = 2000 + yy if yy <= today.year % 100 + 1 else 1900 + yy
        return date(year, MONTHS[m.group(1)[:3]], 1), "month"
    m = re.fullmatch(r"([a-z]+)\.? ?((?:19|20)\d{2})", t)
    if m and m.group(1)[:3] in MONTHS:
        return date(int(m.group(2)), MONTHS[m.group(1)[:3]], 1), "month"
    m = re.fullmatch(r"((?:19|20)\d{2}) ?[/.-] ?(\d{2})", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return date(int(m.group(1)), int(m.group(2)), 1), "month"
    m = re.fullmatch(r"(\d{1,2}) ?[/.-] ?((?:19|20)\d{2})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1), "month"
    if re.fullmatch(r"(?:19|20)\d{2}", t):
        return date(int(t), 1, 1), "year"
    return None


def find_ranges(text, today):
    """[(start, end, precision, matched text)], each range once, inclusive end month."""
    this_month = date(today.year, today.month, 1)
    out = []
    for m in DATE_RANGE_RE.finditer(text):
        s, e = parse_token(m.group("start"), today), parse_token(m.group("end"), today)
        if not s or not e:
            continue
        (start, sp), (end, ep) = s, e
        if sp == "year" and ep == "year" and start.year == end.year:
            start, end = date(start.year, 4, 1), date(start.year, 9, 1)
        else:
            if sp == "year":
                start = date(start.year, 7, 1)
            if ep == "year":
                end = date(end.year, 6, 1)
            if start > end and start.year == end.year:
                start, end = (end, end) if sp == "year" else (start, start)
        if start > end or start.year < 1950 or end > this_month:
            continue
        out.append((start, end, "year" if "year" in (sp, ep) else "month", m.group(0)))
    return out


def merged_months(intervals):
    merged = []
    for s, e in sorted((mi(s), mi(e)) for s, e in intervals):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return sum(e - s + 1 for s, e in merged)


# ---------------------------------------------------------------- sections
EXP_HEADERS = ["experience", "work experience", "professional experience", "employment",
               "employment history", "employment record", "work history", "career history",
               "professional background", "relevant experience", "internship", "internships",
               "experience summary", "professional history", "career", "positions held"]
STOP_HEADERS = ["education", "academic background", "academic qualifications", "qualifications",
                "projects", "personal projects", "skills", "technical skills", "key skills",
                "core competencies", "competencies", "expertise", "tools", "certifications",
                "certificates", "licenses", "licenses and certifications", "training", "courses",
                "summary", "professional summary", "profile", "objective", "career objective",
                "about me", "awards", "honors", "achievements", "accomplishments", "publications",
                "research", "languages", "interests", "hobbies", "references", "volunteering",
                "volunteer experience", "activities", "extracurricular activities", "leadership",
                "memberships", "affiliations", "personal details", "personal information",
                "contact", "declaration", "additional information"]
_HSTRIP = re.compile("^[\\s•●▪■►◆\\-–—*#]+|[\\s:|\\-–—]+$")


def _similar(a, b):
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def header_kind(line):
    """'experience', 'other' or None; only short, header-shaped lines qualify."""
    raw = _HSTRIP.sub("", line).strip()
    if not raw or raw[0].islower() or raw.endswith((".", ",", ";")):
        return None
    c = raw.lower().replace("&", "and")
    if len(c) > 40 or len(c.split()) > 4 or re.search(r"\d", c):
        return None
    be, bs = max(_similar(c, h) for h in EXP_HEADERS), max(_similar(c, h) for h in STOP_HEADERS)
    if max(be, bs) < 0.88:
        return None
    return "experience" if be >= bs else "other"


def experience_section(text, today):
    lines = text.split("\n")
    kinds = [header_kind(x) for x in lines]
    keep = []
    if "experience" not in kinds:
        other = False
        for ln, k in zip(lines, kinds):
            other = other or k == "other"
            if not other:
                keep.append(ln)
        cand = "\n".join(keep)
        return cand if find_ranges(cand, today) else text
    inside = False
    for ln, k in zip(lines, kinds):
        inside = True if k == "experience" else False if k == "other" else inside
        if inside:
            keep.append(ln)
    return "\n".join(keep).rstrip("\n ")


TITLE_WORDS = set(
    "engineer developer architect programmer analyst scientist researcher specialist manager "
    "director lead head officer coordinator consultant assistant associate executive advisor "
    "teacher lecturer professor instructor tutor educator intern trainee apprentice accountant "
    "auditor bookkeeper controller nurse physician doctor surgeon lawyer attorney advocate "
    "counsel solicitor paralegal designer recruiter chef cook representative clerk administrator "
    "supervisor technician therapist pharmacist writer editor producer agent planner buyer "
    "cashier driver operator founder partner president owner volunteer fellow strategist "
    "marketer salesperson secretary receptionist generalist practitioner attendant worker nanny "
    "caregiver mechanic electrician".split())
_EDU = re.compile(r"\b(bsc|msc|ba|ma|bs|ms|mba|phd|bcom|mcom|llb|mbbs|bachelor'?s?|master'?s?|degree|"
                  r"diploma|gpa|cgpa|matric|intermediate|a-levels|o-levels)\b", re.IGNORECASE)
_BULLET = re.compile("^\\s*(?:[•●▪■►◆\\-–—*·]|\\d+[.)])\\s")


def _has_title(text):
    return any(w in TITLE_WORDS for w in re.findall(r"[a-z]+", text.lower()))


def jobs_in(text, today):
    """Date-anchored jobs: the title is on the dated line or up to 2 lines above it."""
    lines = experience_section(text, today).split("\n")
    dated = [i for i, ln in enumerate(lines) if find_ranges(ln, today)]
    starts, prev = [], -1
    for d in dated:
        start = d
        if not _has_title(DATE_RANGE_RE.sub("", lines[d])):
            j = d - 1
            while j > prev and d - j <= 2:
                c = lines[j].strip()
                if (not c or _BULLET.match(lines[j]) or len(c) > 80 or c.endswith((".", ";"))
                        or len(c.split()) > 8 or find_ranges(c, today) or header_kind(c)):
                    break
                start = j
                j -= 1
        starts.append(start)
        prev = d
    jobs = []
    for start, d in zip(starts, dated):
        header = " ".join(x for x in lines[start:d + 1] if x.strip())
        if _EDU.search(DATE_RANGE_RE.sub("", header)) and not _has_title(header):
            continue        # an education entry inside the section, not a job
        title = re.sub(r"\(\s*\)|\[\s*\]", "", DATE_RANGE_RE.sub("", header))
        title = re.sub(r"\s+", " ", title).strip(" ,|-–—")
        for s, e, prec, raw in find_ranges(lines[d], today):
            jobs.append({"job": len(jobs) + 1, "title": title, "start": s.strftime("%Y-%m"),
                         "end": e.strftime("%Y-%m"), "months": mi(e) - mi(s) + 1,
                         "precision": prec, "date_text": raw, "_iv": (s, e)})
    return jobs


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--documents", required=True, help="redact.py or parse_resumes.py output")
    ap.add_argument("--today", help="YYYY-MM-DD; 'Present' resolves to this month (default: today)")
    ap.add_argument("--relevant", help='JSON file mapping IDs to relevant job numbers, {"C01": [1, 3]}')
    args = ap.parse_args(argv)
    try:
        today = date.fromisoformat(args.today) if args.today else date.today()
    except ValueError:
        fail("--today must be YYYY-MM-DD, got %r" % args.today)
    docs = documents_by_id(read_json(args.documents, "documents"))
    relevant = read_json(args.relevant, "relevant jobs") if args.relevant else None
    if relevant is not None:
        if not isinstance(relevant, dict) or not all(isinstance(v, list) for v in relevant.values()):
            fail('relevant jobs must look like {"C01": [1, 3], "C02": []}')
        unknown = sorted(set(relevant) - set(docs))
        if unknown:
            fail("unknown candidate IDs in --relevant: %s" % ", ".join(unknown))

    out = []
    for cid, doc in docs.items():
        jobs = jobs_in(document_text(doc), today)
        total = merged_months([j["_iv"] for j in jobs])
        rec = {"id": cid, "total_months": total, "total_years": round(total / 12, 2),
               "year_only_dates": any(j["precision"] == "year" for j in jobs),
               "relevant_jobs": None, "relevant_months": None, "relevant_years": None}
        if relevant is not None:
            picked = [int(n) for n in relevant.get(cid, [])]
            bad = [n for n in picked if not 1 <= n <= len(jobs)]
            if bad:
                fail("%s has no job number(s) %s (it has %d jobs)" % (cid, bad, len(jobs)))
            months = merged_months([j["_iv"] for j in jobs if j["job"] in picked])
            rec.update(relevant_jobs=sorted(set(picked)), relevant_months=months,
                       relevant_years=round(months / 12, 2))
        rec["jobs"] = [{k: v for k, v in j.items() if k != "_iv"} for j in jobs]
        if not jobs:
            rec["note"] = "no dated jobs found; check the resume by eye"
        out.append(rec)
    emit({"tool": "experience", "version": SKILL_VERSION, "today": today.isoformat(),
          "relevant_supplied": relevant is not None, "candidates": out})
    return 0


if __name__ == "__main__":
    sys.exit(main())
