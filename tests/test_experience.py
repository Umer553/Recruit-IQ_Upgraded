"""Defects #6, #7, #8: date-range double counting, header detection, role coverage."""

from __future__ import annotations

from datetime import date

from fixtures import builders

from recruitiq.extraction.experience import (
    extract_date_ranges,
    extract_work_experience,
    parse_date,
)
from recruitiq.extraction.sections import extract_experience_section
from recruitiq.parsing import pdf as pdf_parser


# ---------------------------------------------------------------------------
# Defect #6 - "Aug 2022 - Present" matched twice (once as Jan 2022)
# ---------------------------------------------------------------------------
def test_defect_06_month_year_range_is_matched_once(today):
    ranges = extract_date_ranges(["Data Analyst, Foo Ltd   Aug 2022 - Present"], today=today)
    assert ranges == [(date(2022, 8, 1), date(2026, 12, 1))]


def test_defect_06_every_supported_format_is_counted_once(today):
    block = [
        "Job A Aug 2022 – Present",
        "Job B 01/2020 - 06/2022",
        "Job C 2017 to 2019",
        "Job D Aug'15 - Feb'17",
        "Job E Sept. 2013 — Jan 2015",
    ]
    ranges = extract_date_ranges(block, today=today)
    assert ranges == [
        (date(2022, 8, 1), date(2026, 12, 1)),
        (date(2020, 1, 1), date(2022, 6, 1)),
        (date(2017, 7, 1), date(2019, 6, 1)),  # year-only: mid-year convention, Jul Y1 .. Jun Y2
        (date(2015, 8, 1), date(2017, 2, 1)),
        (date(2013, 9, 1), date(2015, 1, 1)),
    ]


def test_present_uses_injected_today():
    assert parse_date("Present", today=date(2030, 5, 20)) == date(2030, 5, 1)


def test_overlapping_jobs_are_not_double_counted(today):
    text = (
        "EXPERIENCE\n"
        "Data Analyst, Foo Ltd Jan 2020 - Dec 2021\n"
        "- reporting\n"
        "Freelance Analyst, Self-employed Jun 2021 - Mar 2022\n"
        "- consulting\n"
    )
    exp = extract_work_experience(text, today=today)
    assert exp.blocks_found == 2
    assert exp.total_months == 27  # Jan 2020 .. Mar 2022 inclusive


def test_gaps_are_reported(today):
    text = (
        "EXPERIENCE\n"
        "Analyst, Foo Ltd Jan 2018 - Dec 2018\n"
        "Analyst, Bar Ltd Jul 2019 - Jun 2020\n"
    )
    exp = extract_work_experience(text, today=today)
    assert exp.gaps == [{"start": "2019-01", "end": "2019-06", "months": 6}]


# ---------------------------------------------------------------------------
# Defect #7 - any line containing "experience" became the section header
# ---------------------------------------------------------------------------
def test_defect_07_summary_sentence_is_not_a_header():
    text = (
        "Jane Roe\n"
        "Sales associate with 4 years of experience in retail\n"
        "SKILLS\n"
        "Excel\n"
        "WORK EXPERIENCE\n"
        "Store Lead, Shop Co Jan 2021 - Present\n"
        "- Ran a team that taught product skills to new staff\n"
        "EDUCATION\n"
        "BA, 2019\n"
    )
    section = extract_experience_section(text).splitlines()
    assert section[0] == "WORK EXPERIENCE"
    # a bullet mentioning "skills" does not end the section; EDUCATION does
    assert section[-1] == "- Ran a team that taught product skills to new staff"


# ---------------------------------------------------------------------------
# Defect #8 - non-tech job titles dropped, role experience always 0
# ---------------------------------------------------------------------------
def test_defect_08_accountant_jobs_and_role_months(fixture_files, today):
    parsed = pdf_parser.extract_text_from_pdf(fixture_files["sidebar"])
    exp = extract_work_experience(parsed.text, today=today)
    assert exp.blocks_found == builders.SIDEBAR_EXPECTED["jobs"]
    assert exp.total_months == builders.SIDEBAR_EXPECTED["months"]
    assert exp.role_experience.get("accountant") == builders.SIDEBAR_EXPECTED["accountant_months"]


def test_defect_08_two_column_role_months(fixture_files, today):
    parsed = pdf_parser.extract_text_from_pdf(fixture_files["two_column"])
    exp = extract_work_experience(parsed.text, today=today)
    assert exp.blocks_found == builders.TWO_COLUMN_EXPECTED["jobs"]
    assert exp.total_months == builders.TWO_COLUMN_EXPECTED["months"]
    assert exp.role_experience.get("ml_engineer") == builders.TWO_COLUMN_EXPECTED["ml_engineer_months"]
    # education dates in the right column are not counted as work
    assert all(r[0].year >= 2018 for r in exp.date_ranges)


def test_defect_08_all_date_ranges_in_a_block_count_for_the_role(today):
    text = (
        "EXPERIENCE\n"
        "Accountant, Foo Ltd Jan 2018 - Dec 2018, Jan 2020 - Dec 2020\n"
        "- month-end close\n"
    )
    exp = extract_work_experience(text, today=today)
    assert exp.role_experience.get("accountant") == 24


def test_role_is_read_from_the_job_header_not_the_bullets(today):
    text = (
        "EXPERIENCE\n"
        "Office Manager, Foo Ltd Jan 2020 - Dec 2020\n"
        "- Supported the data scientists and the software engineer team\n"
    )
    exp = extract_work_experience(text, today=today)
    assert "data_scientist" not in exp.role_experience
    assert "software_engineer" not in exp.role_experience


# ---------------------------------------------------------------------------
# Found by the Phase 3 synthetic evaluation
# ---------------------------------------------------------------------------
def test_iso_year_month_dates(today):
    ranges = extract_date_ranges(["Analyst 2019-08 - 2021-03", "Lead 2021-04 – Present"], today=today)
    assert ranges == [(date(2019, 8, 1), date(2021, 3, 1)), (date(2021, 4, 1), date(2026, 12, 1))]


def test_year_ranges_are_not_read_as_iso(today):
    assert extract_date_ranges(["Analyst 2010-2012"], today=today) == [(date(2010, 7, 1), date(2012, 6, 1))]


def test_wrapped_line_that_matches_a_header_word_does_not_end_the_section(today):
    text = (
        "EXPERIENCE\n"
        "Analyst, Foo Ltd Jan 2020 - Dec 2021\n"
        "- Owned SEO for 26 accounts and reported monthly to\n"
        "leadership.\n"
        "Analyst, Bar Ltd Jan 2018 - Dec 2019\n"
        "- Built reports\n"
    )
    exp = extract_work_experience(text, today=today)
    assert exp.blocks_found == 2 and exp.total_months == 48


def test_jobs_at_schools_and_colleges_are_kept(today):
    text = (
        "EMPLOYMENT HISTORY\n"
        "HR Generalist - Lakeside School (Sep 2019 — Dec 2021)\n"
        "Supported hiring for 40 teachers.\n"
        "Lecturer, Beacon College, Jan 2016 - Aug 2019\n"
    )
    exp = extract_work_experience(text, today=today)
    assert exp.blocks_found == 2 and exp.total_months == 28 + 44


def test_a_sentence_above_the_dates_is_not_taken_as_the_job_title(today):
    text = (
        "EXPERIENCE\n"
        "Recruiter - Summit Bank (Aug 2024 — Current)\n"
        "Introduced onboarding practices and trained 21 colleagues.\n"
        "Acme Ltd (Jan 2022 — Jul 2024)\n"
        "Screened applicants.\n"
    )
    exp = extract_work_experience(text, today=today)
    assert [j["title"] for j in exp.jobs] == ["Recruiter - Summit Bank", "Acme Ltd"]
