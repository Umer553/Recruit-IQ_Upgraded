"""
ranker.py
Batch pipeline: parse every resume, score it, rank, export. No resume is
dropped silently: anything that can't be processed is returned (and exported)
as a failure with its reason.
"""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path

from domain_config import detect_domain
from experience_extractor import extract_work_experience
from information_extractor import extract_candidate_info
from matcher import DECISION_NOTICE, compute_match_score, decision_band, hiring_decision
from pdf_parser import SUPPORTED_EXTENSIONS, extract_text
from skill_matcher import extract_jd_skills

log = logging.getLogger(__name__)

MIN_TEXT_CHARS = 50


# =========================================================
# CANDIDATE RESULT
# =========================================================
@dataclass
class CandidateResult:
    rank: int
    name: str
    email: str
    phone: str
    linkedin: str
    github: str
    location: str
    companies: list

    final_score: float
    semantic_score: float | None
    skill_score: float | None
    total_exp_score: float
    role_exp_score: float | None

    total_exp_years: float
    total_exp_months: float
    role_exp_months: float | None
    required_exp_years: float

    matched_skills: list
    semantic_skills: list
    missing_skills: list
    skill_breakdown: dict

    domain: str
    scoring_weights: dict
    decision: str
    file_path: str
    parse_method: str
    parse_confidence: float
    needs_review: bool
    band: str = "low"
    implied_skills: list = field(default_factory=list)
    jobs: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


class ResumeProcessingError(Exception):
    pass


# =========================================================
# RESUME COLLECTOR
# =========================================================
def collect_resume_paths(resume_folder) -> list[Path]:
    """All supported files under ``resume_folder`` (recursive), sorted for stable order."""
    root = Path(resume_folder)
    return sorted(p for p in root.rglob("*")
                  if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)


# =========================================================
# SINGLE RESUME
# =========================================================
def score_resume(
    file_path,
    jd_text: str,
    domain_name: str,
    domain_config: dict,
    today: date | None = None,
    use_semantic: bool = False,
    use_bert: bool = False,
) -> CandidateResult:
    """Full pipeline for one resume. Raises ResumeProcessingError with a reason."""
    path = Path(file_path)
    try:
        parsed = extract_text(path)
    except Exception as e:
        raise ResumeProcessingError(f"could not read file: {e}") from e
    if len(parsed.text.strip()) < MIN_TEXT_CHARS:
        reason = "; ".join(parsed.warnings) or "no text could be extracted"
        raise ResumeProcessingError(f"insufficient text ({reason})")

    info = extract_candidate_info(
        parsed.text, parsed.confidence, pdf_filename=path.name, use_bert=use_bert,
        extra_skill_terms=extract_jd_skills(jd_text), name_hints=parsed.title_lines,
    )
    exp_result = extract_work_experience(parsed.text, today=today)
    match = compute_match_score(
        resume_text=parsed.text, jd_text=jd_text, candidate_skills=info["skills"],
        exp_result=exp_result, domain_name=domain_name, domain_config=domain_config,
        use_semantic=use_semantic,
    )
    final = match["final_score"]

    return CandidateResult(
        rank=0,
        name=info.get("name") or path.stem,
        email=info.get("email") or "N/A",
        phone=info.get("phone") or "N/A",
        linkedin=info.get("linkedin") or "N/A",
        github=info.get("github") or "N/A",
        location=info.get("location") or "N/A",
        companies=info.get("companies", []),
        final_score=final,
        semantic_score=match["semantic_score"],
        skill_score=match["skill_score"],
        total_exp_score=match["total_exp_score"],
        role_exp_score=match["role_exp_score"],
        total_exp_years=exp_result.total_years,
        total_exp_months=exp_result.total_months,
        role_exp_months=match["role_exp_months"],
        required_exp_years=match["required_exp_years"],
        matched_skills=match["matched_skills"],
        semantic_skills=match["semantic_skills"],
        missing_skills=match["missing_skills"],
        skill_breakdown=match["skill_breakdown"],
        domain=match["domain"],
        scoring_weights=match["scoring_weights_used"],
        decision=hiring_decision(final),
        band=decision_band(final),
        file_path=str(path),
        parse_method=parsed.extraction_method,
        parse_confidence=parsed.confidence,
        needs_review=bool(info.get("needs_review")) or bool(parsed.warnings),
        implied_skills=match["implied_skills"],
        jobs=exp_result.jobs,
        gaps=exp_result.gaps,
        warnings=parsed.warnings + match["warnings"],
    )


def process_single_resume(file_path, jd_text, domain_name, domain_config,
                          today=None, use_semantic=False, use_bert=False) -> CandidateResult | None:
    """Backward-compatible wrapper: None on failure (the reason is logged)."""
    try:
        return score_resume(file_path, jd_text, domain_name, domain_config,
                            today=today, use_semantic=use_semantic, use_bert=use_bert)
    except ResumeProcessingError as e:
        log.warning("Skipped %s: %s", Path(file_path).name, e)
        return None


# =========================================================
# BATCH RANKER
# =========================================================
def rank_resumes(
    job_description: str,
    resume_folder=None,
    output_dir=None,
    today: date | None = None,
    return_failures: bool = False,
    use_semantic: bool = False,
    use_bert: bool = False,
    allow_llm: bool = False,
    export: bool = True,
):
    """
    Detect the domain once, score every resume, rank, export JSON + CSV (and
    failures_*.json when any file failed). Returns the ranked results, or
    (results, failures) when ``return_failures=True``.
    """
    resume_folder = Path(resume_folder) if resume_folder else Path.cwd() / "resumes"
    output_dir = Path(output_dir) if output_dir else Path.cwd() / "outputs"

    domain_name, domain_config = detect_domain(job_description, allow_llm=allow_llm)
    paths = collect_resume_paths(resume_folder)

    results: list[CandidateResult] = []
    failures: list[dict] = []
    for path in paths:
        try:
            results.append(score_resume(path, job_description, domain_name, domain_config,
                                        today=today, use_semantic=use_semantic, use_bert=use_bert))
        except ResumeProcessingError as e:
            failures.append({"file": path.name, "path": str(path), "reason": str(e)})
        except Exception as e:  # unexpected bug: report, never drop silently
            log.exception("Unexpected error on %s", path.name)
            failures.append({"file": path.name, "path": str(path), "reason": f"internal error: {e!r}"})

    results.sort(key=lambda r: (-r.final_score, r.name.lower()))
    for i, r in enumerate(results, 1):
        r.rank = i

    if export:
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        _export_json(results, output_dir / f"results_{stamp}.json")
        _export_csv(results, output_dir / f"results_{stamp}.csv")
        if failures:
            (output_dir / f"failures_{stamp}.json").write_text(
                json.dumps(failures, indent=2), encoding="utf-8")

    _print_summary(results, failures, domain_name)
    return (results, failures) if return_failures else results


# =========================================================
# EXPORTERS
# =========================================================
def _pct(v):
    return "" if v is None else round(v * 100, 1)


def _export_json(results: list, path: Path):
    path.write_text(json.dumps([asdict(r) for r in results], indent=2, default=str),
                    encoding="utf-8")


def _export_csv(results: list, path: Path):
    rows = [{
        "Rank": r.rank, "Name": r.name, "Email": r.email, "Phone": r.phone,
        "Location": r.location, "Companies": ", ".join(r.companies) or "N/A",
        "Final Score %": _pct(r.final_score), "Semantic %": _pct(r.semantic_score),
        "Skill %": _pct(r.skill_score), "Exp Score %": _pct(r.total_exp_score),
        "Role Exp Score %": _pct(r.role_exp_score), "Total Exp Years": r.total_exp_years,
        "Domain": r.domain, "Band": r.band, "Decision": r.decision,
        "Matched Skills": ", ".join(r.matched_skills),
        "Implied Skills": ", ".join(r.implied_skills),
        "Missing Skills": ", ".join(r.missing_skills),
        "LinkedIn": r.linkedin, "GitHub": r.github, "Parse Method": r.parse_method,
        "Parse Confidence": _pct(r.parse_confidence), "Needs Review": r.needs_review,
        "File": Path(r.file_path).name,
    } for r in results]
    fieldnames = list(rows[0].keys()) if rows else ["Rank", "Name"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


# =========================================================
# SUMMARY
# =========================================================
def summarize_decisions(results: list) -> dict:
    counts = {"strong": 0, "partial": 0, "low": 0, "needs_review": 0}
    for r in results:
        counts[getattr(r, "band", None) or decision_band(r.final_score)] += 1
        counts["needs_review"] += int(bool(r.needs_review))
    return counts


def _print_summary(results: list, failures: list, domain: str):
    counts = summarize_decisions(results)
    log.info(
        "%s: %d ranked (strong %d, partial %d, low %d, needs review %d), %d failed",
        domain, len(results), counts["strong"], counts["partial"], counts["low"],
        counts["needs_review"], len(failures),
    )
    log.info(DECISION_NOTICE)
