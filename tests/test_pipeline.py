"""Defects #13, #17, #18 plus the pipeline, exports and audit record."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fixtures import builders

from recruitiq import Settings, domains, screen
from recruitiq.audit import build_audit_record
from recruitiq.export import write_outputs
from recruitiq.extraction import contact
from recruitiq.parsing import extract_text
from recruitiq.pipeline import score_resume, sha256_file
from recruitiq.requirements import parse_requirements

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "recruitiq"


# ---------------------------------------------------------------------------
# Defect #13 - undefined pdf_path silently dropped resumes with no name
# ---------------------------------------------------------------------------
def test_defect_13_resume_without_name_is_kept(fixture_files, today):
    req = parse_requirements(builders.JD_ACCOUNTANT)
    result = score_resume(fixture_files["txt"], req, Settings(today=today))
    assert result.name == "no_name_resume"
    assert result.name_source == "failed"
    assert result.needs_review is True
    assert result.total_exp_months == 72  # 01/2015-12/2018 (48) + 2019 to 2021 (24)


@pytest.mark.parametrize("key, expected", [
    ("single", "Ayesha Khan"), ("two_column", "Bilal Ahmed"),
    ("sidebar", "Sara Malik"), ("docx", "Daniel Okafor"),
])
def test_names_survive_correct_reading_order(fixture_files, today, key, expected):
    """With the sidebar read first, the first-line heuristic would pick 'IFRS';
    the largest-font line on page 1 is used as a name hint."""
    req = parse_requirements(builders.JD_ACCOUNTANT)
    assert score_resume(fixture_files[key], req, Settings(today=today)).name == expected


@pytest.fixture
def run_with_broken_file(fixture_files, today):
    folder = fixture_files["single"].parent
    broken = folder / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 not really a pdf")
    try:
        yield screen(builders.JD_ML_ENGINEER, folder, Settings(today=today))
    finally:
        broken.unlink()


def test_screen_ranks_every_fixture_and_reports_failures(run_with_broken_file):
    run = run_with_broken_file
    assert [r.rank for r in run.results] == [1, 2, 3, 4, 5]
    assert run.results[0].name == "Bilal Ahmed"
    assert run.results[0].band == "strong"
    assert [f["file"] for f in run.failures] == ["broken.pdf"]
    assert len(run.inputs) == 6  # every file is hashed, including the failure


def test_reasons_quote_the_resume(fixture_files, today):
    req = parse_requirements(builders.JD_ACCOUNTANT)
    r = score_resume(fixture_files["sidebar"], req, Settings(today=today))
    assert 3 <= len(r.reasons) <= 5
    quotes = [re.search(r'"(.+)"', x).group(1) for x in r.reasons if '"' in x]
    parsed_lines = {ln.strip() for ln in extract_text(fixture_files["sidebar"]).text.splitlines()}
    assert quotes and all(q in parsed_lines for q in quotes)
    assert not any("missing" in x.lower() for x in r.reasons)


def test_exports_and_audit_record(run_with_broken_file, tmp_path):
    run = run_with_broken_file
    outputs = write_outputs(run, tmp_path, ["json", "csv", "md"], stamp="T")
    assert {p.name for p in outputs.values()} == {
        "results_T.json", "results_T.csv", "report_T.md", "failures_T.json"}
    data = json.loads((tmp_path / "results_T.json").read_text(encoding="utf-8"))
    assert data["notice"].startswith("Decision support only")
    assert len(data["candidates"]) == 5
    assert (tmp_path / "report_T.md").read_text(encoding="utf-8").rstrip().endswith(
        "A human reviewer makes every hiring decision.")

    record = build_audit_record(run, outputs)
    assert record["job_description_sha256"] == run.jd_sha256
    assert record["network_features_enabled"] == []
    assert {o["file"] for o in record["outputs"]} == {p.name for p in outputs.values()}
    assert all(o["sha256"] == sha256_file(tmp_path / o["file"]) for o in record["outputs"])
    assert "Bilal" not in json.dumps(record)  # the audit record holds no names


def test_blind_mode_hides_identities(fixture_files, today, tmp_path):
    run = screen(builders.JD_ACCOUNTANT, fixture_files["single"].parent,
                 Settings(today=today, blind=True))
    outputs = write_outputs(run, tmp_path, ["json", "csv", "md"], blind=True, stamp="B")
    for kind in ("json", "csv", "md"):
        text = outputs[kind].read_text(encoding="utf-8")
        for secret in ("Sara", "Malik", "Bilal", "Ayesha", "example.com", "sidebar.pdf"):
            assert secret not in text, (kind, secret)
    mapping = json.loads(outputs["identity_map"].read_text(encoding="utf-8"))
    assert mapping["C001"]["name"] == "Sara Malik"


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
    requests = pytest.importorskip("requests")
    calls = []

    def fake_post(url, *args, **kwargs):
        calls.append(url)
        return _FakeResponse(500, {"error": "boom"})

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setenv("HF_API_TOKEN", "hf_test_token_not_real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    return calls


def test_defect_17_no_network_calls_by_default(record_posts, fixture_files, today):
    contact.extract_contact_info("Jane Roe\njane@example.com\nAnalyst")
    domains.detect_domain("We need someone great to join us.")
    screen(builders.JD_ACCOUNTANT, fixture_files["single"].parent, Settings(today=today))
    assert record_posts == []


def test_defect_17_network_features_are_explicit_opt_in(record_posts):
    contact.extract_contact_info("Jane Roe\njane@example.com", use_bert=True)
    assert any("huggingface" in u for u in record_posts)
    name, _ = domains.detect_domain("We need someone great to join us.", allow_llm=True)
    assert any("anthropic" in u for u in record_posts)
    assert name == "general"  # a non-200 response falls back cleanly


def test_defect_17_api_keys_not_read_at_import():
    for path in SRC.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^\w+\s*=\s*os\.environ", source, re.MULTILINE), path.name


def test_core_import_pulls_in_no_network_or_ml_libraries():
    import subprocess
    import sys

    code = ("import sys, recruitiq, recruitiq.cli, recruitiq.export, recruitiq.audit; "
            "bad = [m for m in ('requests', 'torch', 'sentence_transformers', 'spacy', 'dotenv', "
            "'urllib3') if m in sys.modules]; print(bad)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"


# ---------------------------------------------------------------------------
# Defect #18 - no assertions, hardcoded paths, no LICENSE
# ---------------------------------------------------------------------------
def test_defect_18_no_hardcoded_local_paths():
    offenders = [p.name for p in SRC.rglob("*.py")
                 if re.search(r"[A-Z]:\\\\|[A-Z]:\\[A-Za-z]", p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_defect_18_license_present():
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


def test_blind_redaction_matches_whole_words_only():
    """A short name token must not be redacted inside other words ("Ali" in "quality")."""
    from dataclasses import fields

    from recruitiq.export import _redactor
    from recruitiq.pipeline import CandidateResult

    values = {f.name: None for f in fields(CandidateResult)}
    values.update(name="Ali Khan", name_source="layout_title", file="cv.pdf")
    redact = _redactor(CandidateResult(**values))
    assert redact("Ali Khan led quality audits; Ali's team") == \
        "[redacted] [redacted] led quality audits; [redacted]'s team"
