"""
Extraction accuracy on synthetic resumes with known ground truth.

Measured per resume: total experience months (exact, within +/-1 month,
absolute error), number of jobs recovered, per-job start/end dates, skills
precision/recall, whether the experience section was found, and whether the
candidate's name was extracted. Results are broken down by layout and by
date format.
"""

from __future__ import annotations

import tempfile
from collections import defaultdict
from pathlib import Path

from eval import synthetic
from eval.metrics import micro_prf
from recruitiq.extraction.contact import extract_contact_info
from recruitiq.extraction.experience import extract_work_experience
from recruitiq.extraction.sections import header_kind
from recruitiq.extraction.skills import extract_skills
from recruitiq.parsing import extract_text


def _job_dates_match(c: synthetic.Candidate, jobs: list[dict]) -> int:
    """How many true jobs have an extracted job with the same start and end month."""
    now = (synthetic.TODAY.year, synthetic.TODAY.month)
    found = {(j["start"], j["end"]) for j in jobs}
    hits = 0
    for job in c.jobs:
        start = f"{job.start[0]}-{job.start[1]:02d}"
        e = job.end or now
        end = f"{e[0]}-{e[1]:02d}"
        hits += (start, end) in found
    return hits


def evaluate_one(c: synthetic.Candidate, path: Path) -> dict:
    parsed = extract_text(path)
    exp = extract_work_experience(parsed.text, today=synthetic.TODAY)
    skills = set(extract_skills(parsed.text))
    name = extract_contact_info(parsed.text, filename=path.name, name_hints=parsed.title_lines)["name"]
    true_m = c.truth["total_months"]
    return {
        "id": c.id, "layout": c.layout, "date_format": c.date_format, "separator": c.separator,
        "parse_ok": bool(parsed.text.strip()) and not parsed.warnings,
        "layouts_detected": parsed.layouts,
        "section_found": any(header_kind(ln) == "experience" for ln in parsed.text.splitlines()),
        "true_months": true_m, "pred_months": exp.total_months,
        "abs_error": abs(exp.total_months - true_m),
        "true_jobs": len(c.jobs), "pred_jobs": exp.blocks_found,
        "job_dates_exact": _job_dates_match(c, exp.jobs),
        "skills_true": sorted(c.skills), "skills_pred": sorted(skills),
        "false_positive_skills": sorted(skills - set(c.skills)),
        "missed_skills": sorted(set(c.skills) - skills),
        "name_true": c.name, "name_pred": name,
    }


def _summary(rows: list[dict]) -> dict:
    n = len(rows)
    p, r, f = micro_prf([(set(x["skills_pred"]), set(x["skills_true"])) for x in rows])
    return {
        "n": n,
        "parse_ok": sum(x["parse_ok"] for x in rows) / n,
        "experience_exact": sum(x["abs_error"] == 0 for x in rows) / n,
        "experience_within_1m": sum(x["abs_error"] <= 1 for x in rows) / n,
        "experience_mae_months": sum(x["abs_error"] for x in rows) / n,
        "jobs_count_correct": sum(x["pred_jobs"] == x["true_jobs"] for x in rows) / n,
        "job_dates_exact": sum(x["job_dates_exact"] for x in rows) / sum(x["true_jobs"] for x in rows),
        "section_found": sum(x["section_found"] for x in rows) / n,
        "skills_precision": p, "skills_recall": r, "skills_f1": f,
        "name_correct": sum(x["name_pred"] == x["name_true"] for x in rows) / n,
    }


def run(n: int = 240, seed: int = 7, keep_dir: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        directory = keep_dir or Path(tmp)
        rows = [evaluate_one(c, path) for c, path in synthetic.generate(n, directory, seed)]
    by_layout, by_format = defaultdict(list), defaultdict(list)
    for x in rows:
        by_layout[x["layout"]].append(x)
        by_format[x["date_format"]].append(x)
    fp_counts: dict[str, int] = defaultdict(int)
    for x in rows:
        for s in x["false_positive_skills"]:
            fp_counts[s] += 1
    return {
        "n": n, "seed": seed,
        "overall": _summary(rows),
        "by_layout": {k: _summary(v) for k, v in sorted(by_layout.items())},
        "by_date_format": {k: _summary(v) for k, v in sorted(by_format.items())},
        "top_false_positive_skills": dict(sorted(fp_counts.items(), key=lambda kv: -kv[1])[:10]),
        "failures": [x for x in rows if x["abs_error"] > 1 or x["pred_jobs"] != x["true_jobs"]
                     or x["name_pred"] != x["name_true"]],
    }
