"""
Screening pipeline: parse -> extract -> score -> rank.

No resume is dropped silently: anything that can't be processed is returned
as a failure with its reason.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from recruitiq.config import Settings
from recruitiq.extraction.contact import extract_contact_info
from recruitiq.extraction.experience import extract_work_experience
from recruitiq.extraction.skills import extract_skills
from recruitiq.parsing import SUPPORTED_EXTENSIONS, extract_text
from recruitiq.requirements import JobRequirements, parse_requirements
from recruitiq.scoring import band_label, compute_match_score, decision_band, explain

log = logging.getLogger(__name__)

MIN_TEXT_CHARS = 50


@dataclass
class CandidateResult:
    rank: int
    candidate_id: str
    name: str
    name_source: str
    email: str | None
    phone: str | None
    linkedin: str | None
    github: str | None
    location: str | None
    companies: list

    final_score: float
    band: str
    decision: str
    components: dict
    scoring_weights: dict
    reasons: list

    requirements: list            # per-requirement status
    must_met: int
    must_total: int
    nice_met: int
    nice_total: int
    skills_found: list

    total_exp_years: float
    total_exp_months: float
    role_exp_months: float | None
    required_exp_years: float
    jobs: list
    gaps: list

    file: str
    file_path: str
    sha256: str
    parse_method: str
    parse_confidence: float
    page_count: int
    layouts: list
    needs_review: bool
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScreeningRun:
    requirements: JobRequirements
    results: list[CandidateResult]
    failures: list[dict]
    settings: Settings
    jd_sha256: str
    inputs: list[dict]
    started_at: str
    finished_at: str


class ResumeProcessingError(Exception):
    pass


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def collect_resume_paths(resumes) -> list[Path]:
    """A folder (searched recursively) or an iterable of files -> sorted supported paths."""
    if isinstance(resumes, (str, Path)):
        root = Path(resumes)
        if root.is_file():
            return [root]
        return sorted(p for p in root.rglob("*")
                      if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)
    return sorted(Path(p) for p in resumes)


def score_resume(path, requirements: JobRequirements, settings: Settings | None = None,
                 jd_text: str | None = None) -> CandidateResult:
    """Full pipeline for one resume. Raises ResumeProcessingError with a reason."""
    settings = settings or Settings()
    path = Path(path)
    try:
        parsed = extract_text(path)
    except Exception as e:
        raise ResumeProcessingError(f"could not read file: {e}") from e
    if len(parsed.text.strip()) < MIN_TEXT_CHARS:
        reason = "; ".join(parsed.warnings) or "no text could be extracted"
        raise ResumeProcessingError(f"insufficient text ({reason})")

    contact = extract_contact_info(parsed.text, filename=path.name, name_hints=parsed.title_lines,
                                   use_bert=settings.use_bert_ner)
    skills = extract_skills(parsed.text, extra_terms=requirements.all_terms)
    exp = extract_work_experience(parsed.text, today=settings.today)
    match = compute_match_score(parsed.text, requirements, skills, exp,
                                use_semantic=settings.use_semantic, jd_text=jd_text)
    final = match["final_score"]
    req = match["requirements"]

    return CandidateResult(
        rank=0, candidate_id="",
        name=contact["name"] or path.stem, name_source=contact["name_source"],
        email=contact["email"], phone=contact["phone"], linkedin=contact["linkedin"],
        github=contact["github"], location=contact["location"], companies=contact["companies"],
        final_score=final, band=decision_band(final), decision=band_label(final),
        components=match["components"], scoring_weights=match["scoring_weights_used"],
        reasons=explain(match, requirements, parsed.text),
        requirements=req["items"], must_met=req["must_met"], must_total=req["must_total"],
        nice_met=req["nice_met"], nice_total=req["nice_total"], skills_found=skills,
        total_exp_years=exp.total_years, total_exp_months=exp.total_months,
        role_exp_months=match["role_exp_months"], required_exp_years=match["required_exp_years"],
        jobs=exp.jobs, gaps=exp.gaps,
        file=path.name, file_path=str(path), sha256=sha256_file(path),
        parse_method=parsed.extraction_method, parse_confidence=parsed.confidence,
        page_count=parsed.page_count, layouts=parsed.layouts,
        needs_review=contact["name"] is None or parsed.confidence < 0.5 or bool(parsed.warnings),
        warnings=parsed.warnings + match["warnings"],
    )


def screen(jd_text: str, resumes, settings: Settings | None = None,
           requirements: JobRequirements | None = None) -> ScreeningRun:
    """Screen every resume against one JD. ``resumes`` is a folder or a list of files."""
    settings = settings or Settings()
    started = datetime.now(UTC)
    requirements = requirements or parse_requirements(jd_text, allow_llm=settings.allow_llm)
    if settings.network_features:
        log.warning("Network features enabled: %s", ", ".join(settings.network_features))

    results: list[CandidateResult] = []
    failures: list[dict] = []
    inputs: list[dict] = []
    for path in collect_resume_paths(resumes):
        try:
            digest = sha256_file(path)
            inputs.append({"file": path.name, "sha256": digest, "bytes": path.stat().st_size})
            results.append(score_resume(path, requirements, settings, jd_text=jd_text))
        except ResumeProcessingError as e:
            failures.append({"file": path.name, "reason": str(e)})
        except Exception as e:  # unexpected bug: report it, never drop silently
            log.exception("Unexpected error on %s", path.name)
            failures.append({"file": path.name, "reason": f"internal error: {e!r}"})

    results.sort(key=lambda r: (-r.final_score, r.name.lower(), r.file))
    for i, r in enumerate(results, 1):
        r.rank = i
        r.candidate_id = f"C{i:03d}"

    return ScreeningRun(
        requirements=requirements, results=results, failures=failures, settings=settings,
        jd_sha256=sha256_text(jd_text), inputs=inputs,
        started_at=started.isoformat(timespec="seconds"),
        finished_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def summarize_decisions(results) -> dict:
    counts = {"strong": 0, "partial": 0, "low": 0, "needs_review": 0}
    for r in results:
        counts[r.band] += 1
        counts["needs_review"] += int(bool(r.needs_review))
    return counts
