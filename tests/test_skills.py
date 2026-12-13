"""Defects #4, #5, #15, #16: skill extraction and matching."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pdf_parser
from fixtures import builders
from information_extractor import extract_skills
from skill_matcher import extract_jd_skills, match_skills

SRC = Path(__file__).resolve().parent.parent / "src"


# ---------------------------------------------------------------------------
# Defect #4 - C++ and C# never matched
# ---------------------------------------------------------------------------
def test_defect_04_cpp_and_csharp_are_found():
    skills = extract_skills("Languages: Python, C++, C# and SQL.")
    assert {"c++", "c#", "python", "sql"} <= set(skills)


def test_defect_04_single_letter_r_is_not_a_false_positive():
    assert "r" not in extract_skills("Led R&D for the pharmacy team. Mr. Smith's report.")
    assert "r" in extract_skills("Skills: Python, R, SQL")


def test_defect_04_cpp_found_in_pdf_resume(fixture_files):
    parsed = pdf_parser.extract_text_from_pdf(fixture_files["single"])
    assert {"c++", "c#"} <= set(extract_skills(parsed.text))


# ---------------------------------------------------------------------------
# Defect #5 - JD skills limited to a fixed, mostly-tech vocabulary
# ---------------------------------------------------------------------------
def test_defect_05_accountant_jd_skills():
    skills = extract_jd_skills(builders.JD_ACCOUNTANT)
    assert {"ifrs", "gaap", "quickbooks", "sap", "payroll", "audit", "taxation"} <= skills


def test_defect_05_unknown_tools_in_jd_are_still_matched_in_resume():
    jd = "Requirements:\n- Experience with Xero and NetSuite\n- Month-end close"
    jd_skills = extract_jd_skills(jd)
    assert {"xero", "netsuite"} <= jd_skills
    resume = "Accountant. Ran month-end close in Xero for 40 clients."
    found = set(extract_skills(resume, extra_terms=jd_skills))
    assert "xero" in found and "netsuite" not in found


def test_defect_05_accountant_resume_matches_jd(fixture_files):
    parsed = pdf_parser.extract_text_from_pdf(fixture_files["sidebar"])
    jd_skills = extract_jd_skills(builders.JD_ACCOUNTANT)
    cand = extract_skills(parsed.text, extra_terms=jd_skills)
    result = match_skills(cand, jd_skills)
    assert result["score"] >= 0.6
    assert {"ifrs", "gaap", "quickbooks", "sap", "payroll", "audit"} <= set(result["matched_exact"])


# ---------------------------------------------------------------------------
# Defect #15 - implied skills added to the JD side
# ---------------------------------------------------------------------------
def test_defect_15_jd_side_is_not_expanded():
    result = match_skills(["tensorflow"], {"tensorflow"})
    assert result["total_jd_skills"] == 1
    assert result["score"] == 1.0
    assert result["missing_skills"] == []


def test_implied_matches_are_reported_separately():
    result = match_skills(["pandas"], {"python", "pandas"})
    assert result["matched_exact"] == ["pandas"]
    assert result["matched_implied"] == ["python"]


# ---------------------------------------------------------------------------
# Defect #16 - cache dir created at import time; pickle cache
# ---------------------------------------------------------------------------
def test_defect_16_import_does_not_create_cache_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import skill_matcher

    importlib.reload(skill_matcher)
    assert os.listdir(tmp_path) == []


def test_defect_16_no_pickle():
    import re

    source = (SRC / "skill_matcher.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(?:import|from)\s+pickle|pickle\.(?:load|dump)", source, re.M)


def test_matching_works_without_sentence_transformers():
    """Exact/fuzzy layers must not require the optional semantic extra."""
    result = match_skills(["scikit learn", "docker"], {"scikit-learn", "kubernetes"})
    assert "scikit-learn" in result["matched_exact"] + result["matched_fuzzy"]
    assert result["missing_skills"] == ["kubernetes"]
