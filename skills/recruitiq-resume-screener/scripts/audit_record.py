#!/usr/bin/env python3
"""Build the audit record of a screening run (recruitiq-resume-screener).

Usage:
  python audit_record.py --parsed parsed.json --jd jd.txt --requirements requirements.json \
      --labels verified.json --scores scores.json [--experience experience.json] \
      [--output FILE ...] [--setting key=value ...] [--timestamp ISO] > audit_record.json

Records SHA-256 hashes of every input and output file, the confirmed
requirements, the scoring rules and weights, the skill version, the Python
version and platform, the settings and a UTC timestamp. It holds no candidate
names or file names (file names often contain names): resumes appear only as
IDs and hashes. No network calls.
"""
import argparse
import hashlib
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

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


def sha256_file(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 16), b""):
                h.update(block)
    except OSError as e:
        fail("cannot read %s: %s" % (path, e))
    return h.hexdigest()


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--parsed", required=True, help="parse_resumes.py output")
    ap.add_argument("--jd", required=True, help="the job description file")
    ap.add_argument("--requirements", required=True)
    ap.add_argument("--labels", required=True, help="verify_evidence.py output")
    ap.add_argument("--scores", required=True, help="score.py JSON output")
    ap.add_argument("--experience")
    ap.add_argument("--blind-documents", help="redact.py output, when blind mode was used")
    ap.add_argument("--output", action="append", default=[], help="result files to hash")
    ap.add_argument("--setting", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--timestamp", help="ISO timestamp to record instead of now (for tests)")
    args = ap.parse_args(argv)

    parsed = read_json(args.parsed, "parsed resumes")
    scores = read_json(args.scores, "scores")
    verified = read_json(args.labels, "verified labels")
    settings = {}
    for item in args.setting:
        key, sep, value = item.partition("=")
        if not sep:
            fail("--setting expects KEY=VALUE, got %r" % item)
        settings[key.strip()] = value.strip()
    settings.setdefault("blind", "true" if args.blind_documents else "false")

    inputs = {"job_description": {"sha256": sha256_file(args.jd)},
              "requirements": {"sha256": sha256_file(args.requirements),
                               "content": read_json(args.requirements, "requirements")},
              "parsed_resumes": {"sha256": sha256_file(args.parsed)},
              "verified_labels": {"sha256": sha256_file(args.labels),
                                  "verification_summary": verified.get("summary")},
              "scores": {"sha256": sha256_file(args.scores)}}
    if args.experience:
        exp = read_json(args.experience, "experience")
        inputs["experience"] = {"sha256": sha256_file(args.experience), "today": exp.get("today"),
                                "relevant_supplied": exp.get("relevant_supplied")}
    if args.blind_documents:
        inputs["blind_documents"] = {"sha256": sha256_file(args.blind_documents)}
    resumes = [{"id": d.get("id"), "sha256": d.get("sha256"), "format": d.get("format"),
                "method": d.get("method"), "confidence": d.get("confidence"),
                "warnings": len(d.get("warnings", []))} for d in parsed.get("documents", [])]
    record = {
        "record_type": "screening audit record", "skill": SKILL_NAME, "skill_version": SKILL_VERSION,
        "created_utc": args.timestamp or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "python": platform.python_version(), "platform": platform.system(),
        "settings": settings, "rules": SCORING_RULES, "inputs": inputs, "resumes": resumes,
        "resumes_not_processed": len(parsed.get("failures", [])),
        "results": [{"rank": r.get("rank"), "id": r.get("id"), "band": r.get("band"),
                     "score": r.get("score"), "deal_breakers_unmet": r.get("deal_breakers_unmet")}
                    for r in scores.get("ranking", [])],
        "outputs": [{"name": Path(p).name, "sha256": sha256_file(p)} for p in args.output],
        "notice": NOTICE,
    }
    emit(record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
