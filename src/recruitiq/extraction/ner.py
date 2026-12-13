"""
BERT NER research layer (opt-in, network) - by Umer Aftab.

A 4-window cascade over dslim/bert-base-NER through the HuggingFace Inference
API that extracts the candidate's name (PER), employers (ORG) and location
(LOC) in one pass, then disambiguates PER candidates against anchors from the
email local-part, LinkedIn slug and file name, so referees and managers named
in the body don't win over the candidate.

Why BERT: spaCy en_core_web_sm misses many non-Western names; BERT reads a
512-token window and adjacent PER tokens are merged ("Gail L" + "Lugo").

PRIVACY: this module sends resume text to huggingface.co. It runs only when
the caller passes use_bert=True and HF_API_TOKEN is set; the token is read at
call time. It is never used by the agent skill.
"""

from __future__ import annotations

import os
import re

from rapidfuzz import fuzz

from recruitiq.extraction.contact import (
    NAME_CONFIDENCE,
    ExtractedName,
    extract_name_first_line,
    is_valid_name,
)

HF_NER_URL = "https://router.huggingface.co/hf-inference/models/dslim/bert-base-NER"
WINDOWS = [(0, 512), (400, 912), (1400, 1912), (2000, 2512)]

ORG_REJECT = {
    "python", "tensorflow", "pytorch", "keras", "opencv", "numpy", "pandas",
    "matplotlib", "seaborn", "docker", "git", "fastapi", "flask", "sql",
    "nlp", "mlops", "transformers", "hugging", "face", "scikit", "learn",
    "javascript", "typescript", "java", "scala", "rust", "golang",
    "labview", "dasylab", "testing", "quickbooks", "peachtree",
    "aws", "azure", "gcp", "google", "cloud", "kubernetes", "linux",
    "tableau", "excel", "powerbi", "spark", "hadoop", "kafka",
    "company", "name", "inc", "llc", "ltd", "corp", "group",
    "applied", "science", "technology", "technologies", "systems",
    "university", "college", "institute", "school", "academy",
}
_ORG_TITLE_WORDS = {
    "underwriter", "technician", "engineer", "manager", "manage", "management",
    "analyst", "supervisor", "coordinator", "specialist", "consultant", "director",
    "advisor", "associate", "officer", "representative", "clerk",
    "accountant", "developer", "scientist", "architect", "intern",
}
_ANCHOR_STOPWORDS = {
    "resume", "cv", "curriculum", "vitae", "final", "latest", "updated", "new", "draft",
    "info", "admin", "noreply", "no-reply", "contact", "hello",
    "mail", "email", "gmail", "yahoo", "hotmail", "outlook",
}


def hf_token() -> str:
    return os.environ.get("HF_API_TOKEN", "")


def bert_call(text_chunk: str, timeout: float = 8) -> list:
    """One HF API call (NETWORK). Entity list, or [] on any failure."""
    token = hf_token()
    if not token:
        return []
    try:
        import requests

        resp = requests.post(
            HF_NER_URL, headers={"Authorization": f"Bearer {token}"},
            json={"inputs": text_chunk, "parameters": {"aggregation_strategy": "simple"}},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return []
        entities = resp.json()
        if entities and isinstance(entities[0], list):
            entities = entities[0]
        return entities if isinstance(entities, list) else []
    except Exception:
        return []


def _split_anchor(s: str) -> list[str]:
    out = []
    for p in re.split(r"[._\-/\s]+", (s or "").lower()):
        p = re.sub(r"\d+", "", p).strip()
        if len(p) >= 3 and p not in _ANCHOR_STOPWORDS:
            out.append(p)
    return out


def build_anchor_tokens(email, linkedin, filename) -> list[str]:
    tokens: list[str] = []
    if email:
        tokens += _split_anchor(email.split("@")[0])
    if linkedin:
        tokens += _split_anchor(linkedin.rstrip("/").split("/")[-1])
    if filename:
        tokens += _split_anchor(re.sub(r"\.[^.]+$", "", filename))
    return tokens


def score_per_candidate(name, anchors, bert_score, window_idx, frequency, max_freq) -> float:
    """Composite 0-1: anchor similarity 0.55, BERT 0.20, position 0.15, frequency 0.10."""
    parts = _split_anchor(name)
    if not parts or not anchors:
        anchor_sim = 0.0
    else:
        per_part = sorted((max(fuzz.ratio(p, a) for a in anchors) for p in parts), reverse=True)
        anchor_sim = sum(per_part[:2]) / (100 * min(2, len(per_part)))
    pos = max(0.0, 1.0 - window_idx * 0.25)
    freq = frequency / max_freq if max_freq else 0.0
    return 0.55 * anchor_sim + 0.20 * bert_score + 0.15 * pos + 0.10 * freq


def per_groups(entities: list) -> list[tuple[str, float]]:
    """Merge adjacent PER tokens (within 5 chars) into names with their mean score."""
    per = sorted((e for e in entities if e.get("entity_group") == "PER" and e.get("score", 0) >= 0.85),
                 key=lambda e: e.get("start", 0))
    if not per:
        return []
    groups, current = [], [per[0]]
    for ent in per[1:]:
        if ent.get("start", 0) - current[-1].get("end", 0) <= 5:
            current.append(ent)
        else:
            groups.append(current)
            current = [ent]
    groups.append(current)
    out = []
    for g in groups:
        merged = " ".join(e.get("word", "").strip() for e in g).strip()
        if merged:
            out.append((merged, sum(e["score"] for e in g) / len(g)))
    return out


def extract_orgs(entities: list) -> list[str]:
    seen, orgs = set(), []
    for ent in entities:
        if ent.get("entity_group") != "ORG" or ent.get("score", 0) < 0.85:
            continue
        name = ent.get("word", "").strip()
        lower = name.lower()
        if ("##" in name or len(name) < 5 or len(name.split()) > 4
                or any(r in lower for r in ORG_REJECT) or any(t in lower for t in _ORG_TITLE_WORDS)):
            continue
        if lower not in seen:
            seen.add(lower)
            orgs.append(name)
    return orgs


def extract_location(entities: list) -> str | None:
    for ent in entities:
        if ent.get("entity_group") == "LOC" and ent.get("score", 0) >= 0.80:
            loc = ent.get("word", "").strip()
            if len(loc) >= 2:
                return loc.title()
    return None


def extract_entities_bert(text: str) -> dict:
    """PER candidates, ORGs and LOC from up to four overlapping windows (<= 4 API calls)."""
    per_candidates, seen_per, orgs, seen_orgs, location = [], set(), [], set(), None
    for w_idx, (a, b) in enumerate(WINDOWS):
        chunk = text[a:b]
        if not chunk.strip():
            continue
        entities = bert_call(chunk)
        for raw, score in per_groups(entities):
            if is_valid_name(raw) and raw.title().lower() not in seen_per:
                seen_per.add(raw.title().lower())
                per_candidates.append((raw.title(), score, w_idx))
        for org in extract_orgs(entities):
            if org.lower() not in seen_orgs:
                seen_orgs.add(org.lower())
                orgs.append(org)
        if location is None:
            location = extract_location(entities)
    return {"per": per_candidates[0][0] if per_candidates else None,
            "per_candidates": per_candidates, "orgs": orgs[:5], "location": location}


def bert_identity(text: str, email, linkedin, filename) -> tuple[ExtractedName | None, str | None, list]:
    """(name or None, location, companies) using BERT with anchor disambiguation."""
    if not hf_token():
        return None, None, []
    result = extract_entities_bert(text)
    candidates = list(result["per_candidates"])
    anchors = build_anchor_tokens(email, linkedin, filename)

    # BERT misses standalone names at the top but tags names in body sentences
    # ("Manager Bob Johnson"); inject the first-line name so anchors can decide.
    first = extract_name_first_line(text)
    if first and first.lower() not in {n.lower() for n, _, _ in candidates}:
        candidates.append((first.title(), 0.75, 0))

    name = None
    if candidates and anchors:
        low = text.lower()
        max_freq = max((low.count(n.lower()) for n, _, _ in candidates), default=1) or 1
        scored = sorted(((score_per_candidate(n, anchors, s, w, low.count(n.lower()), max_freq), n)
                         for n, s, w in candidates), reverse=True)
        if scored[0][0] >= 0.35:
            name = ExtractedName(scored[0][1], NAME_CONFIDENCE["bert_ner_anchored"], "bert_ner_anchored")
    if name is None and first:
        name = ExtractedName(first.title(), NAME_CONFIDENCE["first_line"], "first_line")
    if name is None and result["per"]:
        name = ExtractedName(result["per"], NAME_CONFIDENCE["bert_ner"], "bert_ner")
    return name, result["location"], result["orgs"]
