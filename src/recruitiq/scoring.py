"""
Scoring: one experience function, requirement matching, weighted score,
decision bands and plain-language reasons.

Components (each 0..1, or None when not applicable):
  skills     must-have requirements weigh 1.0, nice-to-haves 0.5; an "or"
             group is met by its best option; match quality exact 1.0,
             fuzzy 0.9, implied/semantic 0.75
  total_exp  dated work history vs the JD's minimum years
  role_exp   months in roles matching the detected domain; None when the
             domain has no role taxonomy
  semantic   optional embedding similarity (opt-in)
Weights of components that are None are redistributed proportionally, so a
candidate who meets everything can reach 1.0.
"""

from __future__ import annotations

from recruitiq.extraction.experience import ROLE_TAXONOMY, ExperienceResult
from recruitiq.extraction.skills import MATCH_QUALITY, SkillMatcher, find_evidence
from recruitiq.requirements import JobRequirements

KIND_WEIGHT = {"must": 1.0, "nice": 0.5}

# PROVISIONAL: the original 0.60 / 0.42 cut-offs. To be replaced by thresholds
# measured in the evaluation harness.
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


# ---------------------------------------------------------------------------
# Experience
# ---------------------------------------------------------------------------
def experience_score(candidate_months: float, required_months: float) -> float:
    """Monotonic, 0..1: ratio**1.5 below the requirement, exactly 1.0 at or above it."""
    if required_months <= 0:
        return 1.0
    ratio = max(candidate_months, 0.0) / required_months
    if ratio >= 1.0:
        return 1.0
    return round(ratio ** 1.5, 4)


# ---------------------------------------------------------------------------
# Requirements
# ---------------------------------------------------------------------------
def match_requirements(candidate_skills, requirements: JobRequirements, semantic: bool = False) -> dict:
    """Per-requirement status (met / not found) and a weighted 0..1 score."""
    matcher = SkillMatcher(candidate_skills, semantic=semantic)
    items, earned, possible = [], 0.0, 0.0
    for req in requirements.skills:
        best = (None, None, 0.0)
        for option in req.options:
            how, cand = matcher.match(option)
            q = MATCH_QUALITY.get(how, 0.0)
            if q > best[2]:
                best = (how, option, q)
        weight = KIND_WEIGHT[req.kind]
        possible += weight
        earned += weight * best[2]
        items.append({
            "requirement": req.label, "kind": req.kind, "options": req.options,
            "status": "met" if best[0] else "not_found", "how": best[0],
            "matched_option": best[1],
        })
    must = [i for i in items if i["kind"] == "must"]
    nice = [i for i in items if i["kind"] == "nice"]
    return {
        "score": round(earned / possible, 4) if possible else None,
        "items": items,
        "must_met": sum(i["status"] == "met" for i in must), "must_total": len(must),
        "nice_met": sum(i["status"] == "met" for i in nice), "nice_total": len(nice),
    }


# ---------------------------------------------------------------------------
# Master scoring function
# ---------------------------------------------------------------------------
def compute_match_score(
    resume_text: str,
    requirements: JobRequirements,
    candidate_skills,
    exp_result: ExperienceResult,
    use_semantic: bool = False,
    jd_text: str | None = None,
    semantic_model=None,
) -> dict:
    warnings: list[str] = []
    domain, cfg = requirements.domain, requirements.domain_config

    semantic_score = None
    if use_semantic:
        if not jd_text:
            warnings.append("semantic scoring skipped: no JD text supplied")
        else:
            try:
                from recruitiq.semantic import compute_semantic_score

                semantic_score = compute_semantic_score(resume_text, jd_text, model=semantic_model)
            except ImportError:
                warnings.append("semantic scoring skipped: install the [semantic] extra")
            except Exception as e:  # model download / load failure
                warnings.append(f"semantic scoring skipped: {e}")

    skills = match_requirements(candidate_skills, requirements,
                                semantic=use_semantic and semantic_score is not None)
    if skills["score"] is None:
        warnings.append("no skill requirements recognised in the job description")

    required_months = requirements.required_years * 12
    total_exp_score = experience_score(exp_result.total_months, required_months)
    if domain in ROLE_TAXONOMY:
        role_months = exp_result.role_experience.get(domain, 0)
        role_exp_score = experience_score(role_months, required_months)
    else:
        role_months, role_exp_score = None, None

    components = {"semantic": semantic_score, "skills": skills["score"],
                  "total_exp": total_exp_score, "role_exp": role_exp_score}
    base = cfg["scoring_weights"]
    active = {k: base[k] for k, v in components.items() if v is not None and base.get(k, 0) > 0}
    total_w = sum(active.values()) or 1.0
    weights = {k: round(w / total_w, 4) for k, w in active.items()}
    final = round(min(max(sum(weights[k] * components[k] for k in weights), 0.0), 1.0), 4)

    return {
        "final_score": final,
        "components": components,
        "scoring_weights_used": weights,
        "requirements": skills,
        "total_exp_months": exp_result.total_months,
        "total_exp_years": exp_result.total_years,
        "role_exp_months": role_months,
        "required_exp_years": requirements.required_years,
        "domain": domain,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Bands and reasons
# ---------------------------------------------------------------------------
def decision_band(final_score: float) -> str:
    if final_score >= BAND_THRESHOLDS["strong"]:
        return "strong"
    if final_score >= BAND_THRESHOLDS["partial"]:
        return "partial"
    return "low"


def band_label(final_score: float) -> str:
    return BAND_LABELS[decision_band(final_score)]


def _years(months: float) -> str:
    return f"{months / 12:.1f} years"


def explain(match: dict, requirements: JobRequirements, resume_text: str,
            max_reasons: int = 5) -> list[str]:
    """3-5 reasons that cite evidence lines from the resume. Nothing is claimed
    as missing; unmatched requirements are 'not found in the resume'."""
    reasons: list[str] = []
    req = match["requirements"]
    items = req["items"]

    if req["must_total"]:
        not_found = [i["requirement"] for i in items if i["kind"] == "must" and i["status"] != "met"]
        line = f"Meets {req['must_met']} of {req['must_total']} must-have requirements"
        if not_found:
            line += "; not found in the resume: " + ", ".join(not_found[:6])
        reasons.append(line + ".")

    quoted = 0
    for i in items:
        if quoted >= 2:
            break
        if i["kind"] == "must" and i["how"] in ("exact", "fuzzy"):
            evidence = find_evidence(i["matched_option"], resume_text)
            if evidence:
                reasons.append(f'{i["matched_option"]}: "{evidence}"')
                quoted += 1

    req_years = requirements.required_years
    rng = (f"{requirements.min_years:g}-{requirements.max_years:g}"
           if requirements.min_years is not None and requirements.max_years is not None
           else f"{req_years:g}+")
    reasons.append(f"{_years(match['total_exp_months'])} of dated work history "
                   f"(the job asks for {rng} years).")
    if match["role_exp_months"]:
        role = requirements.domain.replace("_", " ")
        reasons.append(f"{_years(match['role_exp_months'])} in {role} roles.")

    nice_met = [i["matched_option"] for i in items if i["kind"] == "nice" and i["status"] == "met"]
    if nice_met and len(reasons) < max_reasons:
        reasons.append("Also matches nice-to-have: " + ", ".join(nice_met[:5]) + ".")
    return reasons[:max_reasons]
