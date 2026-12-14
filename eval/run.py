"""
Reproduce every published evaluation number.

    pip install -e ".[eval]"
    python -m eval.run                       # print results
    python -m eval.run --write               # also write eval/results.{json,md} and the README block
    python -m eval.run --check               # fail if the committed numbers don't reproduce
    python -m eval.run --benchmark-data DIR  # add the public benchmark (local files; see benchmark.py)

The benchmark data directory can also be given with RECRUITIQ_BENCHMARK_DATA.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys
from pathlib import Path

from eval import extraction, golden, skill

ROOT = Path(__file__).resolve().parent.parent
RESULTS_JSON = ROOT / "eval" / "results.json"
RESULTS_MD = ROOT / "eval" / "results.md"
README = ROOT / "README.md"

HELD_OUT = {"seed": 2029, "n": 600}
DEV_SEEDS = [{"seed": 7, "n": 240}, {"seed": 1013, "n": 240}]
BUGS_FOUND_ON_DEV_SEEDS = [
    "ISO dates (2019-08) were split into a year and a wrong month",
    "a wrapped bullet ending in 'leadership.' was read as a section header",
    "jobs at schools and colleges were discarded as education",
    "a sentence above a date line was taken as the job title",
    "a short right-hand column (5 lines) was not recognised as a column",
    "a full-width contact line was split where its word gap met the gutter",
    "skill: a fuzzy quote check matched the quote's words in any order, so a planted word could pair "
    "with a similar word elsewhere in the line",
]


def _round(obj, nd=4):
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, dict):
        return {k: _round(v, nd) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round(v, nd) for v in obj]
    return obj


def run_all(benchmark_paths: list[str], learned: bool = True) -> dict:
    from recruitiq import __version__

    held = extraction.run(**HELD_OUT)
    results = {
        "recruitiq_version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.system(),
        "synthetic": {
            "held_out": {**HELD_OUT, "overall": held["overall"], "by_layout": held["by_layout"],
                         "by_date_format": held["by_date_format"],
                         "top_false_positive_skills": held["top_false_positive_skills"],
                         "non_year_only_failures": [f["id"] for f in held["failures"]
                                                    if f["date_format"] != "year_only"]},
            "dev": [{**d, "overall": extraction.run(**d)["overall"]} for d in DEV_SEEDS],
            "bugs_found_on_dev_seeds": BUGS_FOUND_ON_DEV_SEEDS,
        },
        "golden": golden.evaluate(),
        "skill": skill.run(**HELD_OUT),
        "benchmark": None,
    }
    if benchmark_paths:
        from eval import benchmark

        results["benchmark"] = [benchmark.run(p, include_learned=learned) for p in benchmark_paths]
    return _round(results)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def _pct(x):
    return "-" if x is None else f"{x * 100:.1f}%"


def _num(x, nd=3):
    return "-" if x is None else f"{x:.{nd}f}"


def readme_block(r: dict) -> str:
    o = r["synthetic"]["held_out"]["overall"]
    fmt = r["synthetic"]["held_out"]["by_date_format"]
    month_fmts = [v for k, v in fmt.items() if k != "year_only"]
    month_within = sum(v["experience_within_1m"] * v["n"] for v in month_fmts) / sum(v["n"] for v in month_fmts)
    g = r["golden"]
    ai = any("claude" in x.lower() for x in g.get("labellers", []))
    golden_line = (f"{g['pairs']} pairs prepared, **awaiting human labels**"
                   if g.get("status") == "unlabelled"
                   else f"{g['pairs_labelled']} pairs: AUC fit-vs-low {_num(g['auc_fit_vs_low'])}, "
                        f"band agreement {_pct(g['current_bands']['accuracy'])}"
                        + (" (**AI-labelled; human review pending**)" if ai else ""))
    bench_line = ("**not run yet** (data must be downloaded locally; see `eval/benchmark.py`)"
                  if not r["benchmark"] else "see `eval/results.md`")
    return "\n".join([
        "| What | Result |",
        "|---|---|",
        f"| Total experience within ±1 month, month-precise dates | {_pct(month_within)} |",
        f"| Total experience within ±1 month, all formats incl. year-only | {_pct(o['experience_within_1m'])} |",
        f"| Year-only dates (\"2019 - 2021\"), mean error | "
        f"{fmt['year_only']['experience_mae_months']:.1f} months |",
        f"| Jobs recovered (count correct) | {_pct(o['jobs_count_correct'])} |",
        f"| Skills precision / recall | {_pct(o['skills_precision'])} / {_pct(o['skills_recall'])} |",
        f"| Candidate name extracted | {_pct(o['name_correct'])} |",
        f"| Skill scripts: genuine quotes accepted / altered or borrowed rejected | "
        f"{_pct(r['skill']['quotes']['genuine_accepted'])} / "
        f"{_pct(min(r['skill']['quotes']['altered_rejected'], r['skill']['quotes']['borrowed_rejected']))} |",
        f"| Skill blind mode: name, email and city hidden | "
        f"{_pct(min(r['skill'][k] for k in ('blind_name_hidden', 'blind_email_hidden', 'blind_city_hidden')))} |",
        f"| Public benchmark (Fit vs No Fit) | {bench_line} |",
        f"| Golden set (30 labelled pairs) | {golden_line} |",
        "",
        f"Synthetic results: {r['synthetic']['held_out']['n']} generated resumes (seed "
        f"{r['synthetic']['held_out']['seed']}, held out) across 6 layouts and 8 date formats. They are an "
        "**upper bound**: the generator and parser share an author, and real resumes are messier. "
        "Full tables and caveats: [`eval/results.md`](eval/results.md).",
    ])


def results_markdown(r: dict) -> str:
    h = r["synthetic"]["held_out"]
    o = h["overall"]
    L = ["# RecruitIQ evaluation results", "",
         f"Generated by `python -m eval.run --write` (recruitiq {r['recruitiq_version']}, "
         f"Python {r['python']}, {r['platform']}). Every number below is reproducible with that command; "
         "`python -m eval.run --check` verifies it.", "",
         "## 1. Extraction accuracy on synthetic resumes", "",
         f"Held-out set: {h['n']} resumes, seed {h['seed']}, generated by `eval/synthetic.py` with known ground "
         "truth (jobs with exact start/end months, overlaps and gaps, skills, names) across 6 layouts and "
         "8 date formats. \"Present\" = December 2026.", "",
         "| Metric | Result |", "|---|---|",
         f"| Total experience exactly right | {_pct(o['experience_exact'])} |",
         f"| Total experience within ±1 month | {_pct(o['experience_within_1m'])} |",
         f"| Mean absolute error | {o['experience_mae_months']:.2f} months |",
         f"| Job count correct | {_pct(o['jobs_count_correct'])} |",
         f"| Individual job start and end month exact | {_pct(o['job_dates_exact'])} |",
         f"| Experience section found | {_pct(o['section_found'])} |",
         f"| Skills precision | {_pct(o['skills_precision'])} |",
         f"| Skills recall | {_pct(o['skills_recall'])} |",
         f"| Name extracted correctly | {_pct(o['name_correct'])} |", "",
         "### By layout", "",
         "| Layout | n | Exp. within ±1 mo | MAE (months) | Jobs correct | Skills precision | Name |",
         "|---|---|---|---|---|---|---|"]
    for k, v in h["by_layout"].items():
        L.append(f"| {k} | {v['n']} | {_pct(v['experience_within_1m'])} | {v['experience_mae_months']:.2f} | "
                 f"{_pct(v['jobs_count_correct'])} | {_pct(v['skills_precision'])} | {_pct(v['name_correct'])} |")
    L += ["", "### By date format", "",
          "| Format | Example | n | Exp. exact | Within ±1 mo | MAE (months) |", "|---|---|---|---|---|---|"]
    examples = {"mon_yyyy": "Aug 2022 - Present", "month_yyyy": "August 2022 - Present",
                "mm_yyyy": "08/2022 - Present", "apostrophe": "Aug'22 - Present",
                "year_only": "2022 - Present", "mon_dot": "Sept. 2022 - Present",
                "iso": "2022-08 - Present", "mon_yyyy_current": "Aug 2022 - Current"}
    for k, v in h["by_date_format"].items():
        L.append(f"| {k} | `{examples.get(k, '')}` | {v['n']} | {_pct(v['experience_exact'])} | "
                 f"{_pct(v['experience_within_1m'])} | {v['experience_mae_months']:.2f} |")
    fps = ", ".join(f"{k} ({v})" for k, v in h["top_false_positive_skills"].items())
    L += ["", "### What the numbers mean", "",
          "- **Year-only dates are inherently imprecise.** \"2019 - 2021\" doesn't say which months, so RecruitIQ "
          "uses a mid-year convention (Jul 2019 - Jun 2021) and flags the range. Exact-month accuracy is not "
          "achievable there; the mean error is the honest figure.",
          "- **Month-precise formats are near-perfect here, which mostly shows the generator and parser agree.** "
          "Both were written by the same author, so treat these numbers as an upper bound. Real resumes "
          "bring templates, tables, icons, multi-page layouts and typos the generator doesn't.",
          "- **Skills recall is 100% by construction:** every generated skill is in the vocabulary. Precision "
          f"shows real false positives. Most frequent (count across resumes): {fps}. They come from company "
          "names (\"Swift Couriers\", \"Excel Logistics\"), degree names (\"MSc Data Science\"), job titles "
          "(\"Audit Associate\") and ordinary words (\"reported to leadership\").",
          "", "### How the held-out number was protected", "",
          "Two development seeds were used to find bugs; the held-out seed was generated and run only after "
          "all fixes. Bugs found on the development seeds (each now has a regression test):", ""]
    L += [f"- {b}" for b in r["synthetic"]["bugs_found_on_dev_seeds"]]
    L += ["", "| Set | Seed | n | Exp. within ±1 mo | Jobs correct | Skills precision |", "|---|---|---|---|---|---|"]
    for d in r["synthetic"]["dev"]:
        v = d["overall"]
        L.append(f"| development | {d['seed']} | {d['n']} | {_pct(v['experience_within_1m'])} | "
                 f"{_pct(v['jobs_count_correct'])} | {_pct(v['skills_precision'])} |")
    L.append(f"| **held out** | {h['seed']} | {h['n']} | {_pct(o['experience_within_1m'])} | "
             f"{_pct(o['jobs_count_correct'])} | {_pct(o['skills_precision'])} |")

    L += ["", "## 2. Public benchmark: Fit vs No Fit", ""]
    if not r["benchmark"]:
        L += ["**Not run yet.** The datasets (`cnamuangtoun/resume-job-description-fit`, "
              "`Philseok/resume_fit_data`) state no license, so they are not bundled; download them and run "
              "`python -m eval.run --benchmark-data <folder> --write`.", ""]
    else:
        for b in r["benchmark"]:
            part = b.get("test_split") or b.get("all_pairs")
            L += [f"### {b['source']}", "",
                  f"{part['pairs']} pairs, {part['jobs']} jobs, {_pct(part['fit_rate'])} labelled Fit "
                  "(Good or Potential). \"Present\" in resumes = "
                  f"{b['today_for_present']}.", ""]
            if b.get("overlap"):
                ov = b["overlap"]
                L += [f"Train/test overlap: {ov['test_resumes_also_in_train']} of {ov['test_unique_resumes']} "
                      f"test resumes and {ov['test_jobs_also_in_train']} of {ov['test_unique_jobs']} test jobs "
                      "also appear in the training split. Learned baselines benefit from this.", ""]
            L += ["| Method | ROC-AUC | 95% CI | Precision@3 per job |", "|---|---|---|---|"]
            for name, m in part["methods"].items():
                if "skipped" in m:
                    L.append(f"| {name} | skipped ({m['skipped']}) | | |")
                else:
                    L.append(f"| {name} | {_num(m['roc_auc'])} | {_num(m['auc_ci95'][0])}-"
                             f"{_num(m['auc_ci95'][1])} | {_num(m.get('precision_at_3'))} |")
            L.append("")
    L += ["Caveats that apply to any result on these datasets:", "",
          "- A 2026 single-author preprint (Research Square rs-11697563, not peer reviewed) re-labelled 150 pairs "
          "and found weak agreement with the dataset labels (kappa 0.32 for fit vs no fit). It reports that no "
          "job-aware method separated Good Fit from Potential Fit better than chance, that a baseline ignoring "
          "the job reached AUC 0.727, and that 430 of 434 test resumes also appear in training.",
          "- So only Fit vs No Fit is reported, every method is shown next to job-ignoring and job-only "
          "baselines, and decision thresholds are **not** tuned on this data.", ""]

    g = r["golden"]
    L += ["## 3. Golden set (labelled resume-JD pairs)", ""]
    if g.get("status") == "unlabelled":
        L += [f"**Awaiting labels.** {g['pairs']} synthetic resume-JD pairs (5 jobs: ML engineer, data analyst, "
              "accountant, registered nurse, HR generalist) are in `eval/golden/`, with a reading packet, a "
              "labelling guide and blank `labels.csv` / `requirement_labels.csv`. Once labelled, this section "
              "reports ranking quality, band agreement and fitted thresholds, and the set gates scoring changes.",
              ""]
    else:
        L += [f"{g['pairs_labelled']} of {g['pairs_total']} pairs labelled ({g['label_counts']}). "
              f"Labelled by: {', '.join(g.get('labellers', []))}.", ""]
        if any("claude" in x.lower() for x in g.get("labellers", [])):
            L += ["**These labels were made by an AI model (Claude) at the maintainer's request, not by an "
                  "independent human.** Each requirement line was judged against the resume with a verbatim quote "
                  "for every \"met\", and the overall label follows a fixed structured-screening rule "
                  "(`derive_overall` in `eval/golden.py`: must-haves only, equivalents accepted, no penalty for gaps "
                  "or over-qualification). The same model wrote RecruitIQ and the resumes, so the agreement figures "
                  "below are optimistic. Human review of the labels is pending; until then, treat fitted "
                  "thresholds as provisional.", ""]
        L += [
              "| Metric | Result |", "|---|---|",
              f"| AUC, strong vs rest | {_num(g['auc_strong_vs_rest'])} |",
              f"| AUC, strong or partial vs low | {_num(g['auc_fit_vs_low'])} |",
              f"| Spearman (score vs label) | {_num(g['spearman'])} |",
              f"| Current bands {g['current_bands']['thresholds']}: accuracy | "
              f"{_pct(g['current_bands']['accuracy'])} (kappa {_num(g['current_bands']['kappa'])}) |"]
        if g.get("fitted_bands"):
            fb = g["fitted_bands"]
            L.append(f"| Fitted bands {fb['thresholds']}: accuracy in-sample / leave-one-out | "
                     f"{_pct(fb['accuracy_in_sample'])} / {_pct(fb['accuracy_leave_one_out'])} |")
        if g.get("requirements"):
            q = g["requirements"]
            L.append(f"| Requirement lines: library agrees with the labels | {_pct(q['agreement'])} "
                     f"({q['rows_library_could_assess']} of {q['human_rows']} lines assessable) |")
        if g.get("fitted_bands"):
            fb, cb = g["fitted_bands"], g["current_bands"]
            worse = fb["accuracy_leave_one_out"] <= cb["accuracy"]
            L += ["", f"Fitted thresholds {'do not beat' if worse else 'beat'} the current ones out of sample "
                      f"(leave-one-out {_pct(fb['accuracy_leave_one_out'])} vs {_pct(cb['accuracy'])}), so the "
                      f"current bands {'are kept' if worse else 'could be replaced after human review'}."]
        L += ["", "| Pair | Job | Label | Score | Current band | Agrees |", "|---|---|---|---|---|---|"]
        for pid, v in g["per_pair"].items():
            L.append(f"| {pid} | {v['job']} | {v['label']} | {v['score']:.3f} | {v['band']} | "
                     f"{'yes' if v['label'] == v['band'] else '**no**'} |")
        L.append("")
    k = r["skill"]
    q = k["quotes"]
    L += ["## 4. Agent Skill scripts", "",
          f"The scripts in `skills/recruitiq-resume-screener/` run as subprocesses, as an agent runs them, in "
          f"blind mode, on the same held-out synthetic set ({k['n']} resumes, seed {k['seed']}). Source: "
          "`eval/skill.py`.", "",
          "| What | Result |", "|---|---|",
          f"| Same text and months as the library | {_pct(k['same_text_and_months_as_library'])} |",
          f"| Experience within ±1 month, month-precise dates | {_pct(k['experience_within_1m_month_precise'])} |",
          f"| Experience within ±1 month, all formats | {_pct(k['experience_within_1m_all'])} |",
          f"| Blind mode: name / email / city hidden | {_pct(k['blind_name_hidden'])} / "
          f"{_pct(k['blind_email_hidden'])} / {_pct(k['blind_city_hidden'])} |",
          f"| Name detected for the identity map | {_pct(k['name_detected_for_identity_map'])} |",
          f"| Genuine quotes accepted | {_pct(q['genuine_accepted'])} |",
          f"| Genuine quotes with a typo accepted (fuzzy) | {_pct(q['typo_accepted'])} |",
          f"| Altered quotes (one word replaced) rejected | {_pct(q['altered_rejected'])} |",
          f"| Quotes borrowed from another resume rejected | {_pct(q['borrowed_rejected'])} |", "",
          f"{q['per_kind']} quotes of each kind. Not measured: the agent's own requirement drafting and "
          "labelling (that needs an independent human labeller) and the skill's band rule (the golden labels "
          "were derived with the same rule, so agreement would be circular). The generator and the scripts "
          "share an author, so these are upper bounds for real resumes; resumes whose header places don't "
          "look like \"City, Country\", or whose name isn't in the first lines, are redacted less reliably.",
          "", "History: the first held-out run of the quote checks rejected 99.8% of altered and borrowed "
          "quotes. The fix (match quote words in order) and a tighter definition of a borrowed quote were "
          "worked out on dev seeds 7 and 1013 only; this table is the rerun. The held-out set has therefore "
          "been seen twice for this measurement.", ""]
    L += ["## 5. Decision bands", "",
          "Bands are Strong (>= 0.60), Partial (>= 0.42) and Low, carried over from v1. They are only ever set "
          "from golden-set labels (thresholds fitted on the labels, accuracy reported leave-one-out), never from "
          "the public benchmark."]
    if g.get("fitted_bands") and g["fitted_bands"]["accuracy_leave_one_out"] <= g["current_bands"]["accuracy"]:
        L.append(" On the current labels, fitted thresholds did not generalise better than these, so they stay; "
                 "they remain **provisional** until the labels have had a human review.")
    elif g.get("status") == "unlabelled":
        L.append(" They are **provisional** until the golden set is labelled.")
    L.append("")
    return "\n".join(L)


def update_readme(block: str) -> None:
    text = README.read_text(encoding="utf-8")
    if "<!-- eval:start -->" not in text or "<!-- eval:end -->" not in text:
        raise SystemExit("README.md has no <!-- eval:start --> / <!-- eval:end --> markers")
    new = re.sub(r"<!-- eval:start -->.*?<!-- eval:end -->",
                 lambda m: f"<!-- eval:start -->\n{block}\n<!-- eval:end -->", text, flags=re.S)
    README.write_text(new, encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--benchmark-data", nargs="*", default=None)
    p.add_argument("--no-learned", action="store_true", help="skip scikit-learn baselines")
    p.add_argument("--write", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--save-golden-baseline", action="store_true")
    args = p.parse_args(argv)

    paths = args.benchmark_data
    if paths is None:
        env = os.environ.get("RECRUITIQ_BENCHMARK_DATA")
        paths = [env] if env else []
    results = run_all(paths, learned=not args.no_learned)

    if args.check:
        committed = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        problems = []
        for key in ("held_out", "dev"):
            if committed["synthetic"][key] != results["synthetic"][key]:
                problems.append(f"synthetic {key} results differ from eval/results.json")
        if committed.get("skill") != results["skill"]:
            problems.append("skill script results differ from eval/results.json")
        problems += golden.check_gate(results["golden"])
        for msg in problems:
            print("CHECK FAILED:", msg)
        if problems:
            return 1
        print("eval check passed: synthetic numbers reproduce; golden gate ok")
        return 0

    if args.save_golden_baseline:
        print("baseline written to", golden.save_baseline(results["golden"]))
    if args.write:
        RESULTS_JSON.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        RESULTS_MD.write_text(results_markdown(results) + "\n", encoding="utf-8")
        update_readme(readme_block(results))
        print(f"wrote {RESULTS_JSON.name}, {RESULTS_MD.name} and the README block")
    else:
        print(json.dumps({k: results[k] for k in ("golden",)}, indent=2))
        print(readme_block(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
