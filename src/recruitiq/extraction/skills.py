"""
Skill extraction and matching.

* Vocabulary covers tech and non-tech roles (accounting, healthcare, legal,
  HR, design, marketing, general business) plus every domain's core skills.
* Job descriptions also contribute their own tool-like terms (CamelCase
  names, acronyms, capitalised names after "with/in/using"), which are then
  looked for in resumes.
* Boundaries work for C++, C#, .NET and single letters such as R.
* Implied skills (pandas -> python) apply to the candidate side only and are
  reported separately; the semantic layer is optional and in-memory cached.
"""

from __future__ import annotations

import re
from functools import lru_cache

from rapidfuzz import fuzz, process

# ---------------------------------------------------------------------------
# Vocabulary
# ---------------------------------------------------------------------------
COMMON_SKILLS = {
    # Languages
    "python", "java", "c++", "c#", "r", "scala", "julia", "rust", "kotlin", "swift",
    "javascript", "typescript", "bash", "matlab", "php", "ruby", "html", "css",
    # ML / AI
    "machine learning", "deep learning", "nlp", "computer vision", "reinforcement learning",
    "transfer learning", "generative ai", "large language models", "statistics",
    # Frameworks
    "tensorflow", "pytorch", "keras", "scikit-learn", "xgboost", "lightgbm", "catboost",
    "hugging face", "transformers", "spacy", "nltk", "opencv", "fastapi", "flask",
    "django", "streamlit", "react", "node.js", "angular", "vue", "spring boot", ".net",
    # Data
    "pandas", "numpy", "matplotlib", "seaborn", "plotly", "data analysis", "data science",
    "data engineering", "etl", "feature engineering", "data wrangling", "data modeling", "dbt",
    # Databases
    "sql", "mysql", "postgresql", "mongodb", "redis", "sqlite", "oracle", "cassandra",
    "elasticsearch", "nosql",
    # Cloud / MLOps
    "aws", "azure", "gcp", "google cloud", "docker", "kubernetes", "mlops", "ci/cd",
    "sagemaker", "mlflow", "airflow", "dvc", "terraform", "devops", "rest api",
    "microservices", "graphql",
    # BI
    "tableau", "power bi", "excel", "looker", "qlik",
    # Big data
    "apache spark", "hadoop", "kafka", "hive",
    # Dev tools
    "git", "github", "gitlab", "jira", "linux",
    # Teaching
    "curriculum development", "lesson planning", "classroom management", "e-learning",
    "lms", "moodle", "google classroom", "differentiated instruction", "student assessment",
    "pedagogy",
    # Soft skills
    "communication", "teamwork", "leadership", "problem solving", "critical thinking",
    "research", "negotiation", "presentation", "time management", "conflict resolution",
}

DOMAIN_SKILLS = {
    # Accounting / finance
    "accounting", "bookkeeping", "ifrs", "gaap", "quickbooks", "sap", "erp", "payroll",
    "audit", "taxation", "financial reporting", "budgeting", "forecasting",
    "accounts payable", "accounts receivable", "reconciliation", "general ledger",
    "month-end close", "xero", "netsuite", "cost accounting", "financial analysis",
    "financial modeling", "internal controls", "variance analysis",
    # Healthcare / nursing
    "patient care", "bls", "acls", "pals", "medication administration", "vital signs",
    "electronic health records", "triage", "wound care", "infection control",
    "phlebotomy", "clinical documentation", "acute care", "critical care",
    "patient education", "care planning", "clinical diagnosis", "surgery",
    "emergency medicine", "pharmacology", "medical ethics",
    # Legal
    "litigation", "contract drafting", "legal research", "legal writing", "compliance",
    "corporate law", "intellectual property", "due diligence", "case management",
    "regulatory compliance",
    # HR
    "recruitment", "talent acquisition", "onboarding", "hris", "employee relations",
    "performance management", "labor law", "training", "compensation and benefits",
    "succession planning",
    # Design
    "figma", "adobe photoshop", "adobe illustrator", "indesign", "after effects",
    "typography", "branding", "ui design", "ux design", "color theory", "motion graphics",
    "canva", "wireframing", "prototyping",
    # Marketing / sales
    "seo", "sem", "content strategy", "social media marketing", "google analytics", "crm",
    "salesforce", "hubspot", "lead generation", "campaign management", "copywriting",
    "email marketing", "digital marketing", "market research", "account management",
    "b2b sales", "brand management",
    # General business
    "project management", "customer service", "microsoft office", "data entry",
    "scheduling", "inventory management", "supply chain", "logistics",
    "stakeholder management", "agile", "scrum",
}

# surface form -> canonical skill (used when extracting)
SKILL_SURFACES = {
    "tax": "taxation", "taxes": "taxation", "tax filing": "taxation", "tax filings": "taxation",
    "audits": "audit", "auditing": "audit",
    "photoshop": "adobe photoshop", "powerbi": "power bi", "ms excel": "excel",
    "microsoft excel": "excel", "sklearn": "scikit-learn", "scikit learn": "scikit-learn",
    "natural language processing": "nlp", "postgres": "postgresql",
    "nodejs": "node.js", "huggingface": "hugging face", "llms": "large language models",
    "llm": "large language models",
    "ehr": "electronic health records", "emr": "electronic health records",
    "electronic health record": "electronic health records", "ms office": "microsoft office",
}

# aliases applied when normalising skill names from any source
SKILL_ALIASES = {
    **SKILL_SURFACES,
    "sk-learn": "scikit-learn", "tensor flow": "tensorflow", "py torch": "pytorch",
    "cv": "computer vision", "node": "node.js", "aws sagemaker": "sagemaker",
    "hf": "hugging face", "gpt": "large language models",
}


def normalize_skill(skill: str) -> str:
    """Lowercase, strip version numbers, resolve aliases."""
    cleaned = re.sub(r"\b\d+\.\d+\b", "", skill.lower().strip()).strip()
    return SKILL_ALIASES.get(cleaned, cleaned)


def _vocabulary() -> dict[str, str]:
    from recruitiq.domains import DOMAIN_CONFIGS

    vocab = {s: s for s in COMMON_SKILLS | DOMAIN_SKILLS}
    for cfg in DOMAIN_CONFIGS.values():
        for s in cfg.get("core_skills", []):
            vocab.setdefault(s.lower(), normalize_skill(s))
    vocab.update(SKILL_SURFACES)
    return vocab


def boundary_pattern(term: str) -> str:
    """Regex for ``term`` with boundaries that work for C++, C#, .NET and 'R'."""
    escaped = re.escape(term.lower()).replace(r"\ ", r"[\s\-]+")
    if len(term) == 1:
        return rf"(?<![\w+#&'.]){escaped}(?![\w+#&'])"
    return rf"(?<![\w+#]){escaped}(?![\w+#])"


@lru_cache(maxsize=1)
def _compiled_vocab() -> list[tuple[re.Pattern, str]]:
    # longest surfaces first so "adobe photoshop" wins over "photoshop"
    items = sorted(_vocabulary().items(), key=lambda kv: (-len(kv[0]), kv[0]))
    return [(re.compile(boundary_pattern(s)), c) for s, c in items]


def _prep(text: str) -> str:
    # lowercase; blank out version numbers (TensorFlow 2.0) without shifting offsets
    return re.sub(r"\b\d+\.\d+\b", lambda m: " " * len(m.group(0)), text.lower())


def find_skill_mentions(text: str, extra_terms=None) -> list[tuple[int, int, str]]:
    """Non-overlapping (start, end, canonical) skill mentions, in text order."""
    if not text:
        return []
    low = _prep(text)
    patterns = list(_compiled_vocab())
    for term in sorted({t.lower().strip() for t in (extra_terms or ()) if t and t.strip()},
                       key=lambda t: (-len(t), t)):
        patterns.append((re.compile(boundary_pattern(term)), normalize_skill(term)))
    taken: list[tuple[int, int, str]] = []
    for pattern, canonical in patterns:
        for m in pattern.finditer(low):
            if not any(m.start() < e and s < m.end() for s, e, _ in taken):
                taken.append((m.start(), m.end(), canonical))
    return sorted(taken)


def extract_skills(text: str, extra_terms=None) -> list[str]:
    """Canonical skills found in ``text`` (plus any of ``extra_terms`` present)."""
    return sorted({c for _, _, c in find_skill_mentions(text, extra_terms)})


def find_evidence(skill: str, resume_text: str, max_len: int = 180) -> str | None:
    """The first resume line that mentions ``skill`` (or one of its surface forms)."""
    surfaces = {s for s, c in _vocabulary().items() if c == skill} | {skill}
    pats = [re.compile(boundary_pattern(s)) for s in surfaces]
    for line in resume_text.splitlines():
        low = _prep(line)
        if any(p.search(low) for p in pats):
            line = line.strip()
            return line if len(line) <= max_len else line[: max_len - 3].rstrip() + "..."
    return None


# ---------------------------------------------------------------------------
# JD-specific terms
# ---------------------------------------------------------------------------
REQ_HEADER = re.compile(
    r"^\s*(requirements?|qualifications?|must[- ]haves?|nice[- ]to[- ]haves?|preferred|"
    r"bonus(?: points)?|skills|what you(?:'ll| will) need|what we(?:'re| are) looking for|"
    r"you have|about you|key skills|essential|desirable)\b",
    re.IGNORECASE,
)
OTHER_HEADER = re.compile(
    r"^\s*(responsibilities|what you(?:'ll| will) do|about us|about the role|benefits|"
    r"perks|how to apply|the role|duties)\b",
    re.IGNORECASE,
)
BULLET_LINE = re.compile(r"^\s*(?:[•●▪■►◆\-–—*·]|\d+[.)])\s+")
_ACRONYM_STOP = {
    "JD", "CV", "UK", "US", "USA", "EU", "UAE", "PM", "AM", "ID", "OK", "CEO", "CTO",
    "CFO", "COO", "LLC", "LTD", "INC", "PLC", "FTE", "TBD", "ETC", "NB", "PTO", "EOE",
    "AND", "OR", "THE", "A", "I",
}
_WORD_STOP = {
    "experience", "knowledge", "ability", "strong", "excellent", "proven", "good",
    "bachelor", "bachelors", "master", "masters", "degree", "minimum", "required",
    "preferred", "plus", "familiarity", "understanding", "proficiency", "advanced",
    "basic", "working", "hands", "must", "should", "will", "you", "we", "our", "the",
    "january", "february", "march", "april", "june", "july", "august", "september",
    "october", "november", "december", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday", "team", "teams", "company", "role", "candidate",
}
_PRECEDERS = {"with", "in", "using", "of", "on", "and", "or", "including", "like", "as", "via"}


def requirement_lines(jd_text: str):
    """Yield (line, in_requirements_section) for every JD line that could list skills."""
    in_req = False
    for line in jd_text.splitlines():
        if REQ_HEADER.match(line) and len(line.split()) <= 6:
            in_req = True
            yield line, True
            continue
        if OTHER_HEADER.match(line) and len(line.split()) <= 6:
            in_req = False
            continue
        if in_req or BULLET_LINE.match(line):
            yield line, in_req


def extract_jd_terms(jd_text: str) -> set[str]:
    """Tool-like terms from requirement lines (QuickBooks, NetSuite, IFRS, Xero ...)."""
    terms: set[str] = set()
    for line, _ in requirement_lines(jd_text):
        if REQ_HEADER.match(line):
            continue
        body = BULLET_LINE.sub("", line)
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#.\-]*|[,/;:()]", body)
        prev = None
        for i, tok in enumerate(tokens):
            word = tok.rstrip(".-")
            if not word or not word[0].isalpha():
                prev = tok
                continue
            first = i == 0 or prev in {".", ";", ":"}
            is_camel = bool(re.fullmatch(r"[A-Z][a-z]+[A-Z][A-Za-z0-9]*", word))
            is_acronym = (bool(re.fullmatch(r"[A-Z]{2,6}s?", word))
                          and word.rstrip("s") not in _ACRONYM_STOP)
            is_name = (bool(re.fullmatch(r"[A-Z][a-z]{2,}", word)) and not first
                       and (prev or "").lower() in _PRECEDERS | {",", "/"}
                       and word.lower() not in _WORD_STOP)
            if is_camel or is_name:
                terms.add(word.lower())
            elif is_acronym:
                plural = word.endswith("s") and word[:-1].isupper()
                terms.add((word[:-1] if plural else word).lower())
            prev = tok
    return {normalize_skill(t) for t in terms}


def extract_jd_skills(jd_text: str) -> set[str]:
    """Vocabulary skills in the JD plus its tool-like requirement terms."""
    return {normalize_skill(s) for s in extract_skills(jd_text)} | extract_jd_terms(jd_text)


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------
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

MATCH_QUALITY = {"exact": 1.0, "fuzzy": 0.9, "implied": 0.75, "semantic": 0.75}


def expand_skills(skills) -> set[str]:
    expanded = set(skills)
    for skill in list(skills):
        expanded.update(SKILL_IMPLIES.get(normalize_skill(skill), set()))
    return expanded


@lru_cache(maxsize=4096)
def _embedding(text: str):
    from recruitiq.semantic import get_model

    return get_model().encode(text.lower(), convert_to_tensor=True)


def _semantic_available() -> bool:
    import importlib.util

    return importlib.util.find_spec("sentence_transformers") is not None


class SkillMatcher:
    """Matches one candidate's skills against JD skills, one skill at a time."""

    def __init__(self, candidate_skills, fuzzy_threshold: int = 85,
                 semantic: bool = False, semantic_threshold: float = 0.72):
        self.cand = {normalize_skill(s) for s in candidate_skills}
        self.implied = expand_skills(self.cand) - self.cand
        self.fuzzy_threshold = fuzzy_threshold
        self.semantic = semantic and _semantic_available() and bool(self.cand)
        self.semantic_threshold = semantic_threshold

    def match(self, skill: str) -> tuple[str | None, str | None]:
        """(how, matched_candidate_skill); how is exact|implied|fuzzy|semantic or None."""
        skill = normalize_skill(skill)
        if skill in self.cand:
            return "exact", skill
        if skill in self.implied:
            return "implied", skill
        if self.cand:
            best = process.extractOne(skill, self.cand, scorer=fuzz.token_sort_ratio)
            if best and best[1] >= self.fuzzy_threshold:
                return "fuzzy", best[0]
        if self.semantic:
            from sentence_transformers import util as st_util

            sims = [(st_util.cos_sim(_embedding(skill), _embedding(c)).item(), c) for c in self.cand]
            sim, cand = max(sims)
            if sim >= self.semantic_threshold:
                return "semantic", cand
        return None, None


def match_skills(candidate_skills, jd_skills, fuzzy_threshold: int = 85,
                 semantic: bool = False, semantic_threshold: float = 0.72, **_ignored) -> dict:
    """Unweighted set matching (kept for simple use; scoring uses requirements)."""
    jd = sorted({normalize_skill(s) for s in jd_skills})
    if not jd:
        return {"score": 0.0, "matched_exact": [], "matched_implied": [], "matched_fuzzy": [],
                "matched_semantic": [], "missing_skills": [], "total_jd_skills": 0,
                "total_matched": 0, "match_breakdown": {}}
    matcher = SkillMatcher(candidate_skills, fuzzy_threshold, semantic, semantic_threshold)
    buckets: dict[str, list[str]] = {"exact": [], "implied": [], "fuzzy": [], "semantic": []}
    missing = []
    for skill in jd:
        how, _ = matcher.match(skill)
        (buckets[how] if how else missing).append(skill)
    score = sum(MATCH_QUALITY[k] * len(v) for k, v in buckets.items()) / len(jd)
    return {
        "score": round(min(score, 1.0), 4),
        "matched_exact": buckets["exact"], "matched_implied": buckets["implied"],
        "matched_fuzzy": buckets["fuzzy"], "matched_semantic": buckets["semantic"],
        "missing_skills": missing, "total_jd_skills": len(jd),
        "total_matched": sum(len(v) for v in buckets.values()),
        "match_breakdown": {**{k: len(v) for k, v in buckets.items()}, "missing": len(missing)},
    }
