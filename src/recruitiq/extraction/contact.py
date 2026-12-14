"""
Candidate identity and contact details - offline.

Name layers, in order:
  1. layout_title  - largest-font line on page 1 of a PDF (0.85)
  2. spacy_ner     - spaCy en_core_web_sm, only if installed (runs locally) (0.90)
  3. first_line    - first plausible name among the first five lines (0.75)
  4. regex         - capitalised word run within the first five lines (0.60)

The BERT NER layer lives in recruitiq.extraction.ner and runs only with
use_bert=True (it sends resume text to the HuggingFace API).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REJECT_WORDS = {
    # Technical skills / frameworks
    "python", "tensorflow", "pytorch", "keras", "opencv", "numpy", "pandas",
    "matplotlib", "seaborn", "docker", "git", "fastapi", "flask", "sql",
    "nlp", "mlops", "transformers", "machine", "learning", "deep", "data",
    "analysis", "science", "html", "css", "javascript", "java", "scala",
    "react", "angular", "node", "express", "spring", "boot", "django",
    "kubernetes", "hadoop", "spark", "kafka", "tableau", "excel", "powerbi",
    "api", "apis", "rest", "graphql", "grpc", "microservices",
    "ifrs", "gaap", "sap", "quickbooks", "payroll", "bls", "acls", "seo",
    # Technical concepts that title-case into name-like strings
    "computer", "vision", "processing", "mining", "forecasting",
    "recommendation", "detection", "recognition", "classification",
    "regression", "automation", "optimization", "pipeline", "deployment",
    "integration", "engine", "engines", "natural", "language", "generation",
    "translation", "summarization", "text", "sales", "power",
    "analytics", "intelligence", "artificial", "network", "networks",
    "algorithm", "algorithms", "model", "models", "system", "systems",
    "application", "applications", "solution", "solutions", "software",
    "database", "databases", "architecture", "framework", "frameworks",
    "development", "testing", "quality", "assurance", "security",
    "infrastructure", "services", "service", "platform", "tool", "tools",
    # Resume section headers
    "skills", "experience", "education", "projects", "summary", "profile",
    "objective", "contact", "references", "certifications", "achievements",
    "languages", "interests", "hobbies", "awards", "publications",
    "portfolio", "work", "history", "background", "overview",
    # Job titles
    "engineer", "developer", "scientist", "analyst", "manager", "director",
    "consultant", "architect", "intern", "lead", "senior", "junior",
    "researcher", "specialist", "coordinator", "supervisor", "officer",
    "executive", "associate", "freelancer", "entrepreneur", "coder",
    "technician", "administrator", "designer", "tester", "trainer",
    "head", "chief", "president", "founder", "co-founder", "accountant",
    "nurse", "teacher", "lawyer",
    # Institutions / generic
    "university", "institute", "college", "school", "certified", "bachelor",
    "master", "degree", "gpa", "cgpa", "phd", "msc", "bsc",
    # Company suffixes
    "llc", "inc", "ltd", "corp", "corporation", "plc", "gmbh", "pvt", "co",
    # Common Pakistani / South Asian cities (appear in address lines)
    "islamabad", "rawalpindi", "lahore", "karachi", "peshawar",
    "multan", "faisalabad", "hyderabad", "quetta", "gujranwala",
    "sialkot", "bahawalpur", "pakistan", "punjab", "sindh",
    # Common false positives
    "resume", "curriculum", "vitae", "page", "phone", "email", "github",
    "linkedin", "address", "nationality", "present", "current",
    "available", "seeking", "looking", "based", "located",
    "english", "urdu", "arabic", "french", "german", "spanish",
}

NAME_CONFIDENCE = {
    "bert_ner_anchored": 0.97,
    "bert_ner": 0.95,
    "spacy_ner": 0.90,
    "layout_title": 0.85,
    "first_line": 0.75,
    "regex_fallback": 0.60,
    "failed": 0.00,
}


@dataclass
class ExtractedName:
    value: str | None
    confidence: float
    source: str


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def is_valid_name(name: str) -> bool:
    """Does the string look like a person's name (1-4 capitalised words, hyphens allowed)?"""
    if not name:
        return False
    name = name.strip()
    if any(ch.isdigit() for ch in name):
        return False
    words = name.split()
    if not 1 <= len(words) <= 4:
        return False
    if any(w.lower().strip("-") in REJECT_WORDS for w in words):
        return False
    for w in words:
        if not all(p and p[0].isupper() for p in w.split("-")):
            return False
    if re.search(r"[^a-zA-Z\s\-]", name):
        return False
    # a single all-caps short token is far more likely an acronym than a name
    if len(words) == 1 and words[0].isupper() and len(words[0]) <= 5:
        return False
    return True


# ---------------------------------------------------------------------------
# Offline name layers
# ---------------------------------------------------------------------------
_nlp = None


def _get_nlp():
    global _nlp
    if _nlp is None:
        import spacy

        _nlp = spacy.load("en_core_web_sm")
    return _nlp


def top_lines(text: str, n: int = 5) -> list[str]:
    return [ln.strip() for ln in text.split("\n") if ln.strip()][:n]


def extract_name_spacy(text: str) -> str | None:
    """spaCy PERSON entity in the header (only if spaCy and its model are installed)."""
    try:
        doc = _get_nlp()("\n".join(text.split("\n")[:30]))
    except Exception:
        return None
    for ent in doc.ents:
        if ent.label_ == "PERSON" and is_valid_name(ent.text.strip()):
            return ent.text.strip()
    return None


def extract_name_first_line(text: str) -> str | None:
    """First of the top five lines that looks like a bare name."""
    for line in top_lines(text):
        if re.search(r"[@|/\d]", line):
            continue
        if line.isupper() and len(line.split()) > 2:
            continue
        if any(w in REJECT_WORDS for w in line.lower().split()):
            continue
        if is_valid_name(line):
            return line
    return None


def extract_name_regex(text: str) -> str | None:
    """2-4 capitalised words within the top five lines. Scanning further
    picks up employers and referees as 'names'."""
    header = "\n".join(top_lines(text))
    for match in re.findall(r"\b([A-Z][a-zA-Z\-]+(?:[ \t][A-Z][a-zA-Z\-]+){1,3})\b", header):
        if is_valid_name(match) and not any(rw in match.lower().split() for rw in REJECT_WORDS):
            return match
    return None


def name_from_hints(name_hints) -> ExtractedName | None:
    for hint in name_hints or ():
        hint = re.sub(r"\s+", " ", hint).strip()
        if is_valid_name(hint):
            value = hint.title() if hint.isupper() else hint
            return ExtractedName(value, NAME_CONFIDENCE["layout_title"], "layout_title")
    return None


def offline_name(text: str, name_hints=None) -> ExtractedName:
    found = name_from_hints(name_hints)
    if found:
        return found
    for source, fn in (("spacy_ner", extract_name_spacy), ("first_line", extract_name_first_line),
                       ("regex_fallback", extract_name_regex)):
        name = fn(text)
        if name:
            value = name.title() if name.isupper() else name
            return ExtractedName(value, NAME_CONFIDENCE[source], source)
    return ExtractedName(None, 0.0, "failed")


# ---------------------------------------------------------------------------
# Contact fields
# ---------------------------------------------------------------------------
def extract_email(text: str) -> str | None:
    m = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
    return m.group(0).rstrip(".") if m else None


def extract_phone(text: str) -> str | None:
    m = re.search(r"(\+?\d{1,3}[\s\-]?)?(\(?\d{2,4}\)?[\s\-]?)(\d{3,4}[\s\-]?\d{4})", text)
    return m.group(0).strip() if m else None


def extract_linkedin(text: str) -> str | None:
    m = re.search(r"linkedin\.com/in/[a-zA-Z0-9\-_]+", text, re.IGNORECASE)
    return m.group(0) if m else None


def extract_github(text: str) -> str | None:
    m = re.search(r"github\.com/[a-zA-Z0-9\-_]+", text, re.IGNORECASE)
    return m.group(0) if m else None


def extract_contact_info(text: str, filename: str | None = None, name_hints=None,
                         use_bert: bool = False) -> dict:
    """
    Name, email, phone, LinkedIn, GitHub. With ``use_bert=True`` (opt-in,
    network) the BERT layer may also return location and employer names.
    """
    email, phone = extract_email(text), extract_phone(text)
    linkedin, github = extract_linkedin(text), extract_github(text)
    location, companies = None, []

    name = None
    if use_bert:
        from recruitiq.extraction.ner import bert_identity

        name, location, companies = bert_identity(text, email, linkedin, filename)
    if name is None:
        name = offline_name(text, name_hints)

    return {
        "name": name.value, "name_confidence": name.confidence, "name_source": name.source,
        "email": email, "phone": phone, "linkedin": linkedin, "github": github,
        "location": location, "companies": companies,
    }
