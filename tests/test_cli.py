"""The `recruitiq` command line, end to end and offline."""

from __future__ import annotations

import json

from fixtures import builders

from recruitiq.cli import main


def _jd(tmp_path, text=builders.JD_ACCOUNTANT):
    path = tmp_path / "jd.txt"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_screen_writes_results_and_audit(fixture_files, tmp_path, capsys):
    out = tmp_path / "out"
    code = main(["screen", "--jd", _jd(tmp_path), "--resumes", str(fixture_files["single"].parent),
                 "--out", str(out), "--format", "json,csv,md", "--today", "2026-12-15"])
    assert code == 0
    names = sorted(p.name.split("_")[0] for p in out.iterdir())
    assert names == ["audit", "report", "results", "results"]
    printed = capsys.readouterr().out
    assert printed.splitlines()[1].startswith("#1   Sara Malik")
    assert "A human reviewer makes every hiring decision." in printed

    audit = json.loads(next(out.glob("audit_*.json")).read_text(encoding="utf-8"))
    assert audit["settings"]["today"] == "2026-12-15"
    assert audit["network_features_enabled"] == []
    assert len(audit["inputs"]) == 5 and all(len(i["sha256"]) == 64 for i in audit["inputs"])


def test_screen_overrides_are_recorded(fixture_files, tmp_path):
    out = tmp_path / "out"
    main(["screen", "--jd", _jd(tmp_path), "--resumes", str(fixture_files["sidebar"]),
          "--out", str(out), "--must", "xero", "--min-years", "8", "--quiet", "--today", "2026-12-15"])
    audit = json.loads(next(out.glob("audit_*.json")).read_text(encoding="utf-8"))
    req = audit["requirements"]
    assert req["overrides"] == {"must": ["xero"], "min_years": 8.0}
    assert req["years_source"] == "override" and req["required_years_used"] == 8.0
    assert {"options": ["xero"], "kind": "must", "source_line": "override"} in req["must_have"]


def test_requirements_command(tmp_path, capsys):
    assert main(["requirements", "--jd", _jd(tmp_path, builders.JD_ML_ENGINEER)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["domain"] == "ml_engineer"
    assert {"options": ["pytorch", "tensorflow"], "kind": "must",
            "source_line": "Strong Python and PyTorch or TensorFlow"} in data["must_have"]
    assert [r["options"] for r in data["nice_to_have"]] == [["nlp", "computer vision"]]
    assert (data["min_years"], data["max_years"]) == (3.0, None)


def test_parse_and_doctor_commands(fixture_files, capsys):
    assert main(["parse", str(fixture_files["two_column"]), "--json", "--today", "2026-12-15"]) == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["layouts"] == ["columns"] and parsed["experience_months"] == 103
    assert main(["doctor"]) == 0
    assert "ocr_pdf" in json.loads(capsys.readouterr().out)


def test_missing_resume_folder_is_a_clean_error(tmp_path, capsys):
    code = main(["screen", "--jd", _jd(tmp_path), "--resumes", str(tmp_path / "nope"),
                 "--out", str(tmp_path / "o")])
    assert code == 2
    assert "not found" in capsys.readouterr().err
