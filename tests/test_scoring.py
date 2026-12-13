"""Defects #8 (score cap), #9, #10, #11, #12, #14: scoring, requirements, domains, decisions."""

from __future__ import annotations

import pytest

import domain_config
import experience_extractor
import matcher
from experience_extractor import ExperienceResult
from fixtures import builders


def _exp(total_months: float, role: dict | None = None) -> ExperienceResult:
    return ExperienceResult(
        total_months=total_months,
        total_years=round(total_months / 12, 2),
        role_experience=role or {},
        date_ranges=[],
        blocks_found=1,
    )


# ---------------------------------------------------------------------------
# Defect #9 - experience_score not monotonic, never reaches 1.0 at ratio 1
# ---------------------------------------------------------------------------
def test_defect_09_experience_score_is_monotonic_and_capped():
    req = 36.0
    values = [matcher.experience_score(req * r / 100, req) for r in range(0, 301)]
    assert all(b >= a for a, b in zip(values, values[1:]))
    assert matcher.experience_score(req, req) == 1.0
    assert matcher.experience_score(req * 0.99, req) < 1.0
    assert matcher.experience_score(req * 3, req) == 1.0


def test_defect_09_single_implementation():
    assert matcher.experience_score is experience_extractor.experience_score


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
    assert matcher.extract_required_experience_range(jd) == expected


def test_defect_10_min_of_range_is_used():
    assert matcher.extract_required_experience("3-5 years of experience") == 3.0


def test_defect_10_unrelated_year_mentions_are_ignored():
    jd = "Founded 25 years ago, we are hiring an analyst who loves data."
    assert matcher.extract_required_experience_range(jd) is None
    assert matcher.extract_required_experience(jd, {"required_exp_years": 2}) == 2.0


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
    score = matcher.compute_semantic_score(resume, "kubernetes engineer", model=model)
    assert any("ZZTAILMARKER" in chunk for chunk in model.inputs)
    assert 0.0 <= score <= 1.0


def test_chunks_cover_every_word():
    text = " ".join(f"w{i}" for i in range(1000))
    chunks = matcher.chunk_text(text, max_words=180, overlap=30)
    covered = {w for c in chunks for w in c.split()}
    assert covered == set(text.split())
    assert all(len(c.split()) <= 180 for c in chunks)


def test_semantic_is_off_by_default_and_weights_renormalise():
    result = matcher.compute_match_score(
        resume_text="Python developer",
        jd_text=builders.JD_ML_ENGINEER,
        candidate_skills=["python"],
        exp_result=_exp(48, {"ml_engineer": 48}),
        domain_name="ml_engineer",
        domain_config=domain_config.DOMAIN_CONFIGS["ml_engineer"],
    )
    assert result["semantic_score"] is None
    assert "semantic" not in result["scoring_weights_used"]
    assert sum(result["scoring_weights_used"].values()) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Defect #8 (scoring side) - role weight capped the max score for some domains
# ---------------------------------------------------------------------------
def test_defect_08_general_domain_can_reach_full_score():
    jd = "Requirements:\n- Excel\n- SQL\n- 2+ years of experience"
    result = matcher.compute_match_score(
        resume_text="Excel and SQL analyst",
        jd_text=jd,
        candidate_skills=["excel", "sql"],
        exp_result=_exp(60),
        domain_name="general",
        domain_config=domain_config.DOMAIN_CONFIGS["general"],
    )
    assert result["role_exp_score"] is None  # not applicable, not zero
    assert result["final_score"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Defect #12 - substring keyword matching mislabels domains
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("jd", [builders.JD_MARKETING, builders.JD_NURSE])
def test_defect_12_unrelated_jds_are_not_accountant(jd):
    name, _ = domain_config.detect_domain(jd)
    assert name != "accountant"


def test_defect_12_real_domains_still_detected():
    assert domain_config.detect_domain(builders.JD_ACCOUNTANT)[0] == "accountant"
    assert domain_config.detect_domain(builders.JD_ML_ENGINEER)[0] == "ml_engineer"


# ---------------------------------------------------------------------------
# Defect #14 - summary counted "Hire", which no decision contained
# ---------------------------------------------------------------------------
def test_defect_14_decision_bands_are_neutral_and_countable():
    labels = [matcher.hiring_decision(s) for s in (0.95, 0.65, 0.5, 0.1)]
    joined = " ".join(labels).lower()
    assert "reject" not in joined and "hire" not in joined
    assert [matcher.decision_band(s) for s in (0.95, 0.65, 0.5, 0.1)] == [
        "strong", "strong", "partial", "low",
    ]
    assert "human" in matcher.DECISION_NOTICE.lower()


def test_defect_14_summary_counts_each_band():
    import ranker

    class R:
        def __init__(self, s):
            self.final_score = s
            self.decision = matcher.hiring_decision(s)
            self.band = matcher.decision_band(s)
            self.needs_review = False

    counts = ranker.summarize_decisions([R(0.9), R(0.7), R(0.5), R(0.2)])
    assert counts == {"strong": 2, "partial": 1, "low": 1, "needs_review": 0}
