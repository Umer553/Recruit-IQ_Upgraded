#!/usr/bin/env python3
"""Check every evidence quote against the resume text (recruitiq-resume-screener).

Usage:
  python verify_evidence.py --documents blind.json --labels labels.json [more.json ...] \
      [--requirements requirements.json] > verified.json

--documents is the JSON the labels were made from (redact.py output in blind
mode, parse_resumes.py output otherwise). Each "met" or "partial" label needs
a quote copied from that candidate's resume. A quote is accepted when it
matches exactly after normalising case, quotes, dashes, bullets and spacing,
or, failing that, when a stretch of the resume matches it at >= 90%
similarity and contains every word of the quote in the same order (small
typos allowed in words of 3+ letters; short words and numbers exact). The resume's own wording
is then recorded. Quotes that match
nothing, or only text hidden in white/tiny font, are downgraded to
"not_found" ("not found in the resume"). With --requirements, requirements
without a label are added as not_found. No network calls.
"""
import argparse
import bisect
import re
import sys
from difflib import SequenceMatcher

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

FUZZY_MIN = 0.90
KEY_WORD_MIN = 0.80
STATUS_ALIASES = {"met": "met", "meets": "met", "partial": "partial", "partially met": "partial",
                  "not_found": "not_found", "not found": "not_found", "missing": "not_found",
                  "not_met": "not_found", "not met": "not_found", "absent": "not_found",
                  "none": "not_found", "unknown": "not_found"}


def key_words_kept(quote, window):
    """Every word of the quote must appear in the matched text, in the same order. Words of
    3+ letters may carry a small typo (>= 80% similar); short words and numbers must match
    exactly. So 'Java' never matches 'Python', 'Go' never 'C', and '80' never '18'."""
    have, pos = re.findall(r"[a-z0-9+#]+", window), 0
    for t in re.findall(r"[a-z0-9+#]+", quote):
        while pos < len(have) and not same_word(t, have[pos]):
            pos += 1
        if pos == len(have):
            return False
        pos += 1
    return True


def same_word(a, b):
    if a == b:
        return True
    if len(a) < 3 or any(c.isdigit() for c in a + b):
        return False
    return SequenceMatcher(None, a, b).ratio() >= KEY_WORD_MIN


class Index:
    """Normalised resume text with a map back to line numbers and original wording."""

    def __init__(self, text, hidden=""):
        self.lines = text.split("\n")
        parts, self.starts, self.line_no = [], [], []
        pos = 0
        for i, line in enumerate(self.lines, 1):
            n = normalize(line)
            if n:
                self.starts.append(pos)
                self.line_no.append(i)
                parts.append(n)
                pos += len(n) + 1
        self.text = " ".join(parts)
        self.hidden = normalize(hidden)
        self.words, self.word_pos = [], []
        for m in re.finditer(r"\S+", self.text):
            self.words.append(m.group(0))
            self.word_pos.append(m.start())

    def line_at(self, pos):
        k = bisect.bisect_right(self.starts, pos) - 1
        return self.line_no[max(k, 0)] if self.line_no else None

    def exact(self, parts):
        start, first = 0, None
        for p in parts:
            k = self.text.find(p, start)
            if k < 0:
                return None
            first = k if first is None else first
            start = k + len(p)
        return first

    def fuzzy(self, quote):
        qw = quote.split()
        if not qw or not self.words:
            return None
        sm = SequenceMatcher(None, autojunk=False)
        sm.set_seq2(quote)
        found = []
        for size in {max(1, len(qw) - 1), len(qw), len(qw) + 1}:
            for i in range(0, max(1, len(self.words) - size + 1)):
                window = " ".join(self.words[i:i + size])
                sm.set_seq1(window)
                if sm.real_quick_ratio() >= FUZZY_MIN and sm.quick_ratio() >= FUZZY_MIN:
                    r = sm.ratio()
                    if r >= FUZZY_MIN:
                        found.append((r, i, window))
        for r, i, window in sorted(found, reverse=True):
            if key_words_kept(quote, window):
                return round(r, 3), self.word_pos[i], window
        return None

    def hidden_only(self, q):
        return bool(self.hidden) and q in self.hidden and self.text.count(q) <= self.hidden.count(q)

    def original_line(self, line):
        return self.lines[line - 1].strip() if line else None


def check(label, idx):
    claimed = str(label.get("status", "")).strip().lower().replace("-", "_")
    status = STATUS_ALIASES.get(claimed, STATUS_ALIASES.get(claimed.replace("_", " ")))
    if status is None:
        fail("unknown status %r for requirement %s; use met, partial or not_found"
             % (label.get("status"), label.get("requirement")))
    quote = str(label.get("quote") or "").strip().strip('"').strip()
    out = {"requirement": label.get("requirement"), "status": status, "claimed_status": status,
           "quote": quote, "verification": "not_applicable", "line": None}
    if label.get("note"):
        out["note"] = label["note"]
    if status == "not_found":
        out["quote"] = ""
        return out
    parts = [p for p in (normalize(x) for x in re.split(r"\.\.\.|…", quote)) if p]
    if not parts:
        out.update(status="not_found", verification="missing_quote",
                   reason="no quote given, so the requirement is " + NOT_FOUND)
        return out
    pos = idx.exact(parts)
    if pos is not None:
        if all(idx.hidden_only(p) for p in parts):
            out.update(status="not_found", verification="hidden_text_only",
                       reason="the quote appears only in hidden (white or tiny) text")
            return out
        out.update(verification="exact", line=idx.line_at(pos))
        return out
    found = idx.fuzzy(" ".join(parts)) if len(parts) == 1 else None
    if found:
        ratio, pos, matched = found
        out.update(verification="fuzzy", similarity=ratio, line=idx.line_at(pos),
                   resume_text=idx.original_line(idx.line_at(pos)), matched=matched)
        return out
    out.update(status="not_found", verification="unsupported",
               reason="the quote does not appear in the resume text, so the requirement is " + NOT_FOUND)
    return out


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--documents", required=True, help="redact.py or parse_resumes.py output")
    ap.add_argument("--labels", required=True, nargs="+", help="label file(s) written by the agent")
    ap.add_argument("--requirements", help="confirmed requirements (JSON), to catch unlabelled ones")
    args = ap.parse_args(argv)
    docs = documents_by_id(read_json(args.documents, "documents"))
    cands, seen_ids = [], set()
    for path in args.labels:
        labels = read_json(path, "labels")
        part = labels.get("candidates") if isinstance(labels, dict) else None
        if not isinstance(part, list):
            fail("%s needs a 'candidates' list; see references/labels_schema.md" % path)
        for cand in part:
            if cand.get("id") in seen_ids:
                fail("candidate %s is labelled more than once" % cand.get("id"))
            seen_ids.add(cand.get("id"))
            cands.append(cand)
    req_ids = []
    if args.requirements:
        reqs = read_json(args.requirements, "requirements")
        req_ids = [r["id"] for k in ("must_have", "nice_to_have") for r in reqs.get(k, [])]

    summary = {"labels": 0, "exact": 0, "fuzzy": 0, "unsupported": 0, "missing_quote": 0,
               "hidden_text_only": 0, "not_applicable": 0, "unlabelled": 0, "downgraded": 0}
    results, unknown = [], []
    for cand in cands:
        cid = cand.get("id")
        if cid not in docs:
            unknown.append(cid)
            continue
        doc = docs[cid]
        idx = Index(document_text(doc), doc.get("hidden_text", ""))
        checked, seen = [], set()
        for label in cand.get("labels", []):
            r = check(label, idx)
            seen.add(r["requirement"])
            checked.append(r)
        for rid in req_ids:
            if rid not in seen:
                checked.append({"requirement": rid, "status": "not_found", "claimed_status": None,
                                "quote": "", "verification": "unlabelled", "line": None,
                                "reason": "no label was given, so the requirement is " + NOT_FOUND})
        for r in checked:
            summary["labels"] += 1
            summary[r["verification"]] += 1
            summary["downgraded"] += r["claimed_status"] not in (None, r["status"])
        results.append({"id": cid, "labels": checked})
    if unknown:
        fail("labels refer to unknown candidate IDs: %s" % ", ".join(map(str, unknown)),
             "use the IDs from the --documents file")
    emit({"tool": "verify_evidence", "version": SKILL_VERSION, "fuzzy_threshold": FUZZY_MIN,
          "summary": summary, "candidates": results})
    return 0


if __name__ == "__main__":
    sys.exit(main())
