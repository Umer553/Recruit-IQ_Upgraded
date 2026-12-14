"""
Result exports: JSON, CSV and Markdown. Every report carries the
decision-support notice.

Blind mode replaces names, contact details and file names with candidate IDs
and redacts those strings from quoted evidence. The ID -> identity mapping is
written to a separate file so identities can be restored after review.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from recruitiq import __version__
from recruitiq.pipeline import CandidateResult, ScreeningRun, summarize_decisions
from recruitiq.scoring import BAND_LABELS, DECISION_NOTICE

IDENTITY_FIELDS = ("name", "email", "phone", "linkedin", "github", "location", "companies",
                   "file", "file_path")


def _redactor(r: CandidateResult):
    secrets = [s for s in (r.email, r.phone, r.linkedin, r.github) if s]
    if r.name and r.name_source != "failed":
        secrets += [p for p in r.name.split() if len(p) > 2]
    secrets.append(Path(r.file).stem)
    # whole words only: a short name token must not match inside other words ("Ali" in "quality")
    alternatives = "|".join(re.escape(s) for s in sorted(set(secrets), key=len, reverse=True))
    pattern = re.compile(rf"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])",
                         re.IGNORECASE) if secrets else None

    def redact(value):
        if pattern is None:
            return value
        if isinstance(value, str):
            return pattern.sub("[redacted]", value)
        if isinstance(value, list):
            return [redact(v) for v in value]
        if isinstance(value, dict):
            return {k: redact(v) for k, v in value.items()}
        return value

    return redact


def candidate_dict(r: CandidateResult, blind: bool = False) -> dict:
    d = r.to_dict()
    if blind:
        redact = _redactor(r)
        for key in IDENTITY_FIELDS:
            d[key] = None
        d["name"] = r.candidate_id
        d["reasons"] = redact(d["reasons"])
        d["jobs"] = redact(d["jobs"])
        d["warnings"] = redact(d["warnings"])
    return d


def run_dict(run: ScreeningRun, blind: bool = False) -> dict:
    return {
        "recruitiq_version": __version__,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "notice": DECISION_NOTICE,
        "blind": blind,
        "job": run.requirements.to_dict(),
        "summary": {**summarize_decisions(run.results), "ranked": len(run.results),
                    "failed": len(run.failures)},
        "candidates": [candidate_dict(r, blind) for r in run.results],
        "failures": [{**f, "file": None} if blind else f for f in run.failures],
    }


def write_json(run: ScreeningRun, path: Path, blind: bool = False) -> Path:
    path.write_text(json.dumps(run_dict(run, blind), indent=2, default=str), encoding="utf-8")
    return path


def _pct(v):
    return "" if v is None else round(v * 100, 1)


def write_csv(run: ScreeningRun, path: Path, blind: bool = False) -> Path:
    fields = ["Rank", "Candidate", "Name", "Email", "Phone", "Final Score %", "Band",
              "Must-haves met", "Nice-to-haves met", "Skills %", "Experience %", "Role Exp %",
              "Semantic %", "Total Exp Years", "Required Years", "Domain",
              "Requirements not found", "Parse Method", "Needs Review", "File", "SHA-256"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in run.results:
            c = r.components
            writer.writerow({
                "Rank": r.rank, "Candidate": r.candidate_id,
                "Name": "" if blind else r.name, "Email": "" if blind else (r.email or ""),
                "Phone": "" if blind else (r.phone or ""),
                "Final Score %": _pct(r.final_score), "Band": BAND_LABELS[r.band],
                "Must-haves met": f"{r.must_met}/{r.must_total}",
                "Nice-to-haves met": f"{r.nice_met}/{r.nice_total}",
                "Skills %": _pct(c["skills"]), "Experience %": _pct(c["total_exp"]),
                "Role Exp %": _pct(c["role_exp"]), "Semantic %": _pct(c["semantic"]),
                "Total Exp Years": r.total_exp_years, "Required Years": r.required_exp_years,
                "Domain": run.requirements.domain,
                "Requirements not found": "; ".join(i["requirement"] for i in r.requirements
                                                    if i["status"] != "met"),
                "Parse Method": r.parse_method, "Needs Review": r.needs_review,
                "File": "" if blind else r.file, "SHA-256": r.sha256,
            })
    return path


def write_markdown(run: ScreeningRun, path: Path, blind: bool = False) -> Path:
    req = run.requirements
    lines = [f"# Screening report: {req.title or 'job description'}", ""]
    lines.append(f"- Domain: {req.domain}")
    lines.append("- Must-have: " + (", ".join(s.label for s in req.must_have) or "none recognised"))
    lines.append("- Nice-to-have: " + (", ".join(s.label for s in req.nice_to_have) or "none"))
    yrs = (f"{req.min_years:g}-{req.max_years:g}" if req.min_years is not None and req.max_years
           else f"{req.required_years:g}+")
    lines.append(f"- Experience: {yrs} years ({req.years_source})")
    lines += ["", "| Rank | Candidate | Score | Band | Must-haves |", "|---|---|---|---|---|"]
    for r in run.results:
        who = r.candidate_id if blind else f"{r.name} ({r.candidate_id})"
        lines.append(f"| {r.rank} | {who} | {r.final_score * 100:.1f}% | {BAND_LABELS[r.band]} | "
                     f"{r.must_met}/{r.must_total} |")
    for r in run.results:
        d = candidate_dict(r, blind)
        lines += ["", f"## {r.rank}. {d['name'] if blind else r.name}", ""]
        lines += [f"- {reason}" for reason in d["reasons"]]
        if r.needs_review:
            why = "; ".join(d["warnings"]) or "low parse confidence or no name found"
            lines.append(f"- Flagged for manual review: {why}")
    if run.failures:
        lines += ["", "## Files that could not be processed", ""]
        lines += [f"- {'(file hidden)' if blind else f['file']}: {f['reason']}" for f in run.failures]
    lines += ["", "---", "", DECISION_NOTICE, ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_identity_map(run: ScreeningRun, path: Path) -> Path:
    mapping = {r.candidate_id: {"name": r.name, "email": r.email, "phone": r.phone,
                                "file": r.file, "sha256": r.sha256} for r in run.results}
    path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    return path


WRITERS = {"json": ("results", ".json", write_json), "csv": ("results", ".csv", write_csv),
           "md": ("report", ".md", write_markdown)}


def write_outputs(run: ScreeningRun, out_dir, formats=("json", "csv"), blind: bool = False,
                  stamp: str | None = None) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    written: dict[str, Path] = {}
    for fmt in formats:
        prefix, ext, writer = WRITERS[fmt]
        written[fmt] = writer(run, out_dir / f"{prefix}_{stamp}{ext}", blind)
    if run.failures:
        p = out_dir / f"failures_{stamp}.json"
        p.write_text(json.dumps(run_dict(run, blind)["failures"], indent=2), encoding="utf-8")
        written["failures"] = p
    if blind:
        written["identity_map"] = write_identity_map(run, out_dir / f"identity_map_{stamp}.json")
    return written
