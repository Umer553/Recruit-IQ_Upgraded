"""Defects #8 (score cap), #9, #10, #11, #12, #14: scoring, requirements, domains, decisions."""

from __future__ import annotations

import pytest
from fixtures import builders

from recruitiq import domains, scoring, semantic
from recruitiq.extraction import experience
from recruitiq.extraction.experience import ExperienceResult
from recruitiq.pipeline import summarize_decisions
from recruitiq.requirements import extract_required_experience_range, parse_requirements


def _exp(total_months: float, role: dict | None = None) -> ExperienceResult:
    return ExperienceResult(total_months=total_months, total_years=round(total_months / 12, 2),
                            role_experience=role or {}, date_ranges=[], blocks_found=1)


# ---------------------------------------------------------------------------
# Defect #9 - experience_score not monotonic, never 1.0 at ratio 1
# ---------------------------------------------------------------------------
def test_defect_09_experience_score_is_monotonic_and_capped():
    req = 36.0
    values = [scoring.experience_score(req * r / 100, req) for r in range(0, 301)]
    assert all(b >= a for a, b in zip(values, values[1:]))
    assert scoring.experience_score(req, req) == 1.0
    assert scoring.experience_score(req * 0.99, req) < 1.0
    assert scoring.experience_score(req * 3, req) == 1.0


def test_defect_09_single_implementation():
    assert not hasattr(experience, "experience_score")


# ---------------------------------------------------------------------------
# Defect #10 - "3-5 years" read as 5; "Founded 25 years ago" read as 25
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "jd, expected",
    [
        ("We want 3-5 years of experience in accounting.", (3.0, 5.0)),
        ("We want 3–5 years of relevant experience.", (3.0, 5.0)),
        ("Minimum of 4 years experience required.", (4.0, None)),
        ("At least two years of professional experience.", (2.0, None)),
        ("5+ years working in a similar role.", (5.0, None)),
        ("Experience of 6 years in audit.", (6.0, None)),
    ],
)
def test_defect_10_required_experience_range(jd, expected):
    assert extract_required_experience_range(jd) == expected


def test_defect_10_min_of_range_is_used():
    req = parse_requirements(builders.JD_ACCOUNTANT)
    assert (req.min_years, req.max_years, req.required_years) == (3.0, 5.0, 3.0)


def test_defect_10_unrelated_year_mentions_are_ignored():
    jd = "Founded 25 years ago, we are hiring an analyst who loves data."
    assert extract_required_experience_range(jd) is None
    req = parse_requirements(jd)
    assert req.years_source == "domain_default"
    assert req.required_years == domains.DOMAIN_CONFIGS[req.domain]["required_exp_years"]


# ---------------------------------------------------------------------------
# Defect #11 - semantic score only saw the first 1,500 characters
# ---------------------------------------------------------------------------
class _RecordingModel:
    def __init__(self):
        self.inputs: list[str] = []

    def encode(self, texts, **kwargs):
        import numpy as np

        if isinstance(texts, str):
            texts = [texts]
        self.inputs.extend(texts)
        return np.ones((len(texts), 4), dtype=float)


def test_defect_11_semantic_score_reads_the_whole_resume():
    pytest.importorskip("numpy")
    resume = ("header contact line " * 200) + " ZZTAILMARKER kubernetes expert"
    model = _RecordingModel()
    score = semantic.compute_semantic_score(resume, "kubernetes engineer", model=model)
    assert any("ZZTAILMARKER" in chunk for chunk in model.inputs)
    assert 0.0 <= score <= 1.0


def test_chunks_cover_every_word():
    text = " ".join(f"w{i}" for i in range(1000))
    chunks = semantic.chunk_text(text, max_words=180, overlap=30)
    assert {w for c in chunks for w in c.split()} == set(text.split())
    assert all(len(c.split()) <= 180 for c in chunks)


def test_semantic_is_off_by_default_and_weights_renormalise():
    req = parse_requirements(builders.JD_ML_ENGINEER)
    result = scoring.compute_match_score("Python developer", req, ["python"], _exp(48, {"ml_engineer": 48}))
    assert result["components"]["semantic"] is None
    assert "semantic" not in result["scoring_weights_used"]
    assert sum(result["scoring_weights_used"].values()) == pytest.approx(1.0)


def test_semantic_opt_in_without_the_extra_warns_instead_of_failing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_numpy(name, *args, **kwargs):
        if name in ("numpy", "sentence_transformers"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_numpy)
    req = parse_requirements(builders.JD_ML_ENGINEER)
    result = scoring.compute_match_score("Python", req, ["python"], _exp(48), use_semantic=True,
                                         jd_text=builders.JD_ML_ENGINEER)
    assert result["components"]["semantic"] is None
    assert any("semantic" in w for w in result["warnings"])


# ---------------------------------------------------------------------------
# Defect #8 (scoring side) - role weight capped the max score for some domains
# ---------------------------------------------------------------------------
def test_defect_08_general_domain_can_reach_full_score():
    req = parse_requirements("Requirements:\n- Excel\n- SQL\n- 2+ years of experience")
    assert req.domain == "general"
    result = scoring.compute_match_score("Excel and SQL analyst", req, ["excel", "sql"], _exp(60))
    assert result["components"]["role_exp"] is None  # not applicable, not zero
    assert result["final_score"] == pytest.approx(1.0)


def test_must_have_gaps_cost_more_than_nice_to_have_gaps():
    req = parse_requirements(builders.JD_ML_ENGINEER)
    full = {o for r in req.skills for o in r.options}
    assert [r.options for r in req.nice_to_have] == [["nlp", "computer vision"]]
    no_nice = full - {"nlp", "computer vision"}
    no_must = full - {"git"}  # nothing implies git
    s_no_nice = scoring.match_requirements(no_nice, req)["score"]
    s_no_must = scoring.match_requirements(no_must, req)["score"]
    assert s_no_nice > s_no_must


def test_or_group_is_met_by_either_option():
    req = parse_requirements(builders.JD_ML_ENGINEER)
    group = next(r for r in req.skills if set(r.options) == {"pytorch", "tensorflow"})
    assert group.kind == "must"
    items = scoring.match_requirements(["tensorflow"], req)["items"]
    item = next(i for i in items if i["options"] == group.options)
    assert item["status"] == "met" and item["matched_option"] == "tensorflow"


# ---------------------------------------------------------------------------
# Defect #12 - substring keyword matching mislabels domains
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("jd", [builders.JD_MARKETING, builders.JD_NURSE])
def test_defect_12_unrelated_jds_are_not_accountant(jd):
    assert domains.detect_domain(jd)[0] != "accountant"


def test_defect_12_real_domains_still_detected():
    assert domains.detect_domain(builders.JD_ACCOUNTANT)[0] == "accountant"
    assert domains.detect_domain(builders.JD_ML_ENGINEER)[0] == "ml_engineer"


# ---------------------------------------------------------------------------
# Defect #14 - summary counted "Hire", which no decision contained
# ---------------------------------------------------------------------------
def test_defect_14_decision_bands_are_neutral_and_countable():
    labels = [scoring.band_label(s) for s in (0.95, 0.65, 0.5, 0.1)]
    joined = " ".join(labels).lower()
    assert "reject" not in joined and "hire" not in joined
    assert [scoring.decision_band(s) for s in (0.95, 0.65, 0.5, 0.1)] == [
        "strong", "strong", "partial", "low",
    ]
    assert "human" in scoring.DECISION_NOTICE.lower()


def test_defect_14_summary_counts_each_band():
    class R:
        def __init__(self, s):
            self.band = scoring.decision_band(s)
            self.needs_review = False

    assert summarize_decisions([R(0.9), R(0.7), R(0.5), R(0.2)]) == {
        "strong": 2, "partial": 1, "low": 1, "needs_review": 0,
    }
