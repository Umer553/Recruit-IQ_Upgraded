"""
Synthetic resume and job-description fixtures.

Every person, employer and contact detail here is invented. PDFs and DOCX
files are generated at test time (nothing binary is committed), so the
layouts stay reproducible on Windows, macOS and Linux.

"Present" in these resumes is meant to resolve to December 2026; tests pass
``today=FROZEN_TODAY`` so results don't drift with the calendar.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

FROZEN_TODAY = date(2026, 12, 15)

# ---------------------------------------------------------------------------
# Expected facts (ground truth) for each fixture
# ---------------------------------------------------------------------------
# Single column: Aug 2022–Dec 2026 (53 months, inclusive) + Jan 2020–Jul 2022
# (31 months) = 84 months = 7.0 years, 2 jobs.
SINGLE_COLUMN_EXPECTED = {"months": 84, "years": 7.0, "jobs": 2}
# Two column: Mar 2021–Dec 2026 (70) + Jun 2018–Feb 2021 (33) = 103 months.
TWO_COLUMN_EXPECTED = {"months": 103, "jobs": 2, "ml_engineer_months": 70}
# Sidebar: Sep 2019–Dec 2026 (88) + Jan 2017–Aug 2019 (32) = 120 months.
SIDEBAR_EXPECTED = {"months": 120, "jobs": 2, "accountant_months": 120}
# DOCX: Mar 2019–Dec 2026 (94) + Aug 2016–Feb 2019 (31) = 125 months.
DOCX_EXPECTED = {"months": 125, "jobs": 2}


# ---------------------------------------------------------------------------
# Job descriptions
# ---------------------------------------------------------------------------
JD_ML_ENGINEER = """Machine Learning Engineer

We are hiring a Machine Learning Engineer to build and deploy models.

Requirements:
- 3+ years of experience in machine learning
- Strong Python and PyTorch or TensorFlow
- Docker and Kubernetes for model deployment
- SQL and Git

Nice to have:
- NLP or computer vision experience
"""

JD_ACCOUNTANT = """Accountant

Our finance team is hiring an Accountant with 3-5 years of experience.

Requirements:
- IFRS and GAAP financial reporting
- QuickBooks and SAP
- Payroll, audit and tax
- Strong communication skills and advanced Excel
"""

JD_MARKETING = """Marketing Manager

We are looking for a Marketing Manager who can plan campaigns and grow our
brand. The ideal candidate can manage a content calendar, run paid social
campaigns, track performance and report results to leadership. You will
work through cross-functional teams and remove barriers to launch.

Requirements:
- 4+ years of marketing experience
- Campaign planning, SEO and content strategy
- Strong communication and presentation skills
"""

JD_NURSE = """Registered Nurse - Medical-Surgical Unit

We are seeking a compassionate Registered Nurse to provide direct care to
adult patients on a busy ward. You can expect to administer medications,
monitor vital signs, document care in the electronic record, and educate
patients and families about their care plans.

Requirements:
- Active RN license and BLS certification
- 2+ years of acute care nursing experience
- Calm communication under pressure
"""


# ---------------------------------------------------------------------------
# Plain-text resume with no extractable name (defect #13)
# ---------------------------------------------------------------------------
TEXT_RESUME_NO_NAME = """CURRICULUM VITAE
Email: applicant.4471@example.com | Phone: +44 20 7946 0000

PROFILE
Operations specialist with a background in logistics planning and reporting.

WORK EXPERIENCE
Logistics Coordinator, Harbour Freight Services
01/2015 - 12/2018
- Scheduled inbound shipments and reconciled carrier invoices in Excel.

Operations Analyst, Meridian Supply Co
2019 to 2021
- Built weekly SQL reports on warehouse throughput for regional managers.

EDUCATION
BA Business Administration, 2011 - 2014

SKILLS
Excel, SQL, Communication, Leadership
"""


# ---------------------------------------------------------------------------
# PDF builders (reportlab)
# ---------------------------------------------------------------------------
def _canvas(path: Path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle("Synthetic resume fixture")
    return c, letter


def build_single_column_pdf(path: Path) -> Path:
    """Single-column resume with full-width bullets and right-aligned dates."""
    c, (width, height) = _canvas(path)
    left, right = 54, width - 54
    y = height - 60

    def line(text, size=10, font="Helvetica", dy=14, right_text=None):
        nonlocal y
        c.setFont(font, size)
        c.drawString(left, y, text)
        if right_text:
            c.drawRightString(right, y, right_text)
        y -= dy

    line("Ayesha Khan", size=18, font="Helvetica-Bold", dy=20)
    line("Lahore, Pakistan | ayesha.khan@example.com | +92 300 1234567", dy=22)
    line("SUMMARY", font="Helvetica-Bold")
    line("Data analyst with 7 years of experience in retail and analytics, building dashboards and")
    line("forecasting models for business teams across several regions and product categories.", dy=22)
    line("EXPERIENCE", font="Helvetica-Bold")
    line("Senior Data Analyst, Acme Analytics Ltd, Lahore", font="Helvetica-Bold",
         right_text="Aug 2022 - Present")
    line("- Built demand forecasting models in Python and SQL that cut stock-outs by 18 percent "
         "in 40 stores.")
    line("- Led a team of three analysts and introduced code review for every reporting "
         "pipeline we ran.", dy=20)
    line("Data Analyst, Northwind Retail", font="Helvetica-Bold", right_text="Jan 2020 - Jul 2022")
    line("- Automated weekly sales reporting with Power BI and Excel, saving ten hours a week for finance.")
    line("- Wrote C++ and C# utilities for data ingestion from point-of-sale systems "
         "across the region.", dy=22)
    line("EDUCATION", font="Helvetica-Bold")
    line("BSc Computer Science, University of the Punjab", right_text="2015 - 2019", dy=22)
    line("SKILLS", font="Helvetica-Bold")
    line("Python, SQL, Power BI, Excel, C++, C#, Tableau, Machine Learning, Communication")
    c.showPage()
    c.save()
    return path


def build_two_column_pdf(path: Path) -> Path:
    """Two equal columns under a full-width header."""
    c, (width, height) = _canvas(path)
    lx, rx = 54, 330
    c.setFont("Helvetica-Bold", 18)
    c.drawString(lx, height - 60, "Bilal Ahmed")
    c.setFont("Helvetica", 10)
    c.drawString(lx, height - 80, "bilal.ahmed@example.com | Karachi, Pakistan | +92 321 7654321")

    left_lines = [
        ("EXPERIENCE", "Helvetica-Bold"),
        ("Machine Learning Engineer", "Helvetica-Bold"),
        ("Indus AI Labs | Mar 2021 - Present", "Helvetica"),
        ("- Deployed PyTorch models with Docker", "Helvetica"),
        ("  and FastAPI serving 2M requests a day.", "Helvetica"),
        ("- Built NLP pipelines for Urdu text.", "Helvetica"),
        ("", "Helvetica"),
        ("Software Engineer", "Helvetica-Bold"),
        ("Harbor Systems | 06/2018 - 02/2021", "Helvetica"),
        ("- Built REST APIs in Python and Django.", "Helvetica"),
        ("- Maintained PostgreSQL schemas.", "Helvetica"),
    ]
    right_lines = [
        ("SKILLS", "Helvetica-Bold"),
        ("Python, PyTorch, TensorFlow, Docker,", "Helvetica"),
        ("Kubernetes, SQL, Git, FastAPI", "Helvetica"),
        ("", "Helvetica"),
        ("EDUCATION", "Helvetica-Bold"),
        ("MSc Artificial Intelligence", "Helvetica"),
        ("NUST Islamabad, 2016 - 2018", "Helvetica"),
        ("", "Helvetica"),
        ("CERTIFICATIONS", "Helvetica-Bold"),
        ("AWS Certified Machine Learning", "Helvetica"),
        ("Specialty", "Helvetica"),
    ]
    for col_x, lines in ((lx, left_lines), (rx, right_lines)):
        y = height - 115
        for text, font in lines:
            c.setFont(font, 10)
            if text:
                c.drawString(col_x, y, text)
            y -= 15
    c.showPage()
    c.save()
    return path


def build_sidebar_pdf(path: Path) -> Path:
    """Narrow left sidebar plus a wide main column that crosses the page midpoint."""
    c, (width, height) = _canvas(path)
    sx, mx = 36, 200
    sidebar = [
        ("CONTACT", "Helvetica-Bold"), ("sara.malik@example.com", "Helvetica"),
        ("Islamabad, Pakistan", "Helvetica"), ("", "Helvetica"),
        ("SKILLS", "Helvetica-Bold"), ("IFRS", "Helvetica"), ("GAAP", "Helvetica"),
        ("QuickBooks", "Helvetica"), ("SAP", "Helvetica"), ("Payroll", "Helvetica"),
        ("Excel", "Helvetica"), ("", "Helvetica"),
        ("LANGUAGES", "Helvetica-Bold"), ("English", "Helvetica"), ("Urdu", "Helvetica"),
    ]
    main = [
        ("Sara Malik", "Helvetica-Bold", 18),
        ("Chartered Accountant", "Helvetica", 11),
        ("", "Helvetica", 10),
        ("Experience", "Helvetica-Bold", 12),
        ("Senior Accountant, Crescent Textiles      Sept 2019 - Present", "Helvetica-Bold", 10),
        ("- Prepared IFRS financial statements and led the year-end audit", "Helvetica", 10),
        ("  with external auditors for a group of four companies.", "Helvetica", 10),
        ("- Managed monthly payroll and tax filings in SAP.", "Helvetica", 10),
        ("", "Helvetica", 10),
        ("Audit Associate, Baker and Co      01/2017 - 08/2019", "Helvetica-Bold", 10),
        ("- Performed audit fieldwork under GAAP for retail clients and", "Helvetica", 10),
        ("  reconciled ledgers in QuickBooks for small businesses.", "Helvetica", 10),
        ("", "Helvetica", 10),
        ("Education", "Helvetica-Bold", 12),
        ("ACCA, Association of Chartered Certified Accountants, 2016", "Helvetica", 10),
    ]
    y = height - 60
    for text, font in sidebar:
        c.setFont(font, 10)
        if text:
            c.drawString(sx, y, text)
        y -= 15
    y = height - 60
    for text, font, size in main:
        c.setFont(font, size)
        if text:
            c.drawString(mx, y, text)
        y -= max(15, size + 5)
    c.showPage()
    c.save()
    return path


# ---------------------------------------------------------------------------
# DOCX builder (python-docx) - Title Case headers, apostrophe dates
# ---------------------------------------------------------------------------
def build_docx(path: Path) -> Path:
    from docx import Document

    doc = Document()
    doc.add_paragraph("Daniel Okafor")
    doc.add_paragraph("daniel.okafor@example.com | Manchester, UK")
    doc.add_paragraph("Experience")
    doc.add_paragraph("Registered Nurse, City General Hospital, Mar 2019 - Present")
    doc.add_paragraph("Provided acute care to adult patients on a 30-bed surgical ward.")
    doc.add_paragraph("Staff Nurse, Riverside Clinic, Aug'16 - Feb'19")
    doc.add_paragraph("Administered medications and documented care in the electronic record.")
    doc.add_paragraph("Education")
    doc.add_paragraph("BSc Nursing, University of Salford, 2012 - 2016")
    doc.add_paragraph("Skills")
    doc.add_paragraph("Patient care, BLS, medication administration, communication")
    doc.save(str(path))
    return path


def build_all(directory: Path) -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    txt = directory / "no_name_resume.txt"
    txt.write_text(TEXT_RESUME_NO_NAME, encoding="utf-8")
    return {
        "single": build_single_column_pdf(directory / "single_column.pdf"),
        "two_column": build_two_column_pdf(directory / "two_column.pdf"),
        "sidebar": build_sidebar_pdf(directory / "sidebar.pdf"),
        "docx": build_docx(directory / "nurse_resume.docx"),
        "txt": txt,
    }
