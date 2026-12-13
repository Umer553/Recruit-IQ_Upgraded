"""
domain_config.py
Built-in domain configs (scoring weights, core skills, default years) and
JD -> domain detection.

Detection is offline: whole-word keyword matching where job titles
("accountant", "machine learning engineer") count 3 points and topic words
("audit", "mlops") count 1. A domain needs at least 3 points and a clear lead
over the runner-up, otherwise the JD is "general".

The Anthropic-API fallback for unknown domains is an explicit opt-in
(``detect_domain(jd, allow_llm=True)``). It sends the JD text to
api.anthropic.com and reads ANTHROPIC_API_KEY only when called that way.
"""

from __future__ import annotations

import json
import logging
import os
import re

log = logging.getLogger(__name__)

# =========================================================
# BUILT-IN DOMAIN CONFIGS
# title_keywords: job titles (strong signal); keywords: topic words (weak)
# =========================================================
DOMAIN_CONFIGS = {
    "ml_engineer": {
        "title_keywords": [
            "machine learning engineer", "ml engineer", "ai engineer", "mlops engineer",
            "deep learning engineer", "computer vision engineer", "nlp engineer",
        ],
        "keywords": [
            "mlops", "deep learning", "neural network", "model deployment",
            "machine learning", "pytorch", "tensorflow",
        ],
        "scoring_weights": {"semantic": 0.20, "skills": 0.35, "total_exp": 0.15, "role_exp": 0.30},
        "core_skills": [
            "python", "pytorch", "tensorflow", "scikit-learn", "deep learning",
            "machine learning", "mlops", "transformers", "computer vision", "nlp",
            "docker", "kubernetes",
        ],
        "required_exp_years": 2,
    },
    "data_scientist": {
        "title_keywords": ["data scientist", "research scientist", "data analyst", "statistician"],
        "keywords": [
            "data science", "statistical analysis", "predictive modeling", "analytics",
            "a/b testing", "statistics",
        ],
        "scoring_weights": {"semantic": 0.25, "skills": 0.30, "total_exp": 0.20, "role_exp": 0.25},
        "core_skills": [
            "python", "r", "statistics", "machine learning", "pandas", "numpy", "tableau",
            "power bi", "sql", "data analysis", "feature engineering", "scikit-learn",
            "matplotlib",
        ],
        "required_exp_years": 2,
    },
    "data_engineer": {
        "title_keywords": ["data engineer", "etl developer", "analytics engineer", "big data engineer"],
        "keywords": [
            "etl", "data pipeline", "data warehouse", "big data", "apache spark", "airflow", "kafka",
        ],
        "scoring_weights": {"semantic": 0.20, "skills": 0.35, "total_exp": 0.20, "role_exp": 0.25},
        "core_skills": [
            "python", "sql", "apache spark", "kafka", "airflow", "etl", "aws", "azure", "gcp",
            "postgresql", "hadoop", "dbt", "data modeling", "docker",
        ],
        "required_exp_years": 2,
    },
    "software_engineer": {
        "title_keywords": [
            "software engineer", "software developer", "backend engineer", "backend developer",
            "frontend developer", "frontend engineer", "full stack developer",
            "full stack engineer", "web developer", "sde", "swe",
        ],
        "keywords": ["backend", "frontend", "full stack", "microservices", "rest api"],
        "scoring_weights": {"semantic": 0.20, "skills": 0.40, "total_exp": 0.15, "role_exp": 0.25},
        "core_skills": [
            "python", "java", "c++", "javascript", "typescript", "react", "node.js", "django",
            "fastapi", "sql", "docker", "git", "rest api", "microservices", "aws",
        ],
        "required_exp_years": 2,
    },
    "teacher": {
        "title_keywords": ["teacher", "lecturer", "professor", "instructor", "educator", "tutor"],
        "keywords": [
            "teaching", "curriculum", "classroom", "lesson planning", "student assessment",
            "pedagogy",
        ],
        "scoring_weights": {"semantic": 0.35, "skills": 0.20, "total_exp": 0.30, "role_exp": 0.15},
        "core_skills": [
            "curriculum development", "lesson planning", "classroom management",
            "student assessment", "e-learning", "lms", "moodle", "google classroom",
            "differentiated instruction", "pedagogy", "communication", "leadership", "research",
        ],
        "required_exp_years": 1,
    },
    "accountant": {
        "title_keywords": [
            "accountant", "chartered accountant", "auditor", "bookkeeper", "tax accountant",
            "financial controller",
        ],
        "keywords": [
            "accounting", "financial reporting", "taxation", "audit", "bookkeeping", "cpa",
            "acca", "balance sheet", "general ledger", "ifrs", "gaap",
        ],
        "scoring_weights": {"semantic": 0.25, "skills": 0.30, "total_exp": 0.25, "role_exp": 0.20},
        "core_skills": [
            "accounting", "taxation", "financial reporting", "audit", "excel", "quickbooks",
            "sap", "erp", "bookkeeping", "ifrs", "gaap", "payroll", "budgeting", "forecasting",
        ],
        "required_exp_years": 2,
    },
    "doctor": {
        "title_keywords": ["doctor", "physician", "medical officer", "surgeon", "general practitioner"],
        "keywords": [
            "mbbs", "clinical", "patient care", "hospital", "surgery", "diagnosis", "healthcare",
        ],
        "scoring_weights": {"semantic": 0.35, "skills": 0.20, "total_exp": 0.30, "role_exp": 0.15},
        "core_skills": [
            "patient care", "clinical diagnosis", "surgery", "emergency medicine",
            "pharmacology", "medical ethics", "electronic health records", "ehr", "research",
            "communication", "teamwork",
        ],
        "required_exp_years": 1,
    },
    "lawyer": {
        "title_keywords": ["lawyer", "attorney", "advocate", "legal counsel", "solicitor", "barrister"],
        "keywords": [
            "litigation", "corporate law", "llb", "bar admission", "admitted to the bar",
            "bar council", "legal research", "contract drafting",
        ],
        "scoring_weights": {"semantic": 0.35, "skills": 0.25, "total_exp": 0.25, "role_exp": 0.15},
        "core_skills": [
            "legal research", "litigation", "contract drafting", "corporate law",
            "intellectual property", "compliance", "negotiation", "communication",
            "critical thinking", "legal writing", "case management",
        ],
        "required_exp_years": 2,
    },
    "hr_manager": {
        "title_keywords": [
            "hr manager", "human resources manager", "hr generalist", "hr business partner",
            "recruiter", "talent acquisition specialist", "hr officer",
        ],
        "keywords": [
            "hr", "human resources", "talent acquisition", "recruitment", "employee relations",
            "performance management", "hris", "onboarding",
        ],
        "scoring_weights": {"semantic": 0.30, "skills": 0.25, "total_exp": 0.25, "role_exp": 0.20},
        "core_skills": [
            "recruitment", "talent acquisition", "payroll", "employee relations",
            "performance management", "hris", "onboarding", "training", "labor law",
            "communication", "excel", "conflict resolution",
        ],
        "required_exp_years": 2,
    },
    "graphic_designer": {
        "title_keywords": [
            "graphic designer", "visual designer", "ui designer", "ux designer",
            "creative designer", "brand designer", "product designer",
        ],
        "keywords": ["adobe", "figma", "illustrator", "photoshop", "typography", "branding"],
        "scoring_weights": {"semantic": 0.30, "skills": 0.35, "total_exp": 0.15, "role_exp": 0.20},
        "core_skills": [
            "adobe photoshop", "adobe illustrator", "figma", "canva", "typography", "branding",
            "ui design", "ux design", "color theory", "indesign", "motion graphics",
            "after effects",
        ],
        "required_exp_years": 1,
    },
    # Fallback
    "general": {
        "title_keywords": [],
        "keywords": [],
        "scoring_weights": {"semantic": 0.30, "skills": 0.30, "total_exp": 0.20, "role_exp": 0.20},
        "core_skills": [],
        "required_exp_years": 1,
    },
}

TITLE_POINTS = 3
TOPIC_POINTS = 1
MIN_SCORE = 3
MIN_LEAD = 2


def _contains(text_lower: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text_lower) is not None


def score_domains(jd_text: str) -> dict[str, int]:
    """Points per domain from whole-word keyword hits (each keyword counts once)."""
    jd_lower = jd_text.lower()
    scores = {}
    for domain, cfg in DOMAIN_CONFIGS.items():
        if domain == "general":
            continue
        pts = sum(TITLE_POINTS for kw in cfg["title_keywords"] if _contains(jd_lower, kw))
        pts += sum(TOPIC_POINTS for kw in cfg["keywords"] if _contains(jd_lower, kw))
        scores[domain] = pts
    return scores


def detect_domain_fast(jd_text: str) -> tuple[str, dict] | None:
    """(domain, config) when keyword evidence is clear, else None."""
    scores = score_domains(jd_text)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, best_pts), (_, second_pts) = ranked[0], ranked[1]
    if best_pts >= MIN_SCORE and best_pts - second_pts >= MIN_LEAD:
        log.info("Domain detected: %s (%d points)", best, best_pts)
        return best, DOMAIN_CONFIGS[best]
    return None


# =========================================================
# OPT-IN LLM FALLBACK (network)
# =========================================================
LLM_PROMPT = """
You are an HR domain classifier. Analyze this job description and return ONLY a JSON object.

Extract:
- domain: short snake_case job category (e.g. "civil_engineer", "nurse", "marketing_manager")
- core_skills: list of 8-12 most important skills for this role
- required_exp_years: minimum years of experience required (integer)
- scoring_weights: object with keys semantic, skills, total_exp, role_exp - all floats summing to 1.0

Rules:
- Return ONLY valid JSON, no explanation, no markdown

Job Description:
{jd_text}
"""

_LLM_CACHE: dict[str, dict] = {}
_WEIGHT_KEYS = ("semantic", "skills", "total_exp", "role_exp")


def detect_domain_llm(jd_text: str, model: str = "claude-haiku-4-5-20251001",
                      timeout: float = 15) -> tuple[str, dict]:
    """
    Asks the Anthropic API for a domain config. NETWORK CALL: sends the JD text.
    Falls back to 'general' on a missing key, non-200 status or invalid JSON.
    Never overwrites the built-in configs.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        log.warning("ANTHROPIC_API_KEY not set; using the general domain")
        return "general", DOMAIN_CONFIGS["general"]
    try:
        import requests

        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": model, "max_tokens": 500,
                  "messages": [{"role": "user", "content": LLM_PROMPT.format(jd_text=jd_text[:2000])}]},
            timeout=timeout,
        )
        if response.status_code != 200:
            log.warning("LLM domain detection HTTP %s; using general", response.status_code)
            return "general", DOMAIN_CONFIGS["general"]
        raw = response.json()["content"][0]["text"].strip()
        raw = re.sub(r"```(?:json)?", "", raw).strip()
        data = json.loads(raw)

        name = re.sub(r"[^a-z0-9_]", "_", str(data.get("domain", "general")).lower())[:40] or "general"
        weights = data.get("scoring_weights") or {}
        if set(weights) != set(_WEIGHT_KEYS) or not all(
                isinstance(v, (int, float)) and v >= 0 for v in weights.values()):
            weights = dict(DOMAIN_CONFIGS["general"]["scoring_weights"])
        total = sum(weights.values()) or 1.0
        years = data.get("required_exp_years", 1)
        config = {
            "title_keywords": [], "keywords": [],
            "scoring_weights": {k: round(weights[k] / total, 3) for k in _WEIGHT_KEYS},
            "core_skills": [str(s).lower() for s in data.get("core_skills", []) if isinstance(s, str)][:15],
            "required_exp_years": years if isinstance(years, (int, float)) and 0 <= years <= 40 else 1,
            "source": "llm",
        }
        if name in DOMAIN_CONFIGS:
            return name, DOMAIN_CONFIGS[name]
        _LLM_CACHE[name] = config
        return name, config
    except Exception as e:
        log.warning("LLM domain detection failed: %s; using general", e)
        return "general", DOMAIN_CONFIGS["general"]


# =========================================================
# MASTER DETECTOR - called once per JD
# =========================================================
def detect_domain(jd_text: str, allow_llm: bool = False) -> tuple[str, dict]:
    """Keyword detection; 'general' if unclear. ``allow_llm=True`` opts in to the API fallback."""
    result = detect_domain_fast(jd_text)
    if result:
        return result
    if allow_llm:
        return detect_domain_llm(jd_text)
    return "general", DOMAIN_CONFIGS["general"]


def get_domain_config(domain_name: str) -> dict:
    return DOMAIN_CONFIGS.get(domain_name) or _LLM_CACHE.get(domain_name) or DOMAIN_CONFIGS["general"]
