#!/usr/bin/env python3
"""Score and rank candidates for the recruitiq-resume-screener skill.

Usage:
  python score.py --requirements requirements.json --labels verified.json \
      [--experience experience.json] [--format json|csv|md] [--unblind identity_map.json]

--labels must be the output of verify_evidence.py (unverified labels are
refused). Experience is computed from experience.py output (relevant months
when given, else total months), never from the agent's judgement.

Rules (see references/scoring.md): met = 1, partial = 0.5, not found = 0.
Score = 100 x (0.8 x must-have ratio + 0.2 x nice-to-have ratio); with no
nice-to-haves, 100 x must-have ratio. Band: strong when the must-have ratio
is >= 0.85 and no must-have is unmet; partial when >= 0.5; otherwise low. An
unmet deal-breaker forces "low" and caps the score at 39; a partial one caps
the band at "partial". Experience above the stated maximum is never
penalised. --unblind adds names from redact.py's identity map; use it only
after the blind review. No network calls.
"""
import argparse
import csv
import io
import sys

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

# --- BEGIN shared: rules ---
STATUS_VALUE = {"met": 1.0, "partial": 0.5, "not_found": 0.0, "not_met": 0.0}
MUST_WEIGHT = 0.8
NICE_WEIGHT = 0.2
STRONG_MIN_MUST = 0.85
PARTIAL_MIN_MUST = 0.5
EXPERIENCE_PARTIAL_SHARE = 0.6
DEAL_BREAKER_SCORE_CAP = 39
BAND_LABELS = {"strong": "Strong match on stated requirements", "partial": "Partial match",
               "low": "Low match - review manually"}
SCORING_RULES = {
    "status_value": STATUS_VALUE, "must_weight": MUST_WEIGHT, "nice_weight": NICE_WEIGHT,
    "strong": "must-have ratio >= %.2f and no must-have unmet" % STRONG_MIN_MUST,
    "partial": "must-have ratio >= %.2f" % PARTIAL_MIN_MUST,
    "experience": "met at >= minimum years, partial at >= %d%% of it; never penalised above "
                  "the maximum" % int(EXPERIENCE_PARTIAL_SHARE * 100),
    "deal_breaker": "unmet -> band low and score capped at %d; partial -> band at most partial"
                    % DEAL_BREAKER_SCORE_CAP,
}
# --- END shared: rules ---

BAND_ORDER = {"strong": 0, "partial": 1, "low": 2}
UNCONFIRMED = "The requirements were not confirmed by the user; review them before relying on this ranking."
STATUS_TEXT = {"met": "Met", "partial": "Partial", "not_found": "Not found in the resume",
               "not_met": "Below the stated minimum"}


def load_requirements(path):
    req = read_json(path, "requirements")
    if not isinstance(req, dict):
        fail("requirements must be a JSON object; see references/requirements_schema.md")
    items, ids = [], set()
    for kind in ("must_have", "nice_to_have"):
        for r in req.get(kind) or []:
            if not isinstance(r, dict) or not r.get("id") or not r.get("text"):
                fail("every %s item needs an 'id' and a 'text'" % kind)
            if r["id"] in ids or r["id"] == "EXP":
                fail("duplicate or reserved requirement id %r" % r["id"])
            ids.add(r["id"])
            items.append({"id": r["id"], "text": r["text"], "kind": kind,
                          "deal_breaker": bool(r.get("deal_breaker")) and kind == "must_have"})
    exp = req.get("experience") or {}
    min_years = exp.get("min_years")
    if min_years is not None:
        try:
            min_years = float(min_years)
        except (TypeError, ValueError):
            fail("experience.min_years must be a number")
    if min_years:
        kind = "nice_to_have" if exp.get("kind") == "nice_to_have" else "must_have"
        rng = "%g" % min_years + ("-%g" % float(exp["max_years"]) if exp.get("max_years") else "+")
        items.append({"id": "EXP", "kind": kind, "min_years": min_years,
                      "text": "%s years of %s experience" % (rng, exp.get("relevant_to") or "relevant"),
                      "deal_breaker": bool(exp.get("deal_breaker")) and kind == "must_have"})
    if not any(i["kind"] == "must_have" for i in items):
        fail("no must-have requirements", "confirm at least one must-have with the user")
    return req, items


def experience_status(years, min_years):
    if years >= min_years:
        return "met"
    return "partial" if years >= EXPERIENCE_PARTIAL_SHARE * min_years else "not_met"


def ratio(values):
    return sum(values) / len(values) if values else None


def short(text, n=140):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 3].rstrip() + "..."


def score_candidate(cand, items, exp_rec):
    by_req = {lab["requirement"]: lab for lab in cand.get("labels", [])}
    rows = []
    for it in items:
        if it["id"] == "EXP":
            if exp_rec is None:
                fail("the requirements set a minimum of years, so --experience is required")
            rel = exp_rec.get("relevant_years")
            years = rel if rel is not None else exp_rec.get("total_years", 0.0)
            basis = "relevant" if rel is not None else "total"
            rows.append(dict(it, status=experience_status(years, it["min_years"]), years=years,
                             basis=basis, quote="", verification="computed"))
            continue
        lab = by_req.get(it["id"])
        if lab is None:
            rows.append(dict(it, status="not_found", quote="", verification="unlabelled"))
        else:
            rows.append(dict(it, status=lab.get("status", "not_found"), quote=lab.get("quote", ""),
                             verification=lab.get("verification"), line=lab.get("line")))
    must = [r for r in rows if r["kind"] == "must_have"]
    nice = [r for r in rows if r["kind"] == "nice_to_have"]
    r_must = ratio([STATUS_VALUE[r["status"]] for r in must])
    r_nice = ratio([STATUS_VALUE[r["status"]] for r in nice])
    score = 100 * (r_must if r_nice is None else MUST_WEIGHT * r_must + NICE_WEIGHT * r_nice)
    unmet = [r for r in must if STATUS_VALUE[r["status"]] == 0]
    band = "strong" if r_must >= STRONG_MIN_MUST and not unmet else (
        "partial" if r_must >= PARTIAL_MIN_MUST else "low")
    db_unmet = [r for r in must if r["deal_breaker"] and STATUS_VALUE[r["status"]] == 0]
    db_partial = [r for r in must if r["deal_breaker"] and r["status"] == "partial"]
    if db_unmet:
        band, score = "low", min(score, DEAL_BREAKER_SCORE_CAP)
    elif db_partial and band == "strong":
        band = "partial"
    return {"id": cand["id"], "band": band, "band_label": BAND_LABELS[band], "score": round(score, 1),
            "must_ratio": round(r_must, 3), "nice_ratio": None if r_nice is None else round(r_nice, 3),
            "must_met": sum(r["status"] == "met" for r in must),
            "must_partial": sum(r["status"] == "partial" for r in must), "must_total": len(must),
            "nice_met": sum(r["status"] == "met" for r in nice), "nice_total": len(nice),
            "deal_breakers_unmet": [r["id"] for r in db_unmet],
            "deal_breakers_partial": [r["id"] for r in db_partial],
            "experience_years": next((r["years"] for r in rows if r["id"] == "EXP"), None),
            "reasons": reasons(rows, must, nice, db_unmet, db_partial),
            "requirements": [{k: r.get(k) for k in ("id", "kind", "text", "status", "quote",
                                                    "verification", "line", "years", "basis")
                              if r.get(k) not in (None, "")} for r in rows]}


def reasons(rows, must, nice, db_unmet, db_partial):
    out = []
    if db_unmet:
        out.append("Deal-breaker unmet (%s). Confirm with the candidate before rejecting." % "; ".join(
            "%s: %s" % (r["text"], "below the stated minimum" if r["id"] == "EXP" else NOT_FOUND)
            for r in db_unmet))
    if db_partial:
        out.append("Deal-breaker only partly evidenced: %s" % "; ".join(r["text"] for r in db_partial))
    met = sum(r["status"] == "met" for r in must)
    part = sum(r["status"] == "partial" for r in must)
    out.append("Meets %d of %d must-haves%s." % (met, len(must), " (%d partly)" % part if part else ""))
    missing = [r["text"] for r in must if r["status"] == "not_found"]
    if missing:
        more = "; and %d more" % (len(missing) - 3) if len(missing) > 3 else ""
        out.append("Must-haves %s: %s%s" % (NOT_FOUND, "; ".join(missing[:3]), more))
    exp = next((r for r in rows if r["id"] == "EXP"), None)
    if exp:
        out.append("%s experience: %.1f years (stated: %s)."
                   % (exp["basis"].capitalize(), exp["years"], exp["text"].split(" years")[0] + " years"))
    best = [r for r in must if r["status"] == "met" and r.get("quote")]
    if best:
        out.append('Evidence for "%s": "%s"' % (short(best[0]["text"], 60), short(best[0]["quote"])))
    nice_met = [r["text"] for r in nice if r["status"] == "met"]
    if nice_met and len(out) < 5:
        out.append("Nice-to-haves met: %s" % "; ".join(nice_met[:4]))
    return out[:5]


def to_csv(ranking, items, names):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    head = ["rank", "id"] + (["name"] if names else []) + [
        "band", "score", "must_met", "must_partial", "must_total", "nice_met", "nice_total",
        "experience_years", "deal_breakers_unmet"] + [i["id"] for i in items] + ["reasons"]
    w.writerow(head)
    for r in ranking:
        status = {q["id"]: q["status"] for q in r["requirements"]}
        w.writerow([r["rank"], r["id"]] + ([names.get(r["id"], "")] if names else []) + [
            r["band"], r["score"], r["must_met"], r["must_partial"], r["must_total"], r["nice_met"],
            r["nice_total"], "" if r["experience_years"] is None else r["experience_years"],
            " ".join(r["deal_breakers_unmet"])] + [status.get(i["id"], "") for i in items]
            + [" | ".join(r["reasons"])])
    return buf.getvalue()


def md_cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def to_md(role, ranking, items, names, confirmed):
    out = ["# Screening results%s" % (": " + md_cell(role) if role else ""), "", "> " + NOTICE, ""]
    if not confirmed:
        out += ["> **" + UNCONFIRMED + "**", ""]
    out += ["## Requirements", ""]
    for i in items:
        flag = ", deal-breaker" if i["deal_breaker"] else ""
        out.append("- **%s** (%s%s): %s" % (i["id"], i["kind"].replace("_", "-"), flag, md_cell(i["text"])))
    out += ["", "## Ranking", "", "| Rank | Candidate | Band | Score | Must-haves | Experience | Reasons |",
            "|---|---|---|---|---|---|---|"]
    for r in ranking:
        who = r["id"] + (" (%s)" % names.get(r["id"]) if names and names.get(r["id"]) else "")
        exp = "" if r["experience_years"] is None else "%.1f y" % r["experience_years"]
        out.append("| %d | %s | %s | %.1f | %d/%d (+%d partial) | %s | %s |" % (
            r["rank"], md_cell(who), r["band_label"], r["score"], r["must_met"], r["must_total"],
            r["must_partial"], exp, md_cell(" / ".join(r["reasons"][:3]))))
    for r in ranking:
        out += ["", "## %s: %s (score %.1f)" % (r["id"], r["band_label"], r["score"]), ""]
        out += ["- " + md_cell(x) for x in r["reasons"]]
        out += ["", "| Requirement | Status | Evidence |", "|---|---|---|"]
        for q in r["requirements"]:
            ev = '"%s"' % short(q["quote"], 200) if q.get("quote") else (
                "%.1f %s years" % (q["years"], q["basis"]) if q["id"] == "EXP" else "")
            out.append("| %s %s | %s | %s |" % (q["id"], md_cell(short(q["text"], 80)),
                                                 STATUS_TEXT.get(q["status"], q["status"]), md_cell(ev)))
    return "\n".join(out) + "\n"


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--requirements", required=True)
    ap.add_argument("--labels", required=True, help="verify_evidence.py output")
    ap.add_argument("--experience", help="experience.py output")
    ap.add_argument("--format", choices=["json", "csv", "md"], default="json")
    ap.add_argument("--unblind", help="redact.py --identity-map output (after the blind review)")
    args = ap.parse_args(argv)
    req, items = load_requirements(args.requirements)
    labels = read_json(args.labels, "verified labels")
    if not isinstance(labels, dict) or labels.get("tool") != "verify_evidence":
        fail("--labels must be the output of verify_evidence.py", "run verify_evidence.py first")
    exp = {}
    if args.experience:
        exp = {c["id"]: c for c in read_json(args.experience, "experience").get("candidates", [])}
    names = {}
    if args.unblind:
        ids = read_json(args.unblind, "identity map").get("identities", {})
        names = {k: (v.get("name") or v.get("file") or "") for k, v in ids.items()}

    scored = [score_candidate(c, items, exp.get(c["id"]) if args.experience else None)
              for c in labels.get("candidates", [])]
    scored.sort(key=lambda s: (BAND_ORDER[s["band"]], -s["score"], -s["must_ratio"], s["id"]))
    ties = []
    for rank, s in enumerate(scored, 1):
        s["rank"] = rank
        if rank > 1 and (s["band"], s["score"]) == (scored[rank - 2]["band"], scored[rank - 2]["score"]):
            ties.append([scored[rank - 2]["id"], s["id"]])
    if args.format == "csv":
        sys.stdout.write(to_csv(scored, items, names))
    elif args.format == "md":
        sys.stdout.write(to_md(req.get("role"), scored, items, names, req.get("confirmed_by_user") is True))
    else:
        emit({"tool": "score", "version": SKILL_VERSION, "notice": NOTICE, "rules": SCORING_RULES,
              "role": req.get("role"), "requirements_confirmed": req.get("confirmed_by_user") is True,
              **({} if req.get("confirmed_by_user") is True else {"warning": UNCONFIRMED}),
              "requirements": items, "ranking": scored, "ties": ties,
              "unblinded": bool(names)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
