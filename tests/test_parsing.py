"""Defects #1, #2, #3: PDF layout handling, line-preserving cleaning, tool paths."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fixtures import builders

from recruitiq import config
from recruitiq.extraction.experience import extract_work_experience
from recruitiq.parsing import clean_text, extract_text
from recruitiq.parsing import pdf as pdf_parser

SRC = Path(__file__).resolve().parent.parent / "src"


def _lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]


# ---------------------------------------------------------------------------
# Defect #1 - column split cut single-column resumes in half
# ---------------------------------------------------------------------------
def test_defect_01_single_column_keeps_title_and_dates_on_one_line(fixture_files):
    lines = _lines(pdf_parser.extract_text_pdfplumber(fixture_files["single"]))
    assert "Senior Data Analyst, Acme Analytics Ltd, Lahore Aug 2022 - Present" in lines
    assert "Data Analyst, Northwind Retail Jan 2020 - Jul 2022" in lines
    assert (
        "Data analyst with 7 years of experience in retail and analytics, building dashboards and"
        in lines
    )


def test_defect_01_two_column_reads_left_column_then_right(fixture_files):
    lines = _lines(pdf_parser.extract_text_pdfplumber(fixture_files["two_column"]))
    # full-width header stays whole
    assert "bilal.ahmed@example.com | Karachi, Pakistan | +92 321 7654321" in lines
    # left column is contiguous and comes before the right column
    i_title = lines.index("Machine Learning Engineer")
    assert lines[i_title + 1] == "Indus AI Labs | Mar 2021 - Present"
    assert lines.index("- Maintained PostgreSQL schemas.") < lines.index("SKILLS")
    assert lines.index("SKILLS") < lines.index("NUST Islamabad, 2016 - 2018")


def test_defect_01_sidebar_layout_keeps_main_column_intact(fixture_files):
    lines = _lines(pdf_parser.extract_text_pdfplumber(fixture_files["sidebar"]))
    i = lines.index("Senior Accountant, Crescent Textiles Sept 2019 - Present")
    assert lines[i + 1] == "- Prepared IFRS financial statements and led the year-end audit"
    assert lines[i + 2] == "with external auditors for a group of four companies."
    # sidebar entries are not interleaved into the main column
    assert "IFRS" in lines
    assert not (i < lines.index("IFRS") < lines.index("Education"))


def test_defect_01_single_column_full_pipeline_finds_seven_years(fixture_files, today):
    parsed = pdf_parser.extract_text_from_pdf(fixture_files["single"])
    exp = extract_work_experience(parsed.text, today=today)
    assert exp.blocks_found == builders.SINGLE_COLUMN_EXPECTED["jobs"]
    assert 6.9 <= exp.total_years <= 7.0
    assert exp.total_months == builders.SINGLE_COLUMN_EXPECTED["months"]


# ---------------------------------------------------------------------------
# Defect #2 - clean_text merged all lines into one paragraph
# ---------------------------------------------------------------------------
def test_defect_02_clean_text_keeps_line_structure():
    raw = (
        "Experience\n"
        "Senior Analyst, Foo Ltd   Jan 2020 - Present\n"
        "- Built reports\n"
        "\n\n\n"
        "Education\n"
        "BSc Economics (cid:127) 2019\n"
    )
    cleaned = clean_text(raw)
    assert cleaned.splitlines() == [
        "Experience",
        "Senior Analyst, Foo Ltd Jan 2020 - Present",
        "- Built reports",
        "",
        "Education",
        "BSc Economics • 2019",
    ]


def test_defect_02_title_case_headers_split_jobs(fixture_files, today):
    parsed = extract_text(fixture_files["docx"])
    exp = extract_work_experience(parsed.text, today=today)
    assert exp.blocks_found == builders.DOCX_EXPECTED["jobs"]
    assert exp.total_months == builders.DOCX_EXPECTED["months"]


# ---------------------------------------------------------------------------
# Defect #3 - hardcoded Windows Tesseract / Poppler paths
# ---------------------------------------------------------------------------
def test_defect_03_no_hardcoded_windows_tool_paths():
    for path in SRC.rglob("*.py"):
        assert "Program Files" not in path.read_text(encoding="utf-8"), path.name


def test_defect_03_tool_paths_resolve_from_env_or_path(monkeypatch, tmp_path):
    fake = tmp_path / "tesseract-custom"
    fake.write_text("", encoding="utf-8")
    monkeypatch.setenv("RECRUITIQ_TESSERACT_CMD", str(fake))
    assert config.resolve_tesseract_cmd() == str(fake)

    monkeypatch.delenv("RECRUITIQ_TESSERACT_CMD")
    monkeypatch.setenv("PATH", str(tmp_path))  # nothing on PATH
    assert config.resolve_tesseract_cmd() is None
    assert config.ocr_available() is False


def test_ocr_unavailable_degrades_gracefully(monkeypatch, tmp_path):
    monkeypatch.delenv("RECRUITIQ_TESSERACT_CMD", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    img = tmp_path / "scan.png"
    from PIL import Image

    Image.new("L", (50, 50), 255).save(img)
    parsed = extract_text(img)
    assert parsed.text == ""
    assert parsed.confidence == 0.0
    assert parsed.extraction_method == "image_ocr_unavailable"


def test_bullet_heavy_text_pdf_is_not_sent_to_ocr(tmp_path):
    """New finding: bullets counted as 'symbol noise' pushed good PDFs into OCR,
    and with no Tesseract installed the real text was replaced by ''."""
    from reportlab.pdfgen import canvas

    path = tmp_path / "bullets.pdf"
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    y = 740
    c.drawString(54, y, "Omar Siddiqui | omar@example.com | Peshawar")
    for i in range(14):
        y -= 16
        c.drawString(54, y, f"• Delivered project {i} on time | budget {i}k | team of {i + 2}")
    c.showPage()
    c.save()
    parsed = pdf_parser.extract_text_from_pdf(path)
    assert parsed.extraction_method == "pdfplumber"
    assert "• Delivered project 13 on time | budget 13k | team of 15" in parsed.text


def test_ocr_failure_never_discards_existing_text(monkeypatch, fixture_files):
    monkeypatch.setattr(pdf_parser, "assess_text_quality", lambda text: (True, 0.3))
    monkeypatch.setattr(pdf_parser, "extract_text_ocr", lambda path: "")
    parsed = pdf_parser.extract_text_from_pdf(fixture_files["single"])
    assert "Northwind Retail" in parsed.text
    assert parsed.extraction_method == "pdfplumber"


def test_timeline_layout_keeps_dates_with_titles(tmp_path, today):
    """Dates in a narrow left column must not be read as a separate column."""
    from reportlab.pdfgen import canvas

    path = tmp_path / "timeline.pdf"
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    rows = [
        (None, "Hina Raza"), (None, "EXPERIENCE"),
        ("Jan 2021 - Present", "Accountant, Alpha Foods"),
        (None, "Prepared monthly accounts"),
        ("Mar 2018 - Dec 2020", "Junior Accountant, Beta Mills"),
        (None, "Bank reconciliations"),
        ("Jul 2016 - Feb 2018", "Accounts Assistant, Gamma Ltd"),
        (None, "Invoice processing"),
        (None, "EDUCATION"), ("2012 - 2016", "BCom, Karachi University"),
    ]
    y = 740
    for left, right in rows:
        if left:
            c.drawString(54, y, left)
        c.drawString(170, y, right)
        y -= 16
    c.showPage()
    c.save()
    parsed = pdf_parser.extract_text_from_pdf(path)
    lines = _lines(parsed.text)
    assert "Jan 2021 - Present Accountant, Alpha Foods" in lines
    exp = extract_work_experience(parsed.text, today=today)
    assert exp.blocks_found == 3
    assert exp.total_months == 72 + 34 + 20  # Jan21-Dec26, Mar18-Dec20, Jul16-Feb18


def test_plain_text_resumes_are_supported(fixture_files):
    parsed = extract_text(fixture_files["txt"])
    assert parsed.extraction_method == "text"
    assert "WORK EXPERIENCE" in parsed.text.splitlines()


@pytest.mark.skipif(not config.pdf_ocr_available(),
                    reason="Tesseract/Poppler or the [ocr] extra not installed")
def test_scanned_pdf_uses_ocr(tmp_path):
    """A PDF that is only an image goes through OCR (needs tesseract + pdftoppm)."""
    pdf2image = pytest.importorskip("pdf2image")
    from reportlab.pdfgen import canvas

    text_pdf = builders.build_single_column_pdf(tmp_path / "src.pdf")
    image = pdf2image.convert_from_path(str(text_pdf), dpi=200)[0]
    png = tmp_path / "page.png"
    image.save(png)
    scanned = tmp_path / "scanned.pdf"
    c = canvas.Canvas(str(scanned), pagesize=(612, 792))
    c.drawImage(str(png), 0, 0, width=612, height=792)
    c.showPage()
    c.save()

    parsed = pdf_parser.extract_text_from_pdf(scanned)
    assert parsed.extraction_method == "ocr"
    assert "Northwind" in parsed.text


def test_short_right_column_is_still_a_column(tmp_path, today):
    """Found by the synthetic eval: a 5-line right column under a long left
    column was below the 25%-of-rows threshold and got interleaved."""
    from reportlab.pdfgen import canvas

    path = tmp_path / "short_right.pdf"
    c = canvas.Canvas(str(path), pagesize=(612, 792))
    c.setFont("Helvetica-Bold", 18)
    c.drawString(54, 732, "Nadia Khan")
    c.setFont("Helvetica", 10)
    c.drawString(54, 712, "nadia.khan@example.com | Manchester, UK | +44 7700 900123")
    left = ["Experience", "Software Engineer", "Spark Media Group | Jun'24-Present",
            "- Led a project built on Node.js, cutting turnaround", "time by 26 percent.",
            "- Used Kubernetes and Java to deliver weekly", "results for the regional team.", "",
            "Software Engineer", "Excel Logistics | Jul'22-Jul'24",
            "- Owned Git for 34 accounts and reported monthly", "to leadership.", "",
            "Software Engineer", "Harbor Systems | Nov'21-Jun'22",
            "- Introduced Git practices and trained 20", "colleagues.",
            "- Used Java and AWS to deliver weekly results", "for the regional team.", "",
            "Projects", "Inventory tracker in Java", "Volunteer Git workshop series",
            "Open source CLI for log parsing"]
    right = ["Skills", "AWS, C#, Git, Java, Kubernetes", "Education", "BBA", "2017 - 2021"]
    for col_x, lines in ((54, left), (330, right)):
        y = 680
        for text in lines:
            if text:
                c.drawString(col_x, y, text)
            y -= 15
    c.showPage()
    c.save()

    parsed = pdf_parser.extract_text_from_pdf(path)
    assert parsed.layouts == ["columns"]
    lines = _lines(parsed.text)
    # a full-width row whose word gap happens to sit on the gutter stays whole
    assert "nadia.khan@example.com | Manchester, UK | +44 7700 900123" in lines
    i = lines.index("Spark Media Group | Jun'24-Present")
    assert lines[i + 1] == "- Led a project built on Node.js, cutting turnaround"
    exp = extract_work_experience(parsed.text, today=today)
    assert exp.blocks_found == 3 and exp.total_months == 62  # Jun-Jul 2024 overlap merged
