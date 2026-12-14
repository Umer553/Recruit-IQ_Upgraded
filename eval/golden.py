"""
Golden set: 30 synthetic resume-JD pairs labelled by a human.

    python -m eval.golden build                 # (re)write the kit under eval/golden/
    python -m eval.golden import labels.xlsx    # copy labels from the labelling workbook
    python -m eval.run --write                  # evaluate once labels exist

Labels live in eval/golden/labels.csv (overall fit per pair) and, optionally,
eval/golden/requirement_labels.csv (one row per JD requirement line). Once
labels exist this module:
* measures how well RecruitIQ's score orders the pairs (AUC, Spearman),
* measures agreement of the current bands with the human labels,
* fits band thresholds on the labels and reports leave-one-out accuracy
  (so the reported number is not fitted to the same labels),
* compares requirement-level judgements where both exist,
* gates future changes against eval/golden/baseline.json.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

from eval.golden_data import JOBS, RESUMES
from eval.metrics import cohen_kappa, roc_auc

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
GOLDEN_TODAY = date(2026, 12, 15)
LEVELS = {"low": 0, "partial": 1, "strong": 2}
LABEL_FIELDS = ["pair_id", "job_id", "job_title", "resume_file", "overall", "interview", "notes", "labeller"]
REQ_FIELDS = ["pair_id", "job_id", "requirement", "kind", "label", "evidence", "notes", "labeller"]

# Structured-screening rule used to turn requirement-level judgements into an
# overall label (job-related must-haves only, the same rule for everyone):
#   met = 1, partial = 0.5, not_found = 0 per must-have line; r = their mean
#   strong  : r >= 0.85 and no must-have not found
#   partial : r >= 0.5
#   low     : otherwise
#   interview: yes for strong, and for partial with r >= 0.6
_RULE_POINTS = {"met": 1.0, "partial": 0.5, "not_found": 0.0}


def derive_overall(must_labels: list[str]) -> tuple[str, str, float]:
    """(overall, interview, r) from the must-have requirement labels of one pair."""
    if not must_labels:
        raise ValueError("no must-have labels")
    r = sum(_RULE_POINTS[x] for x in must_labels) / len(must_labels)
    if r >= 0.85 and "not_found" not in must_labels:
        overall = "strong"
    elif r >= 0.5:
        overall = "partial"
    else:
        overall = "low"
    interview = "yes" if overall == "strong" or (overall == "partial" and r >= 0.6) else "no"
    return overall, interview, round(r, 3)
_NICE = re.compile(r"^\s*(nice to have|preferred|desirable|bonus)\b", re.IGNORECASE)
_REQ = re.compile(r"^\s*(requirements?|what you'll need|qualifications)\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Kit
# ---------------------------------------------------------------------------
def job_title(job_id: str) -> str:
    return JOBS[job_id][1].strip().splitlines()[0]


def requirement_lines(jd: str) -> list[tuple[str, str]]:
    """(bullet text, must|nice) for every bulleted requirement line under a header."""
    out, section = [], None
    for line in jd.splitlines():
        if _NICE.match(line):
            section = "nice"
        elif _REQ.match(line):
            section = "must"
        elif section and line.strip().startswith("- "):
            out.append((line.strip()[2:], section))
    return out


def build(directory: Path = GOLDEN_DIR) -> None:
    (directory / "jobs").mkdir(parents=True, exist_ok=True)
    (directory / "resumes").mkdir(parents=True, exist_ok=True)
    for jid, (_, text) in JOBS.items():
        (directory / "jobs" / f"{jid}.txt").write_text(text, encoding="utf-8")
    for rid, (_, text) in RESUMES.items():
        (directory / "resumes" / f"{rid}.txt").write_text(text, encoding="utf-8")

    labels_path = directory / "labels.csv"
    if not labels_path.exists():  # never overwrite human labels
        with open(labels_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=LABEL_FIELDS)
            w.writeheader()
            for rid, (jid, _) in RESUMES.items():
                w.writerow({"pair_id": rid, "job_id": jid, "job_title": job_title(jid),
                            "resume_file": f"resumes/{rid}.txt"})
    req_path = directory / "requirement_labels.csv"
    if not req_path.exists():
        with open(req_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=REQ_FIELDS)
            w.writeheader()
            for rid, (jid, _) in RESUMES.items():
                for text, kind in requirement_lines(JOBS[jid][1]):
                    w.writerow({"pair_id": rid, "job_id": jid, "requirement": text, "kind": kind})

    parts = ["# Golden set reading packet", "",
             "Read each job, then its resumes. Label in `labels.csv` (see LABELLING.md).", ""]
    for jid, (_, jd) in JOBS.items():
        parts += [f"## {jid}: {job_title(jid)}", "", "```text", jd.strip(), "```", ""]
        for rid, (rj, text) in RESUMES.items():
            if rj == jid:
                parts += [f"### {rid} (pair {rid}, job {jid})", "", "```text", text.strip(), "```", ""]
    (directory / "PACKET.md").write_text("\n".join(parts), encoding="utf-8")


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------
def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def load_labels(directory: Path = GOLDEN_DIR) -> list[dict]:
    rows = []
    for r in _read(directory / "labels.csv"):
        overall = (r.get("overall") or "").strip().lower()
        if overall in LEVELS:
            rows.append({**r, "overall": overall,
                         "interview": (r.get("interview") or "").strip().lower()})
    return rows


def _write(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def import_workbook(path, directory: Path = GOLDEN_DIR, labeller: str = "human") -> dict:
    """Copy labels from the labelling workbook (.xlsx, tabs 'Overall' and
    'Requirements') into labels.csv and requirement_labels.csv. Only non-empty
    cells overwrite; rows are matched by pair (and requirement text)."""
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)

    def rows(sheet: str) -> list[list]:
        if sheet not in wb.sheetnames:
            return []
        return [["" if v is None else str(v).strip() for v in r]
                for r in list(wb[sheet].iter_rows(values_only=True))[1:]]

    counts = {"overall": 0, "requirements": 0}
    overall = {r[0]: r for r in rows("Overall") if r and r[0]}
    labels = _read(directory / "labels.csv")
    for r in labels:
        got = overall.get(r["pair_id"])
        if got and got[2]:
            r["overall"], r["interview"] = got[2].lower(), got[3].lower()
            r["notes"] = got[4] if len(got) > 4 else ""
            r["labeller"] = labeller
            counts["overall"] += 1
    _write(directory / "labels.csv", LABEL_FIELDS, labels)

    req = {(r[0], r[2]): r for r in rows("Requirements") if r and r[0]}
    req_rows = _read(directory / "requirement_labels.csv")
    for r in req_rows:
        got = req.get((r["pair_id"], r["requirement"]))
        if got and len(got) > 4 and got[4]:
            r["label"] = got[4].lower()
            r["evidence"] = got[5] if len(got) > 5 else ""
            r["notes"] = got[6] if len(got) > 6 else ""
            r["labeller"] = labeller
            counts["requirements"] += 1
    _write(directory / "requirement_labels.csv", REQ_FIELDS, req_rows)
    return counts


# ---------------------------------------------------------------------------
# Scoring the pairs
# ---------------------------------------------------------------------------
def score_pairs() -> dict[str, dict]:
    from recruitiq.extraction.experience import extract_work_experience
    from recruitiq.extraction.skills import extract_skills
    from recruitiq.parsing.text import clean_text
    from recruitiq.requirements import parse_requirements
    from recruitiq.scoring import compute_match_score

    reqs = {jid: parse_requirements(text) for jid, (_, text) in JOBS.items()}
    out = {}
    for rid, (jid, text) in RESUMES.items():
        req, text = reqs[jid], clean_text(text)
        skills = extract_skills(text, extra_terms=req.all_terms)
        exp = extract_work_experience(text, today=GOLDEN_TODAY)
        match = compute_match_score(text, req, skills, exp)
        out[rid] = {"score": match["final_score"], "skills": skills, "job_id": jid}
    return out


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------
def _bands(scores, t_partial, t_strong):
    return [2 if s >= t_strong else 1 if s >= t_partial else 0 for s in scores]


def fit_thresholds(scores: list[float], levels: list[int]) -> tuple[float, float, float]:
    """(t_partial, t_strong, accuracy) maximising exact agreement; ties -> kappa, then wider bands."""
    grid = [round(x / 100, 2) for x in range(5, 100)]
    best = None
    for tp in grid:
        for ts in grid:
            if ts <= tp:
                continue
            pred = _bands(scores, tp, ts)
            acc = sum(p == y for p, y in zip(pred, levels)) / len(levels)
            kap = cohen_kappa(pred, levels)
            key = (acc, kap, ts - tp)
            if best is None or key > best[0]:
                best = (key, tp, ts)
    return best[1], best[2], best[0][0]


def loo_accuracy(scores: list[float], levels: list[int]) -> float:
    hits = 0
    for i in range(len(scores)):
        tp, ts, _ = fit_thresholds(scores[:i] + scores[i + 1:], levels[:i] + levels[i + 1:])
        hits += _bands([scores[i]], tp, ts)[0] == levels[i]
    return hits / len(scores)


def _spearman(x: list[float], y: list[float]) -> float:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r

    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = sum((a - mx) ** 2 for a in rx) ** 0.5
    sy = sum((b - my) ** 2 for b in ry) ** 0.5
    return cov / (sx * sy) if sx and sy else 0.0


# ---------------------------------------------------------------------------
# Evaluation and gate
# ---------------------------------------------------------------------------
def _requirement_agreement(scored: dict, directory: Path) -> dict | None:
    """Library verdict per JD line (all skill groups on the line met / some / none)
    vs the human label, for lines where the library recognises at least one skill."""
    rows = [r for r in _read(directory / "requirement_labels.csv")
            if (r.get("label") or "").strip().lower() in ("met", "partial", "not_found")]
    if not rows:
        return None
    from recruitiq.extraction.skills import SkillMatcher, extract_jd_terms
    from recruitiq.requirements import _groups_in_line

    terms = {jid: extract_jd_terms(text) for jid, (_, text) in JOBS.items()}
    agree = assessed = 0
    for r in rows:
        pair = scored[r["pair_id"]]
        groups = _groups_in_line(r["requirement"], terms[pair["job_id"]])
        if not groups:
            continue
        matcher = SkillMatcher(pair["skills"])
        met = sum(any(matcher.match(o)[0] for o in g) for g in groups)
        library = "met" if met == len(groups) else "partial" if met else "not_found"
        assessed += 1
        agree += library == r["label"].strip().lower()
    return {"human_rows": len(rows), "rows_library_could_assess": assessed,
            "agreement": agree / assessed if assessed else None}


def evaluate(directory: Path = GOLDEN_DIR) -> dict:
    from recruitiq.scoring import BAND_THRESHOLDS

    labels = load_labels(directory)
    if not labels:
        return {"status": "unlabelled", "pairs": len(RESUMES)}
    scored = score_pairs()
    ids = [r["pair_id"] for r in labels]
    scores = [scored[i]["score"] for i in ids]
    levels = [LEVELS[r["overall"]] for r in labels]
    labellers = sorted({(r.get("labeller") or "unspecified").strip() or "unspecified" for r in labels})
    out = {"status": "labelled", "pairs_labelled": len(labels), "pairs_total": len(RESUMES),
           "labellers": labellers,
           "label_counts": {k: levels.count(v) for k, v in LEVELS.items()},
           "spearman": _spearman(scores, [float(v) for v in levels])}
    for name, positive in (("auc_strong_vs_rest", {2}), ("auc_fit_vs_low", {1, 2})):
        ys = [int(v in positive) for v in levels]
        out[name] = roc_auc(ys, scores) if 0 < sum(ys) < len(ys) else None
    current = _bands(scores, BAND_THRESHOLDS["partial"], BAND_THRESHOLDS["strong"])
    out["current_bands"] = {"thresholds": dict(BAND_THRESHOLDS),
                            "accuracy": sum(p == y for p, y in zip(current, levels)) / len(levels),
                            "kappa": cohen_kappa(current, levels)}
    if len(set(levels)) == 3 and len(labels) >= 10:
        tp, ts, acc = fit_thresholds(scores, levels)
        out["fitted_bands"] = {"thresholds": {"partial": tp, "strong": ts}, "accuracy_in_sample": acc,
                               "accuracy_leave_one_out": loo_accuracy(scores, levels)}
    interview = [(s, r["interview"]) for s, r in zip(scores, labels) if r["interview"] in ("yes", "no")]
    if interview and 0 < sum(i == "yes" for _, i in interview) < len(interview):
        out["auc_interview"] = roc_auc([int(i == "yes") for _, i in interview], [s for s, _ in interview])
    out["requirements"] = _requirement_agreement(scored, directory)
    from recruitiq.scoring import decision_band

    out["per_pair"] = {i: {"job": r["job_id"], "score": scored[i]["score"], "label": r["overall"],
                           "band": decision_band(scored[i]["score"])} for i, r in zip(ids, labels)}
    return out


GATE_TOLERANCE = 0.03
GATED_METRICS = ("auc_strong_vs_rest", "auc_fit_vs_low", "spearman")


def check_gate(result: dict, directory: Path = GOLDEN_DIR) -> list[str]:
    """Problems compared with baseline.json (empty list = pass)."""
    path = directory / "baseline.json"
    if result.get("status") != "labelled" or not path.exists():
        return []
    baseline = json.loads(path.read_text(encoding="utf-8"))
    problems = []
    for m in GATED_METRICS:
        if baseline.get(m) is not None and result.get(m) is not None \
                and result[m] < baseline[m] - GATE_TOLERANCE:
            problems.append(f"{m} fell from {baseline[m]:.3f} to {result[m]:.3f}")
    return problems


def save_baseline(result: dict, directory: Path = GOLDEN_DIR) -> Path:
    path = directory / "baseline.json"
    path.write_text(json.dumps({m: result.get(m) for m in GATED_METRICS}, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        build()
        print(f"Golden kit written to {GOLDEN_DIR}")
    elif sys.argv[1:2] == ["import"] and len(sys.argv) == 3:
        print(json.dumps(import_workbook(sys.argv[2]), indent=2))
    else:
        print(json.dumps(evaluate(), indent=2))
