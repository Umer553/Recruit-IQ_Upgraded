"""
Job description -> structured requirements.

* Skills are grouped per line; skills joined by "or" / "/" form one
  requirement that any option satisfies ("PyTorch or TensorFlow").
* A requirement is nice-to-have when every mention of it sits under a
  nice-to-have header (Nice to have, Preferred, Bonus, Desirable) or on a line
  marked "a plus" / "preferred" / "ideally"; otherwise it is a must-have. A
  marker inside parentheses ("BLS (ACLS preferred)") applies only to the
  skills inside those parentheses.
* When the JD has requirement sections, only lines inside them count; the
  company description and responsibilities don't create requirements.
* Minimum years come from phrases with experience context, as a range:
  "3-5 years of experience" -> (3, 5). "Founded 25 years ago" is ignored.
* Overrides (must/nice lists, minimum years) let a human correct the parse;
  the result records where each value came from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from recruitiq.domains import DOMAIN_CONFIGS, detect_domain
from recruitiq.extraction.skills import (
    BULLET_LINE,
    OTHER_HEADER,
    REQ_HEADER,
    extract_jd_terms,
    find_skill_mentions,
    normalize_skill,
)

_NICE_HEADER = re.compile(
    r"^\s*(nice[- ]to[- ]haves?|preferred(?: qualifications| skills)?|bonus(?: points)?|"
    r"desirable|good to have|pluses|extra credit)\b",
    re.IGNORECASE,
)
_NICE_INLINE = re.compile(
    r"\b(nice to have|is a plus|a plus|are a plus|preferred|bonus|desirable|ideally|"
    r"advantageous|good to have)\b",
    re.IGNORECASE,
)
_ALTERNATIVE_GAP = re.compile(
    r"^\s*(?:,?\s*(?:or|and/or)(?:\s+(?:another|other|any|similar|equivalent|an?))?|/|\|)\s*$",
    re.IGNORECASE,
)
_PAREN = re.compile(r"\([^)]*\)")


@dataclass
class SkillRequirement:
    options: list[str]            # any one option satisfies the requirement
    kind: str                     # "must" | "nice"
    source_line: str = ""

    @property
    def label(self) -> str:
        return " or ".join(self.options)

    def to_dict(self) -> dict:
        return {"options": self.options, "kind": self.kind, "source_line": self.source_line}


@dataclass
class JobRequirements:
    title: str | None
    domain: str
    domain_config: dict
    skills: list[SkillRequirement] = field(default_factory=list)
    min_years: float | None = None
    max_years: float | None = None
    years_source: str = "domain_default"   # jd | domain_default | override
    overrides: dict = field(default_factory=dict)

    @property
    def must_have(self) -> list[SkillRequirement]:
        return [s for s in self.skills if s.kind == "must"]

    @property
    def nice_to_have(self) -> list[SkillRequirement]:
        return [s for s in self.skills if s.kind == "nice"]

    @property
    def all_terms(self) -> set[str]:
        return {o for s in self.skills for o in s.options}

    @property
    def required_years(self) -> float:
        if self.min_years is not None:
            return self.min_years
        return float(self.domain_config.get("required_exp_years", 1))

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "domain": self.domain,
            "must_have": [s.to_dict() for s in self.must_have],
            "nice_to_have": [s.to_dict() for s in self.nice_to_have],
            "min_years": self.min_years,
            "max_years": self.max_years,
            "required_years_used": self.required_years,
            "years_source": self.years_source,
            "scoring_weights": self.domain_config.get("scoring_weights"),
            "overrides": self.overrides,
        }


# ---------------------------------------------------------------------------
# Years of experience
# ---------------------------------------------------------------------------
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
    return float(_NUM_WORDS.get(token.lower(), token))


def _has_context(text: str, start: int, end: int) -> bool:
    if _EXCLUDE_AFTER.match(text[end:end + 20]):
        return False
    before = re.split(r"[.\n;!?]", text[max(0, start - 40):start])[-1]
    after = re.split(r"[.\n;!?]", text[end:end + 60])[0]
    return bool(_CONTEXT_WORDS.search(before) or _CONTEXT_WORDS.search(after))


def extract_required_experience_range(jd_text: str) -> tuple[float, float | None] | None:
    """(min_years, max_years or None) for the first years-of-experience requirement."""
    candidates = []
    taken = []
    for m in _RANGE_RE.finditer(jd_text):
        taken.append((m.start(), m.end()))
        if _has_context(jd_text, m.start(), m.end()):
            candidates.append((m.start(), (_num(m.group(1)), _num(m.group(2)))))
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


# ---------------------------------------------------------------------------
# Title
# ---------------------------------------------------------------------------
def guess_title(jd_text: str) -> str | None:
    for line in jd_text.splitlines():
        line = line.strip(" #*-\t")
        if not line:
            continue
        if len(line.split()) <= 8 and not line.endswith((".", ":")):
            return line
        break
    m = re.search(r"\b(?:hiring|seeking|looking for)\s+(?:an?\s+)?([A-Z][\w-]*(?:\s+[A-Z][\w-]*){0,4})",
                  jd_text)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Skill requirements
# ---------------------------------------------------------------------------
def _line_kinds(jd_text: str) -> list[tuple[str, str]]:
    """(line, context) with context 'nice', 'req' or 'other'."""
    out, section = [], "other"
    for line in jd_text.splitlines():
        if len(line.split()) <= 6 and _NICE_HEADER.match(line):
            section = "nice"
            continue
        if len(line.split()) <= 6 and REQ_HEADER.match(line):
            section = "req"
            continue
        if len(line.split()) <= 6 and OTHER_HEADER.match(line):
            section = "other"
            continue
        outside_parens = _PAREN.sub(" ", line)
        kind = "nice" if (section == "nice" or _NICE_INLINE.search(outside_parens)) else section
        out.append((line, kind))
    return out


def _nice_spans(line: str) -> list[tuple[int, int]]:
    return [m.span() for m in _PAREN.finditer(line) if _NICE_INLINE.search(m.group(0))]


def _groups_with_spans(line: str, extra_terms: set[str]) -> list[tuple[list[str], int]]:
    """Skill groups in a line ("X or Y" joined) with the start offset of each group."""
    mentions = find_skill_mentions(line, extra_terms)
    groups: list[tuple[list[str], int]] = []
    prev_end = None
    low = line.lower()
    for start, end, canonical in mentions:
        if groups and prev_end is not None and _ALTERNATIVE_GAP.match(low[prev_end:start]):
            if canonical not in groups[-1][0]:
                groups[-1][0].append(canonical)
        else:
            groups.append(([canonical], start))
        prev_end = end
    return groups


def _groups_in_line(line: str, extra_terms: set[str]) -> list[list[str]]:
    return [g for g, _ in _groups_with_spans(line, extra_terms)]


def parse_requirements(
    jd_text: str,
    allow_llm: bool = False,
    must_override=None,
    nice_override=None,
    min_years_override: float | None = None,
) -> JobRequirements:
    domain, cfg = detect_domain(jd_text, allow_llm=allow_llm)
    extra = extract_jd_terms(jd_text)

    found: dict[tuple[str, ...], SkillRequirement] = {}
    lines = _line_kinds(jd_text)
    has_sections = any(context in ("req", "nice") for _, context in lines)
    for line, context in lines:
        if not line.strip() or (has_sections and context == "other"):
            continue
        nice_spans = _nice_spans(line)
        for options, start in _groups_with_spans(line, extra):
            in_nice_paren = any(a <= start < b for a, b in nice_spans)
            kind = "nice" if context == "nice" or in_nice_paren else "must"
            key = tuple(sorted(options))
            source = BULLET_LINE.sub("", line).strip()
            if key in found:
                if kind == "must":
                    found[key].kind = "must"
            else:
                found[key] = SkillRequirement(options=options, kind=kind, source_line=source)

    # a skill that is a stand-alone requirement doesn't also need an "or" group
    singles = {k[0] for k in found if len(k) == 1}
    skills = [r for k, r in found.items() if len(k) == 1 or not set(k) & singles]

    overrides: dict = {}
    if must_override:
        names = [normalize_skill(s) for s in must_override if s.strip()]
        overrides["must"] = names
        for name in names:
            hit = next((r for r in skills if name in r.options), None)
            if hit:
                hit.kind = "must"
            else:
                skills.append(SkillRequirement([name], "must", "override"))
    if nice_override:
        names = [normalize_skill(s) for s in nice_override if s.strip()]
        overrides["nice"] = names
        for name in names:
            hit = next((r for r in skills if name in r.options), None)
            if hit:
                hit.kind = "nice"
            else:
                skills.append(SkillRequirement([name], "nice", "override"))

    years = extract_required_experience_range(jd_text)
    min_years, max_years, source = (years[0], years[1], "jd") if years else (None, None, "domain_default")
    if min_years_override is not None:
        overrides["min_years"] = min_years_override
        min_years, source = float(min_years_override), "override"
        if max_years is not None and max_years < min_years:
            max_years = None

    return JobRequirements(
        title=guess_title(jd_text), domain=domain, domain_config=cfg,
        skills=sorted(skills, key=lambda r: (r.kind != "must", r.options)),
        min_years=min_years, max_years=max_years, years_source=source, overrides=overrides,
    )


def requirements_for_domain(domain: str) -> dict:
    return DOMAIN_CONFIGS.get(domain, DOMAIN_CONFIGS["general"])
