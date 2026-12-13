"""Defects #13, #17, #18: dropped resumes, network opt-in, repo hygiene."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import domain_config
import ner_extractor
import ranker
from fixtures import builders

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


# ---------------------------------------------------------------------------
# Defect #13 - undefined pdf_path silently dropped resumes with no name
# ---------------------------------------------------------------------------
def test_defect_13_resume_without_name_is_kept(fixture_files, today):
    name, cfg = domain_config.detect_domain(builders.JD_ACCOUNTANT)
    result = ranker.process_single_resume(
        file_path=fixture_files["txt"], jd_text=builders.JD_ACCOUNTANT,
        domain_name=name, domain_config=cfg, today=today,
    )
    assert result is not None
    assert result.name == "no_name_resume"
    assert result.needs_review is True
    assert result.total_exp_months == 72  # 01/2015-12/2018 (48) + 2019 to 2021 (24)


@pytest.mark.parametrize("key, expected", [
    ("single", "Ayesha Khan"), ("two_column", "Bilal Ahmed"),
    ("sidebar", "Sara Malik"), ("docx", "Daniel Okafor"),
])
def test_names_survive_correct_reading_order(fixture_files, today, key, expected):
    """With the sidebar read first, the first-line heuristic would pick 'IFRS';
    the largest-font line on page 1 is used as a name hint."""
    name, cfg = domain_config.detect_domain(builders.JD_ACCOUNTANT)
    result = ranker.score_resume(fixture_files[key], builders.JD_ACCOUNTANT, name, cfg, today=today)
    assert result.name == expected


def test_batch_ranks_every_fixture_and_reports_failures(fixture_files, today, tmp_path):
    folder = fixture_files["single"].parent
    (folder / "broken.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    try:
        results, failures = ranker.rank_resumes(
            builders.JD_ML_ENGINEER, folder, output_dir=tmp_path, today=today,
            return_failures=True,
        )
    finally:
        (folder / "broken.pdf").unlink()
    assert len(results) == 5
    assert [r.rank for r in results] == [1, 2, 3, 4, 5]
    assert results[0].name == "Bilal Ahmed"
    assert [f["file"] for f in failures] == ["broken.pdf"]
    exported = sorted(p.name.split("_")[0] for p in tmp_path.iterdir())
    assert exported == ["failures", "results", "results"]
    data = json.loads(next(tmp_path.glob("results_*.json")).read_text(encoding="utf-8"))
    assert len(data) == 5


# ---------------------------------------------------------------------------
# Defect #17 - resume text / JD sent to external APIs by default
# ---------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


@pytest.fixture
def record_posts(monkeypatch):
    calls = []

    def fake_post(url, *args, **kwargs):
        calls.append(url)
        return _FakeResponse(500, {"error": "boom"})

    import requests

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setenv("HF_API_TOKEN", "hf_test_token_not_real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    return calls


def test_defect_17_no_network_calls_by_default(record_posts):
    ner_extractor.extract_all_contact_info("Jane Roe\njane@example.com\nAnalyst")
    domain_config.detect_domain("We need someone great to join us.")
    assert record_posts == []


def test_defect_17_network_features_are_explicit_opt_in(record_posts):
    ner_extractor.extract_all_contact_info("Jane Roe\njane@example.com", use_bert=True)
    assert any("huggingface" in u for u in record_posts)
    name, cfg = domain_config.detect_domain("We need someone great to join us.", allow_llm=True)
    assert any("anthropic" in u for u in record_posts)
    # a non-200 response falls back cleanly instead of being parsed
    assert name == "general"


def test_defect_17_api_keys_not_read_at_import():
    source = (SRC / "ner_extractor.py").read_text(encoding="utf-8")
    assert not re.search(r"^_HF_TOKEN\s*=", source, re.MULTILINE)


# ---------------------------------------------------------------------------
# Defect #18 - no assertions, hardcoded paths, no LICENSE
# ---------------------------------------------------------------------------
def test_defect_18_no_hardcoded_local_paths():
    offenders = [
        p.name for p in SRC.rglob("*.py")
        if re.search(r"[A-Z]:\\\\|[A-Z]:\\[A-Za-z]", p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_defect_18_license_present():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
