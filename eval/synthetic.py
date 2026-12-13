"""
Synthetic resumes with known ground truth.

Every candidate is generated from a seeded random spec (jobs with exact start
and end months, overlaps, gaps, skills, a name) and rendered in one of six
layouts and one of eight date formats. The spec is the ground truth, so
extraction can be scored exactly.

Some formats and layouts were never used while building the parser (ISO
"2019-08", full month names, "Sept.", em dashes, company names containing
skill words) so the numbers are not just a replay of the unit tests. Still,
the generator and the parser share an author: treat these results as an upper
bound on real-world accuracy, not a substitute for real resumes.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

TODAY = date(2026, 12, 15)
LAYOUTS = ["single", "two_column", "sidebar", "timeline", "docx", "txt"]
DATE_FORMATS = ["mon_yyyy", "month_yyyy", "mm_yyyy", "apostrophe", "year_only", "mon_dot", "iso",
                "mon_yyyy_current"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
        "October", "November", "December"]

FIRST = ["Ayesha", "Bilal", "Hina", "Omar", "Sara", "Daniel", "Grace", "Kenji", "Lucia", "Tunde",
         "Mariam", "Ethan", "Priya", "Yusuf", "Chloe", "Arjun", "Fatima", "Liam", "Mei", "Zara",
         "Hamza", "Nadia", "Oliver", "Amara"]
LAST = ["Khan", "Ahmed", "Raza", "Siddiqui", "Malik", "Okafor", "Bennett", "Tanaka", "Romero",
        "Adeyemi", "Qureshi", "Walsh", "Iyer", "Haddad", "Martin", "Mehta", "Zaidi", "Brooks",
        "Chen", "Hussain", "Nwosu", "Lindqvist"]
CITIES = ["Lahore, Pakistan", "Karachi, Pakistan", "Islamabad, Pakistan", "Manchester, UK",
          "Toronto, Canada", "Nairobi, Kenya", "Dubai, UAE", "Austin, TX"]
# a few company names contain skill words on purpose (false-positive probes)
COMPANIES = ["Northwind Retail", "Harbor Systems", "Crescent Textiles", "Meridian Health",
             "Blue Fern Studio", "Indus AI Labs", "Atlas Foods", "Summit Bank", "Lakeside School",
             "City General Hospital", "Baker and Co", "Redwood Analytics", "Excel Logistics",
             "Spark Media Group", "Swift Couriers", "Orchid Telecom", "Granite Insurance"]

DOMAINS = {
    "data": {
        "titles": ["Data Analyst", "Senior Data Analyst", "Data Scientist", "Machine Learning Engineer",
                   "Data Engineer"],
        "skills": ["python", "sql", "excel", "power bi", "tableau", "pandas", "machine learning",
                   "statistics", "pytorch", "docker", "apache spark", "airflow", "git"],
        "surfaces": {"excel": ["Excel", "MS Excel"], "power bi": ["Power BI", "PowerBI"],
                     "pytorch": ["PyTorch"], "apache spark": ["Apache Spark"], "sql": ["SQL"]},
    },
    "software": {
        "titles": ["Software Engineer", "Backend Developer", "Full Stack Developer", "Web Developer"],
        "skills": ["python", "java", "javascript", "typescript", "react", "node.js", "django",
                   "postgresql", "docker", "kubernetes", "aws", "git", "c++", "c#"],
        "surfaces": {"node.js": ["Node.js", "NodeJS"], "postgresql": ["PostgreSQL", "Postgres"],
                     "c++": ["C++"], "c#": ["C#"], "aws": ["AWS"]},
    },
    "accounting": {
        "titles": ["Accountant", "Senior Accountant", "Audit Associate", "Accounts Officer",
                   "Tax Consultant"],
        "skills": ["ifrs", "gaap", "quickbooks", "sap", "payroll", "audit", "taxation", "excel",
                   "reconciliation", "budgeting", "financial reporting", "xero"],
        "surfaces": {"ifrs": ["IFRS"], "gaap": ["GAAP"], "quickbooks": ["QuickBooks"], "sap": ["SAP"],
                     "taxation": ["taxation", "tax"], "xero": ["Xero"]},
    },
    "nursing": {
        "titles": ["Registered Nurse", "Staff Nurse", "Charge Nurse"],
        "skills": ["patient care", "bls", "acls", "medication administration", "triage",
                   "wound care", "infection control", "electronic health records", "communication"],
        "surfaces": {"bls": ["BLS"], "acls": ["ACLS"],
                     "electronic health records": ["EHR", "electronic health records"]},
    },
    "marketing": {
        "titles": ["Marketing Manager", "Digital Marketing Specialist", "Content Strategist"],
        "skills": ["seo", "content strategy", "google analytics", "email marketing", "copywriting",
                   "social media marketing", "hubspot", "campaign management", "market research"],
        "surfaces": {"seo": ["SEO"], "google analytics": ["Google Analytics"], "hubspot": ["HubSpot"]},
    },
    "hr": {
        "titles": ["HR Generalist", "Recruiter", "HR Officer", "Talent Acquisition Specialist"],
        "skills": ["recruitment", "onboarding", "hris", "employee relations", "payroll",
                   "performance management", "labor law", "excel"],
        "surfaces": {"hris": ["HRIS"]},
    },
}
BULLETS = [
    "Used {s1} and {s2} to deliver weekly results for the regional team.",
    "Led a project built on {s1}, cutting turnaround time by {n} percent.",
    "Introduced {s1} practices and trained {n} colleagues.",
    "Owned {s1} for {n} accounts and reported monthly to leadership.",
]


@dataclass
class Job:
    title: str
    company: str
    start: tuple[int, int]
    end: tuple[int, int] | None          # None = present
    bullets: list[str]


@dataclass
class Candidate:
    id: str
    name: str
    email: str
    city: str
    domain: str
    layout: str
    date_format: str
    separator: str
    jobs: list[Job]
    skills: list[str]                     # canonical skills that appear in the text
    skill_surfaces: dict[str, str]        # canonical -> surface form used
    degree: str
    edu_years: tuple[int, int]
    header_style: str
    truth: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Ground truth arithmetic (independent of recruitiq's implementation)
# ---------------------------------------------------------------------------
def _idx(ym):
    return ym[0] * 12 + ym[1] - 1


def true_months(jobs: list[Job], today: date = TODAY) -> int:
    now = (today.year, today.month)
    spans = sorted((_idx(j.start), _idx(j.end or now)) for j in jobs)
    total, cur_s, cur_e = 0, None, None
    for s, e in spans:
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s + 1
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += cur_e - cur_s + 1
    return total


# ---------------------------------------------------------------------------
# Spec generation
# ---------------------------------------------------------------------------
def _shift(ym, months):
    i = _idx(ym) + months
    return (i // 12, i % 12 + 1)


def make_candidate(i: int, rng: random.Random, layout: str | None = None,
                   date_format: str | None = None) -> Candidate:
    domain = rng.choice(list(DOMAINS))
    d = DOMAINS[domain]
    first, last = rng.choice(FIRST), rng.choice(LAST)
    n_jobs = rng.randint(2, 3) if layout in ("two_column", "sidebar", "timeline") else rng.randint(2, 4)

    # walk backwards from today: current job, then earlier jobs with gaps/overlaps
    jobs: list[Job] = []
    end = None if rng.random() < 0.7 else _shift((TODAY.year, TODAY.month), -rng.randint(1, 8))
    cursor = end or (TODAY.year, TODAY.month)
    companies = rng.sample(COMPANIES, n_jobs)
    skills = rng.sample(d["skills"], rng.randint(5, min(8, len(d["skills"]))))
    for k in range(n_jobs):
        length = rng.randint(8, 40)
        start = _shift(cursor, -(length - 1))
        bullets = []
        for _ in range(2):
            s1, s2 = rng.sample(skills, 2)
            bullets.append(rng.choice(BULLETS).format(s1="{" + s1 + "}", s2="{" + s2 + "}",
                                                      n=rng.randint(3, 40)))
        jobs.append(Job(rng.choice(d["titles"]), companies[k], start,
                        end if k == 0 else cursor, bullets))
        gap_or_overlap = rng.choice([1, 1, 1, rng.randint(2, 7), -rng.randint(1, 4)])  # mostly adjacent
        cursor = _shift(start, -gap_or_overlap)
    surfaces = {s: rng.choice(d["surfaces"].get(s, [s.title() if len(s) > 3 else s.upper()]))
                for s in skills}
    grad = jobs[-1].start[0] - rng.randint(0, 1)
    return Candidate(
        id=f"S{i:03d}", name=f"{first} {last}",
        email=f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@example.com",
        city=rng.choice(CITIES), domain=domain,
        layout=layout or rng.choice(LAYOUTS), date_format=date_format or rng.choice(DATE_FORMATS),
        separator=rng.choice([" - ", " – ", " to ", "–", " — "]),
        jobs=jobs, skills=sorted(skills), skill_surfaces=surfaces,
        degree=rng.choice(["BSc Computer Science", "BCom", "BSc Nursing", "BBA", "BA English",
                           "MSc Data Science"]),
        edu_years=(grad - 4, grad), header_style=rng.choice(["upper", "title"]),
    )


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------
def fmt_date(ym, style: str) -> str:
    y, m = ym
    if style in ("mon_yyyy", "mon_yyyy_current"):
        return f"{MONTHS[m - 1]} {y}"
    if style == "month_yyyy":
        return f"{FULL[m - 1]} {y}"
    if style == "mm_yyyy":
        return f"{m:02d}/{y}"
    if style == "apostrophe":
        return f"{MONTHS[m - 1]}'{y % 100:02d}"
    if style == "year_only":
        return str(y)
    if style == "mon_dot":
        mon = "Sept" if m == 9 else MONTHS[m - 1]
        return f"{mon}. {y}" if m != 5 else f"May {y}"
    if style == "iso":
        return f"{y}-{m:02d}"
    raise ValueError(style)


def fmt_range(job: Job, c: Candidate) -> str:
    present = "Current" if c.date_format == "mon_yyyy_current" else "Present"
    end = fmt_date(job.end, c.date_format) if job.end else present
    return f"{fmt_date(job.start, c.date_format)}{c.separator}{end}"


def bullets_text(job: Job, c: Candidate) -> list[str]:
    out = []
    for b in job.bullets:
        for s, surface in c.skill_surfaces.items():
            b = b.replace("{" + s + "}", surface)
        out.append(b)
    return out


def header(text: str, c: Candidate) -> str:
    return text.upper() if c.header_style == "upper" else text.title()


def skills_line(c: Candidate) -> str:
    return ", ".join(c.skill_surfaces[s] for s in c.skills)


def summary_line(c: Candidate) -> str:
    years = true_months(c.jobs) // 12
    return f"{c.jobs[0].title} with {years} years of experience in delivery and reporting."


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------
def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if stringWidth(trial, font, size) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


class _Pdf:
    def __init__(self, path: Path):
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas

        self.c = canvas.Canvas(str(path), pagesize=letter)
        self.c.setTitle("Synthetic resume")
        self.w, self.h = letter

    def text(self, x, y, s, font="Helvetica", size=10, right=False):
        self.c.setFont(font, size)
        (self.c.drawRightString if right else self.c.drawString)(x, y, s)

    def save(self):
        self.c.showPage()
        self.c.save()


def render_single(c: Candidate, path: Path):
    p = _Pdf(path)
    left, right, y = 54, p.w - 54, p.h - 60
    width = right - left

    def line(s, font="Helvetica", size=10, dy=14, rtext=None):
        nonlocal y
        if y < 60:
            p.c.showPage()
            y = p.h - 60
        p.text(left, y, s, font, size)
        if rtext:
            p.text(right, y, rtext, "Helvetica", 10, right=True)
        y -= dy

    line(c.name, "Helvetica-Bold", 18, 22)
    line(f"{c.city} | {c.email}", dy=22)
    line(header("summary", c), "Helvetica-Bold")
    for ln in _wrap(summary_line(c), "Helvetica", 10, width):
        line(ln)
    y -= 8
    line(header("work experience", c), "Helvetica-Bold")
    for job in c.jobs:
        line(f"{job.title}, {job.company}", "Helvetica-Bold", 10, 14, rtext=fmt_range(job, c))
        for b in bullets_text(job, c):
            for k, ln in enumerate(_wrap(b, "Helvetica", 10, width - 12)):
                line(("- " if k == 0 else "  ") + ln)
        y -= 6
    line(header("education", c), "Helvetica-Bold")
    line(c.degree, rtext=f"{c.edu_years[0]} - {c.edu_years[1]}", dy=22)
    line(header("skills", c), "Helvetica-Bold")
    for ln in _wrap(skills_line(c), "Helvetica", 10, width):
        line(ln)
    p.save()


def render_two_column(c: Candidate, path: Path):
    p = _Pdf(path)
    lx, rx, colw = 54, 330, 240
    p.text(lx, p.h - 60, c.name, "Helvetica-Bold", 18)
    p.text(lx, p.h - 80, f"{c.email} | {c.city}")
    y = p.h - 115
    p.text(lx, y, header("experience", c), "Helvetica-Bold")
    y -= 16
    for job in c.jobs:
        p.text(lx, y, job.title, "Helvetica-Bold")
        y -= 14
        p.text(lx, y, f"{job.company} | {fmt_range(job, c)}")
        y -= 14
        for b in bullets_text(job, c):
            for k, ln in enumerate(_wrap(b, "Helvetica", 9, colw - 10)):
                p.text(lx, y, ("- " if k == 0 else "  ") + ln, size=9)
                y -= 12
        y -= 10
    y = p.h - 115
    p.text(rx, y, header("skills", c), "Helvetica-Bold")
    y -= 16
    for ln in _wrap(skills_line(c), "Helvetica", 10, colw):
        p.text(rx, y, ln)
        y -= 14
    y -= 10
    p.text(rx, y, header("education", c), "Helvetica-Bold")
    y -= 16
    p.text(rx, y, c.degree)
    y -= 14
    p.text(rx, y, f"{c.edu_years[0]} - {c.edu_years[1]}")
    p.save()


def render_sidebar(c: Candidate, path: Path):
    p = _Pdf(path)
    sx, mx, mainw = 36, 200, 370
    y = p.h - 60
    for s, font in [(header("contact", c), "Helvetica-Bold"), (c.email, "Helvetica"),
                    (c.city, "Helvetica"), ("", "Helvetica"), (header("skills", c), "Helvetica-Bold")]:
        if s:
            for ln in _wrap(s, font, 9, 150):
                p.text(sx, y, ln, font, 9)
                y -= 13
        else:
            y -= 13
    for s in c.skills:
        p.text(sx, y, c.skill_surfaces[s], size=9)
        y -= 13
    y = p.h - 60
    p.text(mx, y, c.name, "Helvetica-Bold", 18)
    y -= 26
    for ln in _wrap(summary_line(c), "Helvetica", 10, mainw):
        p.text(mx, y, ln)
        y -= 14
    y -= 8
    p.text(mx, y, header("professional experience", c), "Helvetica-Bold", 11)
    y -= 16
    for job in c.jobs:
        p.text(mx, y, f"{job.title}, {job.company}    {fmt_range(job, c)}", "Helvetica-Bold", 9.5)
        y -= 14
        for b in bullets_text(job, c):
            for k, ln in enumerate(_wrap(b, "Helvetica", 9.5, mainw - 10)):
                p.text(mx, y, ("- " if k == 0 else "  ") + ln, size=9.5)
                y -= 13
        y -= 8
    p.text(mx, y, header("education", c), "Helvetica-Bold", 11)
    y -= 16
    p.text(mx, y, f"{c.degree}, {c.edu_years[0]} - {c.edu_years[1]}")
    p.save()


def render_timeline(c: Candidate, path: Path):
    p = _Pdf(path)
    dx, cx, contentw = 54, 190, 360
    y = p.h - 60
    p.text(cx, y, c.name, "Helvetica-Bold", 18)
    y -= 20
    p.text(cx, y, f"{c.email} | {c.city}")
    y -= 26
    p.text(cx, y, header("experience", c), "Helvetica-Bold", 11)
    y -= 16
    for job in c.jobs:
        p.text(dx, y, fmt_range(job, c), size=9)
        p.text(cx, y, f"{job.title}, {job.company}", "Helvetica-Bold")
        y -= 14
        for b in bullets_text(job, c):
            for ln in _wrap(b, "Helvetica", 9.5, contentw):
                p.text(cx, y, ln, size=9.5)
                y -= 13
        y -= 8
    p.text(cx, y, header("education", c), "Helvetica-Bold", 11)
    y -= 16
    p.text(dx, y, f"{c.edu_years[0]} - {c.edu_years[1]}", size=9)
    p.text(cx, y, c.degree)
    y -= 24
    p.text(cx, y, header("skills", c), "Helvetica-Bold", 11)
    y -= 16
    for ln in _wrap(skills_line(c), "Helvetica", 10, contentw):
        p.text(cx, y, ln)
        y -= 14
    p.save()


def render_docx(c: Candidate, path: Path):
    from docx import Document

    doc = Document()
    doc.add_paragraph(c.name)
    doc.add_paragraph(f"{c.email} | {c.city}")
    doc.add_paragraph(header("summary", c))
    doc.add_paragraph(summary_line(c))
    doc.add_paragraph(header("employment history", c))
    for job in c.jobs:
        doc.add_paragraph(f"{job.title} - {job.company} ({fmt_range(job, c)})")
        for b in bullets_text(job, c):
            doc.add_paragraph(b)
    doc.add_paragraph(header("education", c))
    doc.add_paragraph(f"{c.degree}, {c.edu_years[0]} - {c.edu_years[1]}")
    doc.add_paragraph(header("skills", c))
    doc.add_paragraph(skills_line(c))
    doc.save(str(path))


def render_txt(c: Candidate, path: Path):
    lines = [c.name, f"{c.email} | {c.city}", "", header("summary", c), summary_line(c), "",
             header("work experience", c)]
    for job in c.jobs:
        lines.append(f"{job.title} | {job.company} | {fmt_range(job, c)}")
        lines += [f"* {b}" for b in bullets_text(job, c)]
        lines.append("")
    lines += [header("education", c), f"{c.degree} ({c.edu_years[0]} - {c.edu_years[1]})", "",
              header("skills", c), skills_line(c)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


RENDERERS = {"single": (render_single, ".pdf"), "two_column": (render_two_column, ".pdf"),
             "sidebar": (render_sidebar, ".pdf"), "timeline": (render_timeline, ".pdf"),
             "docx": (render_docx, ".docx"), "txt": (render_txt, ".txt")}


def render(c: Candidate, directory: Path) -> Path:
    fn, ext = RENDERERS[c.layout]
    path = directory / f"{c.id}{ext}"
    fn(c, path)
    return path


def generate(n: int, directory: Path, seed: int = 7) -> list[tuple[Candidate, Path]]:
    """n candidates spread evenly over layouts and date formats (deterministic)."""
    rng = random.Random(seed)
    directory.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(n):
        layout = LAYOUTS[i % len(LAYOUTS)]
        fmt = DATE_FORMATS[(i // len(LAYOUTS)) % len(DATE_FORMATS)]
        c = make_candidate(i, rng, layout, fmt)
        c.truth = {"total_months": true_months(c.jobs), "jobs": len(c.jobs), "name": c.name,
                   "skills": c.skills}
        out.append((c, render(c, directory)))
    return out
