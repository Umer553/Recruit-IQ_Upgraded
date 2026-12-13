"""
matcher.py
Domain-aware match score between a resume and a job description.

Components (each 0..1, or None when not applicable):
  semantic   - optional; needs the [semantic] extra and downloads a model, so
               it only runs with use_semantic=True
  skills     - exact / implied / fuzzy skill matching
  total_exp  - total months vs the JD's minimum years
  role_exp   - months in roles matching the detected domain; None when the
               domain has no role taxonomy (e.g. "general")
Weights of components that are None are redistributed proportionally, so a
perfect candidate can always reach 1.0.
"""

from __future__ import annotations

import logging
import re

from domain_config import detect_domain
from experience_extractor import ROLE_TAXONOMY, ExperienceResult, experience_score
from information_extractor import extract_skills
from skill_matcher import extract_jd_skills, match_skills

__all__ = [
    "experience_score", "compute_match_score", "compute_semantic_score", "chunk_text",
    "extract_required_experience", "extract_required_experience_range",
    "hiring_decision", "decision_band", "DECISION_NOTICE", "BAND_THRESHOLDS",
]

log = logging.getLogger(__name__)

# =========================================================
# OPTIONAL EMBEDDING MODEL (lazy; downloads on first use)
# =========================================================
_model = None
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(MODEL_NAME)
    return _model


# =========================================================
# SEMANTIC SIMILARITY - whole resume, chunked
# =========================================================
def chunk_text(text: str, max_words: int = 180, overlap: int = 30) -> list[str]:
    """Overlapping word windows that together cover the whole text.
    180 words stays under MiniLM's 256 word-piece limit for typical English."""
    words = text.split()
    if not words:
        return []
    step = max(1, max_words - overlap)
    chunks = []
    for start in range(0, len(words), step):
        chunks.append(" ".join(words[start:start + max_words]))
        if start + max_words >= len(words):
            break
    return chunks


def compute_semantic_score(resume_text: str, jd_text: str, model=None, top_k: int = 3) -> float:
    """
    Mean cosine similarity of the top-k resume chunks against the JD (the JD's
    chunk embeddings are averaged). Raw cosine, clipped to 0..1. Calibration of
    this value into decision bands is deferred to the evaluation harness.
    """
    import numpy as np

    model = model or get_model()
    r_chunks = chunk_text(resume_text)
    j_chunks = chunk_text(jd_text)
    if not r_chunks or not j_chunks:
        return 0.0

    def unit(m):
        m = np.asarray(m, dtype=float)
        if m.ndim == 1:
            m = m[None, :]
        norms = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(norms == 0, 1, norms)

    r = unit(model.encode(r_chunks))
    j = unit(unit(model.encode(j_chunks)).mean(axis=0))[0]
    sims = np.sort(r @ j)[::-1][:top_k]
    return round(float(max(0.0, min(1.0, sims.mean()))), 4)


# =========================================================
# EXPERIENCE REQUIREMENT
# =========================================================
_NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
}
_NUM = r"(\d+(?:\.\d+)?|" + "|".join(_NUM_WORDS) + r")"
_YEARS = r"\s*\+?\s*(?:years?|yrs?)\b"
_RANGE_RE = re.compile(r"(?<![\w.])" + _NUM + r"\s*\+?\s*(?:-|–|—|to)\s*" + _NUM + _YEARS, re.IGNORECASE)
_SINGLE_RE = re.compile(r"(?<![\w.\-–])" + _NUM + _YEARS, re.IGNORECASE)
_CONTEXT_WORDS = re.compile(
    r"\b(experience|exp|working|work|professional|relevant|related|post[- ]qualification|"
    r"pqe|hands[- ]on|role|position|background)\b",
    re.IGNORECASE,
)
_EXCLUDE_AFTER = re.compile(r"^\s*(ago|old|of age|in business|of history|history|anniversary)\b",
                            re.IGNORECASE)


def _num(token: str) -> float:
    token = token.lower()
    return float(_NUM_WORDS.get(token, token))


def _has_context(text: str, start: int, end: int) -> bool:
    if _EXCLUDE_AFTER.match(text[end:end + 20]):
        return False
    before = re.split(r"[.\n;!?]", text[max(0, start - 40):start])[-1]
    after = re.split(r"[.\n;!?]", text[end:end + 60])[0]
    return bool(_CONTEXT_WORDS.search(before) or _CONTEXT_WORDS.search(after))


def extract_required_experience_range(jd_text: str) -> tuple[float, float | None] | None:
    """
    (min_years, max_years or None) for the first years-of-experience requirement,
    e.g. "3-5 years of experience" -> (3.0, 5.0). Mentions without experience
    context ("founded 25 years ago") are ignored. None if nothing qualifies.
    """
    candidates = []
    for m in _RANGE_RE.finditer(jd_text):
        if _has_context(jd_text, m.start(), m.end()):
            candidates.append((m.start(), (_num(m.group(1)), _num(m.group(2)))))
    taken = [(m.start(), m.end()) for m in _RANGE_RE.finditer(jd_text)]
    for m in _SINGLE_RE.finditer(jd_text):
        if any(s <= m.start() < e for s, e in taken):
            continue
        if _has_context(jd_text, m.start(), m.end()):
            candidates.append((m.start(), (_num(m.group(1)), None)))
    if not candidates:
        return None
    lo, hi = min(candidates)[1]
    if hi is not None and hi < lo:
        lo, hi = hi, lo
    return lo, hi


def extract_required_experience(jd_text: str, domain_config: dict | None = None) -> float:
    """Minimum required years; falls back to the domain default, then 1.0."""
    found = extract_required_experience_range(jd_text)
    if found:
        return found[0]
    if domain_config:
        return float(domain_config.get("required_exp_years", 1))
    return 1.0


# =========================================================
# MASTER SCORING FUNCTION
# =========================================================
def compute_match_score(
    resume_text: str,
    jd_text: str,
    candidate_skills: list,
    exp_result: ExperienceResult,
    domain_name: str | None = None,
    domain_config: dict | None = None,
    use_semantic: bool = False,
    semantic_model=None,
) -> dict:
    """Final domain-aware score, 0..1, with every component and the weights used."""
    if domain_config is None:
        domain_name, domain_config = detect_domain(jd_text)

    warnings: list[str] = []

    # 1. Semantic (opt-in)
    semantic_score = None
    if use_semantic:
        try:
            semantic_score = compute_semantic_score(resume_text, jd_text, model=semantic_model)
        except ImportError:
            warnings.append("semantic scoring skipped: install the [semantic] extra")
        except Exception as e:  # model download / load failure
            warnings.append(f"semantic scoring skipped: {e}")

    # 2. Skills - also look for JD-specific terms in the resume text
    jd_skills = extract_jd_skills(jd_text)
    cand_skills = set(candidate_skills) | set(extract_skills(resume_text, extra_terms=jd_skills))
    skill_result = match_skills(cand_skills, jd_skills, domain_config=domain_config,
                                semantic=use_semantic and semantic_score is not None)
    skill_score = skill_result["score"] if jd_skills else None
    if not jd_skills:
        warnings.append("no skills recognised in the job description")

    # 3. Total experience
    exp_range = extract_required_experience_range(jd_text)
    required_years = exp_range[0] if exp_range else float(domain_config.get("required_exp_years", 1))
    required_months = required_years * 12
    total_exp_score = experience_score(exp_result.total_months, required_months)

    # 4. Role experience - only where the domain has a role taxonomy
    if domain_name in ROLE_TAXONOMY:
        role_months = exp_result.role_experience.get(domain_name, 0.0)
        role_exp_score = experience_score(role_months, required_months)
    else:
        role_months, role_exp_score = None, None

    # 5. Weighted final score over the components that apply
    components = {
        "semantic": semantic_score, "skills": skill_score,
        "total_exp": total_exp_score, "role_exp": role_exp_score,
    }
    base = domain_config["scoring_weights"]
    active = {k: base[k] for k, v in components.items() if v is not None and base.get(k, 0) > 0}
    total_w = sum(active.values()) or 1.0
    weights = {k: round(w / total_w, 4) for k, w in active.items()}
    final_score = sum(weights[k] * components[k] for k in weights)
    final_score = round(min(max(final_score, 0.0), 1.0), 4)

    return {
        "final_score": final_score,
        "semantic_score": semantic_score,
        "skill_score": skill_score,
        "total_exp_score": round(total_exp_score, 4),
        "role_exp_score": role_exp_score,
        "total_exp_years": exp_result.total_years,
        "total_exp_months": exp_result.total_months,
        "role_exp_months": role_months,
        "required_exp_years": required_years,
        "required_exp_range": exp_range,
        "matched_skills": sorted(skill_result["matched_exact"] + skill_result["matched_fuzzy"]),
        "implied_skills": skill_result["matched_implied"],
        "semantic_skills": skill_result["matched_semantic"],
        "missing_skills": skill_result["missing_skills"],
        "skill_breakdown": skill_result["match_breakdown"],
        "domain": domain_name,
        "scoring_weights_used": weights,
        "warnings": warnings,
    }


# =========================================================
# DECISION BANDS (decision support only)
# =========================================================
# PROVISIONAL: these are the original 0.60 / 0.42 cut-offs. They will be
# replaced by thresholds measured in the evaluation harness (Phase 3).
BAND_THRESHOLDS = {"strong": 0.60, "partial": 0.42}

BAND_LABELS = {
    "strong": "Strong match on stated requirements",
    "partial": "Partial match",
    "low": "Low match - review manually",
}

DECISION_NOTICE = (
    "Decision support only: scores reflect the stated requirements and the text "
    "extracted from each resume. A human reviewer makes every hiring decision."
)


def decision_band(final_score: float) -> str:
    if final_score >= BAND_THRESHOLDS["strong"]:
        return "strong"
    if final_score >= BAND_THRESHOLDS["partial"]:
        return "partial"
    return "low"


def hiring_decision(final_score: float) -> str:
    """Neutral band label for a score (kept under its old name for compatibility)."""
    return BAND_LABELS[decision_band(final_score)]
