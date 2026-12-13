"""
Public benchmark: Fit vs No Fit on resume-JD pairs.

Data: cnamuangtoun/resume-job-description-fit (train/test, ~8k pairs) and
Philseok/resume_fit_data (334 pairs), both labelled No Fit / Potential Fit /
Good Fit. Neither states a license, so files are read from a local path and
never committed. Download them yourself and pass --benchmark-data DIR.

Caveats built into the method (see eval/results.md):
* Labels are weakly reliable (a re-labelling study reports kappa ~0.32 for
  fit vs no fit), so only Fit (Good or Potential) vs No Fit is reported.
* Most test resumes also appear in the training split, which inflates any
  learned baseline; overlap is measured and reported.
* Every method is compared with a job-ignoring baseline (resume only) and a
  job-only baseline (JD only). If those score as well as job-aware methods,
  the benchmark is measuring resumes or jobs, not fit.
* Thresholds are not tuned on this data.
"""

from __future__ import annotations

import csv
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from eval.metrics import bootstrap_ci, precision_at_k, roc_auc

# "Present" in these resumes resolves to a fixed date so results are reproducible.
BENCHMARK_TODAY = date(2024, 12, 31)
FIT_LABELS = {"good fit": 1, "potential fit": 1, "no fit": 0}


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def _read_csv(path: Path) -> list[dict]:
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))  # long resumes; Windows-safe limit
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _read_parquet(path: Path) -> list[dict]:
    try:
        import pyarrow.parquet as pq
    except ImportError as e:  # pragma: no cover - depends on the optional extra
        raise SystemExit("Reading .parquet needs pyarrow: pip install -e \".[eval]\"") from e
    return pq.read_table(path).to_pylist()


def load_pairs(source) -> list[dict]:
    """Rows with resume, jd, label (0/1), raw_label, split, source - from a file or a folder."""
    source = Path(source)
    files = ([source] if source.is_file()
             else sorted(p for p in source.rglob("*") if p.suffix.lower() in (".csv", ".parquet")))
    rows = []
    for f in files:
        records = _read_parquet(f) if f.suffix.lower() == ".parquet" else _read_csv(f)
        split = "test" if "test" in f.stem.lower() else "train"
        for r in records:
            raw = str(r.get("label", "")).strip()
            if raw.lower() not in FIT_LABELS:
                continue
            rows.append({"resume": r.get("resume_text") or "", "jd": r.get("job_description_text") or "",
                         "label": FIT_LABELS[raw.lower()], "raw_label": raw, "split": split,
                         "source": f.name})
    return rows


# ---------------------------------------------------------------------------
# Scorers
# ---------------------------------------------------------------------------
_TOKEN = re.compile(r"[a-z][a-z0-9+#.]*")


def _tokens(text: str) -> list[str]:
    return [t.strip(".") for t in _TOKEN.findall(text.lower()) if len(t.strip(".")) > 1]


class Tfidf:
    """Minimal TF-IDF (log tf, smoothed idf, l2 norm), fitted without labels."""

    def __init__(self, docs: list[str]):
        df = Counter()
        for d in docs:
            df.update(set(_tokens(d)))
        n = len(docs)
        self.idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}

    def vec(self, text: str) -> dict[str, float]:
        tf = Counter(_tokens(text))
        v = {t: (1 + math.log(c)) * self.idf.get(t, 0.0) for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / norm for t, x in v.items()}

    @staticmethod
    def cosine(a: dict, b: dict) -> float:
        if len(a) > len(b):
            a, b = b, a
        return sum(x * b.get(t, 0.0) for t, x in a.items())


def score_recruitiq(rows: list[dict]) -> list[float]:
    from recruitiq.extraction.experience import extract_work_experience
    from recruitiq.extraction.skills import extract_skills
    from recruitiq.parsing.text import clean_text
    from recruitiq.requirements import parse_requirements
    from recruitiq.scoring import compute_match_score

    req_cache: dict[str, object] = {}
    scores = []
    for r in rows:
        if r["jd"] not in req_cache:
            req_cache[r["jd"]] = parse_requirements(r["jd"])
        req = req_cache[r["jd"]]
        text = clean_text(r["resume"])
        skills = extract_skills(text, extra_terms=req.all_terms)
        exp = extract_work_experience(text, today=BENCHMARK_TODAY)
        scores.append(compute_match_score(text, req, skills, exp)["final_score"])
    return scores


def score_tfidf(rows: list[dict]) -> list[float]:
    model = Tfidf([r["resume"] for r in rows] + list({r["jd"] for r in rows}))
    jd_vecs = {jd: model.vec(jd) for jd in {r["jd"] for r in rows}}
    return [Tfidf.cosine(model.vec(r["resume"]), jd_vecs[r["jd"]]) for r in rows]


def score_resume_length(rows: list[dict]) -> list[float]:
    """Job-ignoring, unsupervised: longer resumes score higher."""
    return [float(len(r["resume"].split())) for r in rows]


def _learned(train: list[dict], test: list[dict], field: str) -> list[float] | None:
    """Logistic regression on TF-IDF of one field only (resume OR jd). Needs scikit-learn."""
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
    except ImportError:
        return None
    vec = TfidfVectorizer(sublinear_tf=True, min_df=2, max_features=50000)
    x_train = vec.fit_transform([r[field] for r in train])
    clf = LogisticRegression(max_iter=2000, C=1.0)
    clf.fit(x_train, [r["label"] for r in train])
    return list(clf.predict_proba(vec.transform([r[field] for r in test]))[:, 1])


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
def _per_job_precision(rows, scores, k: int) -> tuple[float | None, int]:
    groups = defaultdict(list)
    for r, s in zip(rows, scores):
        groups[r["jd"]].append((r["label"], s))
    vals = []
    for items in groups.values():
        labels = [lab for lab, _ in items]
        if len(items) >= k and 0 < sum(labels) < len(labels):
            vals.append(precision_at_k(labels, [s for _, s in items], k))
    return (sum(vals) / len(vals) if vals else None), len(vals)


def evaluate(rows: list[dict], methods: dict[str, list[float]], k: int = 3) -> dict:
    labels = [r["label"] for r in rows]
    out = {"pairs": len(rows), "jobs": len({r["jd"] for r in rows}),
           "fit_rate": sum(labels) / len(labels), "label_counts": dict(Counter(r["raw_label"] for r in rows)),
           "methods": {}}
    for name, scores in methods.items():
        if scores is None:
            out["methods"][name] = {"skipped": "scikit-learn not installed"}
            continue
        auc = roc_auc(labels, scores)
        lo, hi = bootstrap_ci(labels, scores, n=500)
        p_at_k, n_jobs = _per_job_precision(rows, scores, k)
        out["methods"][name] = {"roc_auc": auc, "auc_ci95": [lo, hi], f"precision_at_{k}": p_at_k,
                                "jobs_for_precision": n_jobs}
    return out


def overlap_report(train: list[dict], test: list[dict]) -> dict:
    train_resumes = {r["resume"].strip() for r in train}
    train_jds = {r["jd"].strip() for r in train}
    test_resumes = {r["resume"].strip() for r in test}
    test_jds = {r["jd"].strip() for r in test}
    return {"test_unique_resumes": len(test_resumes),
            "test_resumes_also_in_train": len(test_resumes & train_resumes),
            "test_unique_jobs": len(test_jds), "test_jobs_also_in_train": len(test_jds & train_jds)}


def run(source, include_learned: bool = True, limit: int | None = None) -> dict:
    rows = load_pairs(source)
    if not rows:
        raise SystemExit(f"No labelled pairs found in {source}")
    results: dict = {"source": str(Path(source).name), "today_for_present": BENCHMARK_TODAY.isoformat()}
    by_file = defaultdict(list)
    for r in rows:
        by_file[r["source"]].append(r)
    train = [r for r in rows if r["split"] == "train"]
    test = [r for r in rows if r["split"] == "test"]
    if limit:
        test = test[:limit]

    if test and train:
        results["overlap"] = overlap_report(train, test)
        methods = {
            "recruitiq": score_recruitiq(test),
            "tfidf_cosine (job-aware)": score_tfidf(test),
            "resume_length (job-ignoring)": score_resume_length(test),
        }
        if include_learned:
            methods["learned_resume_only (job-ignoring)"] = _learned(train, test, "resume")
            methods["learned_jd_only (job-only)"] = _learned(train, test, "jd")
        results["test_split"] = evaluate(test, methods)
    else:  # single split (e.g. Philseok): unsupervised methods only
        data = rows[:limit] if limit else rows
        results["all_pairs"] = evaluate(data, {
            "recruitiq": score_recruitiq(data),
            "tfidf_cosine (job-aware)": score_tfidf(data),
            "resume_length (job-ignoring)": score_resume_length(data),
        })
    return results
