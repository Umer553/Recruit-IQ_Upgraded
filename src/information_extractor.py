"""
information_extractor.py
Skill extraction (vocabulary + JD-specific terms) and candidate info assembly.
"""

from __future__ import annotations

import re
from functools import lru_cache

from ner_extractor import extract_all_contact_info

# =========================================================
# SKILLS VOCABULARY
# =========================================================
COMMON_SKILLS = {
    # Languages
    "python", "java", "c++", "c#", "r", "scala", "julia", "rust", "kotlin", "swift",
    "javascript", "typescript", "bash", "matlab", "php", "ruby", "html", "css",
    # ML / AI
    "machine learning", "deep learning", "nlp", "computer vision",
    "reinforcement learning", "transfer learning", "generative ai",
    "large language models", "llm", "statistics",
    # Frameworks
    "tensorflow", "pytorch", "keras", "scikit-learn", "xgboost", "lightgbm", "catboost",
    "hugging face", "transformers", "spacy", "nltk", "opencv", "fastapi", "flask",
    "django", "streamlit", "react", "node.js", "angular", "vue", "spring boot", ".net",
    # Data
    "pandas", "numpy", "matplotlib", "seaborn", "plotly", "data analysis",
    "data science", "data engineering", "etl", "feature engineering", "data wrangling",
    "data modeling", "dbt",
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
    "lms", "moodle", "google classroom", "differentiated instruction",
    "student assessment", "pedagogy",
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
    "typography", "branding", "ui design", "ux design", "color theory",
    "motion graphics", "canva", "wireframing", "prototyping",
    # Marketing / sales
    "seo", "sem", "content strategy", "social media marketing", "google analytics",
    "crm", "salesforce", "hubspot", "lead generation", "campaign management",
    "copywriting", "email marketing", "digital marketing", "market research",
    "account management", "b2b sales", "brand management",
    # General business
    "project management", "customer service", "microsoft office", "data entry",
    "scheduling", "inventory management", "supply chain", "logistics",
    "stakeholder management", "agile", "scrum",
}

# surface form -> canonical skill
SKILL_SURFACES = {
    "tax": "taxation", "taxes": "taxation", "tax filing": "taxation", "tax filings": "taxation",
    "audits": "audit", "auditing": "audit",
    "photoshop": "adobe photoshop", "powerbi": "power bi", "ms excel": "excel",
    "microsoft excel": "excel", "sklearn": "scikit-learn", "scikit learn": "scikit-learn",
    "natural language processing": "nlp", "postgres": "postgresql",
    "nodejs": "node.js", "huggingface": "hugging face", "llms": "large language models",
    "ehr": "electronic health records", "emr": "electronic health records",
    "electronic health record": "electronic health records",
    "ms office": "microsoft office",
}


def _vocabulary() -> dict[str, str]:
    from domain_config import DOMAIN_CONFIGS

    vocab = {s: s for s in COMMON_SKILLS | DOMAIN_SKILLS}
    for cfg in DOMAIN_CONFIGS.values():
        for s in cfg.get("core_skills", []):
            vocab.setdefault(s.lower(), s.lower())
    vocab.update(SKILL_SURFACES)
    return vocab


def _boundary_pattern(term: str) -> str:
    """Boundaries that work for C++, C#, .NET, node.js and single letters like R."""
    escaped = re.escape(term).replace(r"\ ", r"[\s\-]+")
    if len(term) == 1:
        return rf"(?<![\w+#&'.]){escaped}(?![\w+#&'])"
    return rf"(?<![\w+#]){escaped}(?![\w+#])"


@lru_cache(maxsize=1)
def _compiled_vocab() -> list[tuple[re.Pattern, str]]:
    vocab = _vocabulary()
    return [(re.compile(_boundary_pattern(s)), c) for s, c in sorted(vocab.items())]


def extract_skills(text: str, extra_terms=None) -> list[str]:
    """
    Canonical skills found in ``text``. ``extra_terms`` are additional terms to
    look for (e.g. tools named in the job description but not in the vocabulary).
    """
    if not text:
        return []
    text_lower = re.sub(r"\b\d+\.\d+\b", "", text.lower())  # TensorFlow 2.0 -> tensorflow
    found = {canonical for pattern, canonical in _compiled_vocab() if pattern.search(text_lower)}
    for term in extra_terms or ():
        term = term.lower().strip()
        if term and term not in found and re.search(_boundary_pattern(term), text_lower):
            found.add(term)
    return sorted(found)


# =========================================================
# JD-SPECIFIC TERMS (tools/certifications not in the vocabulary)
# =========================================================
_REQ_HEADER = re.compile(
    r"^\s*(requirements?|qualifications?|must[- ]haves?|nice[- ]to[- ]haves?|preferred|"
    r"bonus|skills|what you(?:'ll| will) need|what we(?:'re| are) looking for|"
    r"you have|about you|key skills|essential|desirable)\b",
    re.IGNORECASE,
)
_OTHER_HEADER = re.compile(
    r"^\s*(responsibilities|what you(?:'ll| will) do|about us|about the role|benefits|"
    r"perks|how to apply|the role|duties)\b",
    re.IGNORECASE,
)
_BULLET_LINE = re.compile(r"^\s*(?:[•●▪■►◆\-–—*·]|\d+[.)])\s+")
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


def extract_jd_terms(jd_text: str) -> set[str]:
    """
    Tool-like terms from requirement lines: CamelCase names (QuickBooks,
    NetSuite), acronyms (IFRS, BLS) and capitalised names that follow
    'with/in/using/and/or' (Xero). Heuristic; reported terms are lowercased.
    """
    terms: set[str] = set()
    in_req = False
    for line in jd_text.splitlines():
        if _REQ_HEADER.match(line):
            in_req = True
            continue
        if _OTHER_HEADER.match(line):
            in_req = False
            continue
        if not (in_req or _BULLET_LINE.match(line)):
            continue
        body = _BULLET_LINE.sub("", line)
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#.\-]*|[,/;:()]", body)
        prev = None
        for i, tok in enumerate(tokens):
            word = tok.rstrip(".-")
            if not word or not word[0].isalpha():
                prev = tok
                continue
            first = i == 0 or (prev in {".", ";", ":"})
            is_camel = bool(re.fullmatch(r"[A-Z][a-z]+[A-Z][A-Za-z0-9]*", word))
            is_acronym = bool(re.fullmatch(r"[A-Z]{2,6}s?", word)) and word.rstrip("s") not in _ACRONYM_STOP
            is_name = (bool(re.fullmatch(r"[A-Z][a-z]{2,}", word)) and not first
                       and (prev or "").lower() in _PRECEDERS | {",", "/"}
                       and word.lower() not in _WORD_STOP)
            if is_camel or is_name:
                terms.add(word.lower())
            elif is_acronym:
                plural = word.endswith("s") and word[:-1].isupper()
                terms.add((word[:-1] if plural else word).lower())
            prev = tok
    return terms


# =========================================================
# EXPERIENCE FALLBACK (self-reported "X years")
# =========================================================
def extract_experience_fallback(text: str) -> float:
    """FALLBACK ONLY - first self-reported experience mention, in years."""
    text_lower = text.lower()
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*\+?\s*years?\s+(?:of\s+)?(?:experience|work|professional)",
        text_lower,
    )
    if match:
        return float(match.group(1))
    match = re.search(r"(\d+)\s*\+?\s*months?\s+(?:of\s+)?(?:experience|work)", text_lower)
    if match:
        return round(int(match.group(1)) / 12, 2)
    return 0.0


# =========================================================
# MASTER FUNCTION
# =========================================================
def extract_candidate_info(text: str,
                           parsed_confidence: float = 1.0,
                           pdf_filename: str | None = None,
                           use_bert: bool = False,
                           extra_skill_terms=None,
                           name_hints=None) -> dict:
    """
    Contact details, skills and quality flags for one resume.
    ``use_bert=True`` opts in to the HuggingFace NER API (sends resume text
    over the network); the default is fully offline.
    """
    if not text:
        return _empty_result()

    contact = extract_all_contact_info(text, pdf_filename=pdf_filename, use_bert=use_bert,
                                       name_hints=name_hints)
    skills = extract_skills(text, extra_terms=extra_skill_terms)
    exp_fallback = extract_experience_fallback(text)

    return {
        "name": contact["name"],
        "name_confidence": contact["name_confidence"],
        "name_source": contact["name_source"],
        "email": contact["email"],
        "phone": contact["phone"],
        "linkedin": contact.get("linkedin"),
        "github": contact.get("github"),
        "location": contact.get("location"),
        "companies": contact.get("companies", []),
        "skills": skills,
        "skill_count": len(skills),
        "experience_years_fallback": exp_fallback,
        "experience_years": None,
        "role_experience": {},
        "parse_confidence": parsed_confidence,
        "needs_review": parsed_confidence < 0.5 or contact["name"] is None,
    }


def _empty_result() -> dict:
    return {
        "name": None, "name_confidence": 0.0, "name_source": "failed",
        "email": None, "phone": None, "linkedin": None, "github": None,
        "location": None, "companies": [],
        "skills": [], "skill_count": 0,
        "experience_years_fallback": 0.0, "experience_years": None,
        "role_experience": {}, "parse_confidence": 0.0, "needs_review": True,
    }
