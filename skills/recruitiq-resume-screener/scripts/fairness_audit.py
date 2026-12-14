#!/usr/bin/env python3
"""Optional adverse-impact check (four-fifths rule) for the recruitiq-resume-screener skill.

Usage:
  python fairness_audit.py --groups groups.csv [--group-column group ...] \
      [--scores scores.json --selected-bands strong[,partial]]

groups.csv is supplied by the user and holds SELF-REPORTED demographic groups,
one row per candidate: an id column (id or candidate_id), one or more group
columns, and, unless --scores is given, a selected column (1/0, yes/no). This
script never infers or guesses anyone's group. With --scores, "selected"
means the candidate's band is in --selected-bands.

For each group: selection rate, impact ratio (rate / highest group rate) and
a two-sided Fisher exact p-value against everyone else. Impact ratios below
0.8 are flagged. The four-fifths rule is a rule of thumb, not a legal test,
and this is NOT a NYC Local Law 144 bias audit (that needs an independent
auditor). Rows with a blank group are reported but not compared. No network.
"""
import argparse
import csv
import io
import sys
from math import comb

# --- BEGIN shared: common ---
SKILL_NAME = "recruitiq-resume-screener"
SKILL_VERSION = "1.0.0"
NOTICE = ("Decision support only: results reflect the stated requirements and the text in each "
          "resume. A human reviewer makes every hiring decision.")
NOT_FOUND = "not found in the resume"


def setup_stdout():
    """UTF-8 stdout on every OS, including Windows consoles and redirects."""
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def emit(obj):
    """Print JSON to stdout (ASCII-escaped, so any console encoding works)."""
    import json
    import sys

    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=True, default=str) + "\n")


def fail(message, hint=None, code=2):
    import sys

    out = {"error": message}
    if hint:
        out["hint"] = hint
    emit(out)
    sys.exit(code)
# --- END shared: common ---

# --- BEGIN shared: inputs ---
def read_text(path, what="input"):
    """Text of a file saved as UTF-8 (with or without BOM), UTF-16 (Windows PowerShell 5.1
    redirects) or, failing those, cp1252."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        fail("cannot read %s file %s: %s" % (what, path, e))
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_json(path, what="input"):
    import json

    try:
        return json.loads(read_text(path, what))
    except ValueError as e:
        fail("%s file %s is not valid JSON: %s" % (what, path, e))


_CHAR_MAP = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
             "—": "-", "−": "-", " ": " ", "•": " ", "●": " ",
             "▪": " ", "·": " ", "…": "..."}


def normalize(text):
    """Casefold, unify quotes/dashes/bullets, collapse whitespace (for quote matching)."""
    import re

    text = "".join(_CHAR_MAP.get(ch, ch) for ch in text or "").casefold()
    return re.sub(r"\s+", " ", text).strip()


def documents_by_id(data):
    """{id: document} from parse_resumes.py or redact.py output."""
    docs = data.get("documents") if isinstance(data, dict) else None
    if not isinstance(docs, list):
        fail("expected the JSON printed by parse_resumes.py or redact.py (a 'documents' list)")
    return {d["id"]: d for d in docs if isinstance(d, dict) and "id" in d}


def document_text(doc):
    return "\n".join(c.get("text", "") for c in doc.get("chunks", []))
# --- END shared: inputs ---

FOUR_FIFTHS = 0.8
SMALL_GROUP = 5
TRUE = {"1", "yes", "y", "true", "t", "selected", "advanced", "pass"}
FALSE = {"0", "no", "n", "false", "f", "rejected", "not selected", "fail"}
DISCLAIMER = ("Four-fifths rule check on self-reported groups supplied by the user. A rule of thumb, "
              "not a legal test; small groups make ratios unstable. This is not a NYC Local Law 144 "
              "bias audit, which must be done by an independent auditor.")


def fisher_two_sided(a, b, c, d):
    n1, n2, k = a + b, c + d, a + c
    total = comb(n1 + n2, k)

    def p(x):
        return comb(n1, x) * comb(n2, k - x) / total

    p0 = p(a)
    return min(1.0, sum(p(x) for x in range(max(0, k - n2), min(k, n1) + 1) if p(x) <= p0 * (1 + 1e-9)))


def read_rows(path):
    rows = list(csv.DictReader(io.StringIO(read_text(path, "groups CSV"), newline="")))
    if not rows:
        fail("%s has no rows" % path)
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in rows]


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--groups", required=True, help="CSV of self-reported groups (and outcomes)")
    ap.add_argument("--group-column", action="append",
                    help="group column(s); several are combined into intersectional groups")
    ap.add_argument("--scores", help="score.py JSON output, to take outcomes from bands")
    ap.add_argument("--selected-bands", default="strong", help="bands that count as selected")
    args = ap.parse_args(argv)
    rows = read_rows(args.groups)
    cols = [c.strip().lower() for c in (args.group_column or ["group"])]
    id_col = next((c for c in ("id", "candidate_id", "candidate") if c in rows[0]), None)
    missing = [c for c in cols if c not in rows[0]]
    if missing:
        fail("column(s) not in the CSV: %s" % ", ".join(missing), "columns: %s" % ", ".join(rows[0]))

    bands = None
    if args.scores:
        scores = read_json(args.scores, "scores")
        bands = {r["id"]: r["band"] for r in scores.get("ranking", [])}
        chosen = {b.strip().lower() for b in args.selected_bands.split(",") if b.strip()}
        if not id_col:
            fail("the CSV needs an id column to match --scores")
    elif "selected" not in rows[0]:
        fail("the CSV needs a 'selected' column, or pass --scores")

    stats, unmatched, unreadable = {}, [], []
    for r in rows:
        if bands is not None:
            if r.get(id_col) not in bands:
                unmatched.append(r.get(id_col))
                continue
            sel = bands[r[id_col]] in chosen
        else:
            v = r["selected"].lower()
            if v not in TRUE | FALSE:
                unreadable.append(r.get(id_col) or v)
                continue
            sel = v in TRUE
        values = [r[c] for c in cols]
        key = " / ".join(values) if all(values) else None
        s = stats.setdefault(key, [0, 0])
        s[0] += 1
        s[1] += sel

    compared = {k: v for k, v in stats.items() if k is not None}
    rates = {k: v[1] / v[0] for k, v in compared.items()}
    top = max(rates.values()) if rates else 0
    total_n = sum(v[0] for v in compared.values())
    total_sel = sum(v[1] for v in compared.values())
    groups = []
    for k in sorted(compared):
        n, sel = compared[k]
        ratio = rates[k] / top if top else None
        g = {"group": k, "candidates": n, "selected": sel, "selection_rate": round(rates[k], 3),
             "impact_ratio": None if ratio is None else round(ratio, 3),
             "below_four_fifths": ratio is not None and ratio < FOUR_FIFTHS,
             "fisher_p_vs_others": round(fisher_two_sided(sel, n - sel, total_sel - sel,
                                                          (total_n - n) - (total_sel - sel)), 4)}
        if n < SMALL_GROUP:
            g["note"] = "fewer than %d candidates: too small to draw conclusions" % SMALL_GROUP
        groups.append(g)
    out = {"tool": "fairness_audit", "version": SKILL_VERSION, "disclaimer": DISCLAIMER,
           "group_columns": cols, "outcome": ("band in %s" % sorted(chosen)) if bands is not None
           else "selected column", "candidates": total_n, "selected": total_sel, "groups": groups,
           "flagged_groups": [g["group"] for g in groups if g["below_four_fifths"]]}
    if None in stats:
        out["group_not_reported"] = {"candidates": stats[None][0], "selected": stats[None][1]}
    if unmatched:
        out["ids_not_in_scores"] = unmatched
    if unreadable:
        out["unreadable_selected_values"] = unreadable
    if len(compared) < 2:
        out["warning"] = "fewer than two groups with data; nothing to compare"
    emit(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
