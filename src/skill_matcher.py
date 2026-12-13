"""
skill_matcher.py
Skill matching: exact -> implied -> fuzzy -> (optional) semantic.

* Only the candidate side is expanded with implied skills. The JD's
  requirements are never inflated (a JD naming TensorFlow does not suddenly
  require Keras and NumPy).
* Matches that rely on an implication are reported as ``matched_implied`` so
  reports never claim the resume lists a skill it doesn't.
* The semantic layer needs the optional ``[semantic]`` extra and downloads a
  model on first use, so it is off unless ``semantic=True``. Embeddings are
  cached in memory only (no pickles, no directories created at import).
"""

from __future__ import annotations

import re
from functools import lru_cache

from rapidfuzz import fuzz, process

from information_extractor import extract_jd_terms, extract_skills

# =========================================================
# SKILL NORMALIZATION
# =========================================================
SKILL_ALIASES = {
    "scikit learn": "scikit-learn", "sklearn": "scikit-learn", "sk-learn": "scikit-learn",
    "tensor flow": "tensorflow", "py torch": "pytorch",
    "natural language processing": "nlp", "cv": "computer vision", "powerbi": "power bi",
    "ms excel": "excel", "node": "node.js", "nodejs": "node.js", "postgres": "postgresql",
    "aws sagemaker": "sagemaker", "huggingface": "hugging face", "hf": "hugging face",
    "gpt": "large language models", "llms": "large language models",
    "llm": "large language models", "ehr": "electronic health records",
    "tax": "taxation", "auditing": "audit",
}


def normalize_skill(skill: str) -> str:
    """Lowercase, strip version numbers, resolve aliases."""
    cleaned = re.sub(r"\b\d+\.\d+\b", "", skill.lower().strip()).strip()
    return SKILL_ALIASES.get(cleaned, cleaned)


# =========================================================
# JD SKILL EXTRACTOR
# =========================================================
def extract_jd_skills(jd_text: str) -> set:
    """Vocabulary skills in the JD plus tool-like terms from its requirement lines."""
    return {normalize_skill(s) for s in extract_skills(jd_text)} | extract_jd_terms(jd_text)


# =========================================================
# SKILL IMPLICATION GRAPH (candidate side only)
# =========================================================
SKILL_IMPLIES = {
    "tensorflow": {"python", "deep learning"},
    "pytorch": {"python", "deep learning"},
    "scikit-learn": {"python", "machine learning"},
    "pandas": {"python"},
    "keras": {"python", "deep learning"},
    "fastapi": {"python", "rest api"},
    "django": {"python", "rest api"},
    "flask": {"python", "rest api"},
    "kubernetes": {"docker"},
    "sagemaker": {"aws", "machine learning"},
    "dbt": {"sql"},
    "opencv": {"computer vision"},
    "hugging face": {"nlp", "transformers"},
    "react": {"javascript"},
    "postgresql": {"sql"},
    "mysql": {"sql"},
    "mongodb": {"nosql"},
    "mlflow": {"mlops"},
    "airflow": {"etl"},
    "quickbooks": {"bookkeeping"},
    "acls": {"bls"},
}


def expand_skills(skills: set) -> set:
    expanded = set(skills)
    for skill in list(skills):
        expanded.update(SKILL_IMPLIES.get(normalize_skill(skill), set()))
    return expanded


# =========================================================
# OPTIONAL SEMANTIC LAYER
# =========================================================
@lru_cache(maxsize=4096)
def get_cached_embedding(text: str):
    from matcher import get_model

    return get_model().encode(text.lower(), convert_to_tensor=True)


def _semantic_available() -> bool:
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        return False
    return True


# =========================================================
# MATCHING
# =========================================================
WEIGHTS = {
    "exact": (1.00, 1.20),     # (normal, core skill)
    "implied": (0.75, 0.85),
    "fuzzy": (0.90, 1.10),
    "semantic": (0.75, 0.85),
}


def match_skills(
    candidate_skills: list,
    jd_skills: set,
    domain_config: dict | None = None,
    fuzzy_threshold: int = 85,
    semantic_threshold: float = 0.72,
    semantic: bool = False,
) -> dict:
    """Returns a 0..1 score plus the full breakdown."""
    if not jd_skills:
        return _empty_match_result()

    core = {normalize_skill(s) for s in (domain_config or {}).get("core_skills", [])}
    cand = {normalize_skill(s) for s in candidate_skills}
    cand_implied = expand_skills(cand) - cand
    jd = sorted({normalize_skill(s) for s in jd_skills})

    use_semantic = semantic and _semantic_available() and bool(cand)
    buckets = {"exact": [], "implied": [], "fuzzy": [], "semantic": []}
    missing = []

    for skill in jd:
        if skill in cand:
            buckets["exact"].append(skill)
            continue
        if skill in cand_implied:
            buckets["implied"].append(skill)
            continue
        best = process.extractOne(skill, cand, scorer=fuzz.token_sort_ratio) if cand else None
        if best and best[1] >= fuzzy_threshold:
            buckets["fuzzy"].append(skill)
            continue
        if use_semantic:
            from sentence_transformers import util as st_util

            jd_emb = get_cached_embedding(skill)
            sim = max(st_util.cos_sim(jd_emb, get_cached_embedding(c)).item() for c in cand)
            if sim >= semantic_threshold:
                buckets["semantic"].append(skill)
                continue
        missing.append(skill)

    weighted = sum(
        WEIGHTS[kind][1 if s in core else 0] for kind, skills in buckets.items() for s in skills
    )
    score = min(round(weighted / len(jd), 4), 1.0)

    return {
        "score": score,
        "matched_exact": buckets["exact"],
        "matched_implied": buckets["implied"],
        "matched_fuzzy": buckets["fuzzy"],
        "matched_semantic": buckets["semantic"],
        "missing_skills": missing,
        "total_jd_skills": len(jd),
        "total_matched": sum(len(v) for v in buckets.values()),
        "match_breakdown": {**{k: len(v) for k, v in buckets.items()}, "missing": len(missing)},
    }


def _empty_match_result() -> dict:
    return {
        "score": 0.0, "matched_exact": [], "matched_implied": [], "matched_fuzzy": [],
        "matched_semantic": [], "missing_skills": [], "total_jd_skills": 0,
        "total_matched": 0, "match_breakdown": {},
    }
