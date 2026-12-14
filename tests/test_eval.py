"""The evaluation harness: metrics, generator ground truth, benchmark and golden set."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval import benchmark, golden, metrics, synthetic  # noqa: E402


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def test_auc_known_values():
    assert metrics.roc_auc([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == 0.75
    assert metrics.roc_auc([0, 1], [0.5, 0.5]) == 0.5          # ties count half
    assert metrics.roc_auc([1, 0], [0.9, 0.1]) == 1.0


def test_kappa_and_prf():
    assert metrics.cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == 1.0
    assert metrics.prf({"x", "y"}, {"x"}) == (0.5, 1.0, pytest.approx(2 / 3))
    assert metrics.precision_at_k([1, 0, 1], [0.9, 0.8, 0.1], 2) == 0.5


# ---------------------------------------------------------------------------
# Synthetic ground truth
# ---------------------------------------------------------------------------
def test_true_months_merges_overlaps_and_counts_inclusively():
    jobs = [synthetic.Job("A", "X", (2020, 1), (2021, 12), []),
            synthetic.Job("B", "Y", (2021, 6), (2022, 3), []),
            synthetic.Job("C", "Z", (2023, 1), None, [])]
    assert synthetic.true_months(jobs, synthetic.TODAY) == 27 + 48


def test_generator_is_deterministic(tmp_path):
    a = [c.to_dict() for c, _ in synthetic.generate(6, tmp_path / "a", seed=3)]
    b = [c.to_dict() for c, _ in synthetic.generate(6, tmp_path / "b", seed=3)]
    assert a == b
    assert {c["layout"] for c in a} == set(synthetic.LAYOUTS)


def test_extraction_eval_runs_on_every_layout(tmp_path):
    from eval import extraction

    res = extraction.run(n=12, seed=5)
    assert set(res["by_layout"]) == set(synthetic.LAYOUTS)
    assert 0.0 <= res["overall"]["skills_precision"] <= 1.0


# ---------------------------------------------------------------------------
# Benchmark harness on a toy dataset
# ---------------------------------------------------------------------------
def _toy_dataset(folder: Path):
    jd = "Requirements:\n- Python\n- SQL\n- 2+ years of experience"
    fit = "EXPERIENCE\nData Analyst, Foo Ltd Jan 2019 - Dec 2023\n- Python and SQL reporting"
    nofit = "EXPERIENCE\nChef, Bar Bistro Jan 2019 - Dec 2023\n- Menu planning"
    for split, n in (("train", 20), ("test", 12)):
        with open(folder / f"{split}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["resume_text", "job_description_text", "label"])
            w.writeheader()
            for i in range(n):
                good = i % 2 == 0
                w.writerow({"resume_text": (fit if good else nofit) + f"\nref {split}{i}",
                            "job_description_text": jd if i % 3 else jd + "\n- Excel",
                            "label": ("Good Fit" if i % 4 == 0 else "Potential Fit") if good else "No Fit"})


def test_benchmark_runs_with_baselines_and_overlap(tmp_path):
    _toy_dataset(tmp_path)
    res = benchmark.run(tmp_path, include_learned=False)
    methods = res["test_split"]["methods"]
    assert methods["recruitiq"]["roc_auc"] == 1.0
    assert "resume_length (job-ignoring)" in methods and "tfidf_cosine (job-aware)" in methods
    assert res["overlap"]["test_resumes_also_in_train"] == 0
    assert res["test_split"]["label_counts"]["No Fit"] == 6


# ---------------------------------------------------------------------------
# Golden set
# ---------------------------------------------------------------------------
def test_golden_kit_and_unlabelled_status(tmp_path):
    golden.build(tmp_path)
    assert len(list((tmp_path / "resumes").glob("*.txt"))) == 30
    assert golden.evaluate(tmp_path) == {"status": "unlabelled", "pairs": 30}


def _label(tmp_path, fn):
    rows = list(csv.DictReader(open(tmp_path / "labels.csv", encoding="utf-8")))
    for r in rows:
        r["overall"], r["interview"] = fn(r)
    with open(tmp_path / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=golden.LABEL_FIELDS)
        w.writeheader()
        w.writerows(rows)


def test_golden_metrics_thresholds_and_gate(tmp_path):
    golden.build(tmp_path)
    scores = {k: v["score"] for k, v in golden.score_pairs().items()}
    # labels that follow the tool's own score exactly -> perfect ranking
    _label(tmp_path, lambda r: (("strong" if scores[r["pair_id"]] >= 0.7 else
                                 "partial" if scores[r["pair_id"]] >= 0.4 else "low"),
                                "yes" if scores[r["pair_id"]] >= 0.4 else "no"))
    res = golden.evaluate(tmp_path)
    assert res["status"] == "labelled" and res["pairs_labelled"] == 30
    assert res["auc_fit_vs_low"] == 1.0 and res["spearman"] > 0.8
    assert res["fitted_bands"]["accuracy_in_sample"] == 1.0

    golden.save_baseline(res, tmp_path)
    worse = {**res, "spearman": res["spearman"] - 0.2}
    assert golden.check_gate(worse, tmp_path) == [
        f"spearman fell from {res['spearman']:.3f} to {worse['spearman']:.3f}"]
    assert golden.check_gate(res, tmp_path) == []


def test_build_never_overwrites_labels(tmp_path):
    golden.build(tmp_path)
    _label(tmp_path, lambda r: ("low", "no"))
    golden.build(tmp_path)
    assert len(golden.load_labels(tmp_path)) == 30


def test_import_labels_from_the_labelling_workbook(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    golden.build(tmp_path)
    wb = openpyxl.Workbook()
    wb.active.title = "How to label"
    ov = wb.create_sheet("Overall")
    ov.append(["Pair", "Job", "Overall fit", "Interview?", "Notes"])
    ov.append(["G01", "J1: ML", "strong", "yes", "clear fit"])
    ov.append(["G02", "J1: ML", "Partial", "no", None])
    rq = wb.create_sheet("Requirements")
    rq.append(["Pair", "Job", "Requirement", "Kind", "Label", "Evidence (exact quote)", "Notes"])
    rq.append(["G01", "J1", "Strong Python; PyTorch or TensorFlow", "must", "met",
               "Built PyTorch models", None])
    path = tmp_path / "labels.xlsx"
    wb.save(path)

    counts = golden.import_workbook(path, tmp_path)
    assert counts == {"overall": 2, "requirements": 1}
    labels = {r["pair_id"]: r for r in golden.load_labels(tmp_path)}
    assert labels["G01"]["overall"] == "strong" and labels["G02"]["overall"] == "partial"
    assert labels["G01"]["notes"] == "clear fit"
    req = [r for r in csv.DictReader(open(tmp_path / "requirement_labels.csv", encoding="utf-8"))
           if r["label"]]
    assert req == [{"pair_id": "G01", "job_id": "J1", "requirement": "Strong Python; PyTorch or TensorFlow",
                    "kind": "must", "label": "met", "evidence": "Built PyTorch models", "notes": "",
                    "labeller": "human"}]


@pytest.mark.parametrize("labels, expected", [
    (["met", "met", "met", "met"], ("strong", "yes", 1.0)),
    (["met", "met", "partial", "met"], ("strong", "yes", 0.875)),
    (["met", "met", "met", "met", "not_found", "met", "met"], ("partial", "yes", 0.857)),
    (["met", "partial", "not_found", "partial"], ("partial", "no", 0.5)),
    (["met", "partial", "met", "met", "not_found"], ("partial", "yes", 0.7)),
    (["partial", "not_found", "met", "not_found", "partial"], ("low", "no", 0.4)),
])
def test_overall_rule(labels, expected):
    assert golden.derive_overall(labels) == expected
