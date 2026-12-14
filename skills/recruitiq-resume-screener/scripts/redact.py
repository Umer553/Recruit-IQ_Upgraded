#!/usr/bin/env python3
"""Blind mode for the recruitiq-resume-screener skill: hide candidate identity.

Usage:
  python redact.py parsed.json [--name C03="Full Name"] > blind.json
  python redact.py parsed.json [--name ...] --identity-map > identity_map.json

Reads the JSON printed by parse_resumes.py. Replaces names, emails, phone
numbers, web links, addresses, the city/country in the resume header and
personal-detail lines (date of birth, age, gender, marital status, nationality,
religion, ID numbers, photo) with "[redacted]"; --keep-location keeps places
when location is a stated job requirement. File names are dropped; candidates
keep their IDs (C01, ...). Employers, schools and languages stay visible.
With --identity-map it prints only the ID -> identity mapping, which the
reviewer keeps separately until decisions are made. No network calls.
"""
import argparse
import re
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

MARK = "[redacted]"
REJECT_WORDS = set(
    "python tensorflow pytorch keras opencv numpy pandas docker git fastapi flask sql nlp mlops "
    "machine learning deep data analysis science html css javascript java scala react angular "
    "node express spring boot django kubernetes hadoop spark kafka tableau excel powerbi api "
    "rest ifrs gaap sap quickbooks payroll bls acls seo computer vision processing analytics "
    "intelligence artificial network software database development testing quality security "
    "services platform tools skills experience education projects summary profile objective "
    "contact references certifications achievements languages interests hobbies awards "
    "publications portfolio work history background overview engineer developer scientist "
    "analyst manager director consultant architect intern lead senior junior researcher "
    "specialist coordinator supervisor officer executive associate freelancer technician "
    "administrator designer tester trainer head chief president founder accountant nurse "
    "teacher lawyer registered certified university institute college school bachelor master "
    "degree gpa cgpa phd msc bsc llc inc ltd corp corporation plc gmbh pvt co resume "
    "curriculum vitae page phone email github linkedin address nationality present current "
    "available seeking looking based located english urdu arabic french german spanish "
    "marketing sales finance human resources operations".split())

EMAIL_RE = re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9-.]+")
PHONE_RE = re.compile(r"(?<![\w/])(?:\+?\d{1,3}[\s.-]?)?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)")
LINK_RE = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin|github|gitlab|behance|dribbble|medium"
                     r"|twitter|x|facebook|instagram|kaggle|stackoverflow)\.com/\S+", re.IGNORECASE)
DETAIL_RE = re.compile(
    r"^(\W*(?:date\s+of\s+birth|d\.?o\.?b\.?|birth\s*date|born|age|gender|sex|marital\s+status"
    r"|nationality|citizenship|religion|caste|ethnicity|race|father'?s?\s+name|husband'?s?\s+name"
    r"|spouse|children|dependents|cnic|nic|national\s+id\w*(?:\s+card)?(?:\s+(?:no|number))?"
    r"|passport(?:\s+(?:no|number))?|ssn|social\s+security(?:\s+number)?|domicile|blood\s+group"
    r"|health|disability|photo(?:graph)?|address|home\s+address|permanent\s+address|residence)"
    r"\.?\s*[:\-–|]\s*)(.+)$", re.IGNORECASE | re.MULTILINE)


_PLACE = r"[A-Z][\w.'-]+(?: [A-Z][\w.'-]+){0,3}"
PLACE_RE = re.compile(r"^%s(?:, ?%s){1,3}$" % (_PLACE, _PLACE))
LOCATION_LINE_RE = re.compile(r"^(\W*(?:location|based in|city|current location|residing in)"
                              r"\s*[:\-\u2013|]\s*)(.+)$", re.IGNORECASE | re.MULTILINE)
HEADERS = set("summary profile objective experience employment education skills projects certifications "
              "languages interests references achievements awards publications training courses".split())
CONTACT_HEADERS = {"contact", "contact details", "contact information", "personal details",
                   "personal information", "details", "info"}


def redact_header_places(text):
    """Replace 'City, Country' segments in the header/contact block at the top."""
    lines, zone, n = text.split("\n"), True, 0
    for i, line in enumerate(lines[:20]):
        key = line.strip().lower().rstrip(":")
        if key in CONTACT_HEADERS:
            zone = True
            continue
        if key in HEADERS or (key.split() and key.split()[-1] in HEADERS and len(key.split()) <= 3):
            zone = False
        if not zone:
            continue
        parts = re.split(r"(\s*[|\u2022\u00b7]\s*)", line)
        for k in range(0, len(parts), 2):
            if PLACE_RE.match(parts[k].strip()):
                parts[k], n = MARK, n + 1
        lines[i] = "".join(parts)
    return "\n".join(lines), n


def is_valid_name(name):
    name = (name or "").strip()
    words = name.split()
    if not 1 <= len(words) <= 4 or re.search(r"[^A-Za-z\s\-'.]", name):
        return False
    if any(w.lower().strip("-.") in REJECT_WORDS for w in words):
        return False
    if not all(p and p[0].isupper() for w in words for p in w.split("-")):
        return False
    return not (len(words) == 1 and words[0].isupper() and len(words[0]) <= 5)


def detect_name(doc, text):
    for hint in doc.get("name_hints") or []:
        hint = re.sub(r"\s+", " ", hint).strip()
        if is_valid_name(hint):
            return hint.title() if hint.isupper() else hint, "layout_title"
    top = [ln.strip() for ln in text.split("\n") if ln.strip()][:5]
    for line in top:
        if re.search(r"[@|/\d]", line) or (line.isupper() and len(line.split()) > 2):
            continue
        if is_valid_name(line):
            return line.title() if line.isupper() else line, "first_line"
    for m in re.findall(r"\b([A-Z][a-zA-Z\-]+(?:[ \t][A-Z][a-zA-Z\-]+){1,3})\b", "\n".join(top)):
        if is_valid_name(m):
            return m, "top_lines"
    return None, None


def name_pattern(name):
    parts = [name] + [p for p in re.split(r"[\s\-]+", name) if len(p.strip(".")) > 2]
    parts = sorted({p.strip(".") for p in parts}, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])" % "|".join(re.escape(p) for p in parts),
                      re.IGNORECASE)


def redactor(name, keep_location=False):
    pat = name_pattern(name) if name else None
    counts = {"name": 0, "emails": 0, "phones": 0, "links": 0, "personal_details": 0, "location": 0}

    def sub(regex, key, text, repl=MARK):
        new, n = regex.subn(repl, text)
        counts[key] += n
        return new

    def redact(text, header=False):
        if not text:
            return text
        if not keep_location:
            text = sub(LOCATION_LINE_RE, "location", text, lambda m: m.group(1) + MARK)
            if header:
                text, n = redact_header_places(text)
                counts["location"] += n
        text = sub(DETAIL_RE, "personal_details", text, lambda m: m.group(1) + MARK)
        text = sub(EMAIL_RE, "emails", text)
        text = sub(LINK_RE, "links", text)
        text = sub(PHONE_RE, "phones", text)
        if pat:
            text = sub(pat, "name", text)
        return text

    return redact, counts


def parse_names(items):
    names = {}
    for item in items or []:
        cid, sep, value = item.partition("=")
        if not sep or not value.strip():
            fail("--name expects ID=\"Full Name\", got %r" % item)
        names[cid.strip()] = value.strip().strip('"').strip("'")
    return names


def main(argv=None):
    setup_stdout()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("parsed", help="JSON printed by parse_resumes.py")
    ap.add_argument("--name", action="append", metavar='ID="Full Name"',
                    help="supply or correct a candidate's name (repeatable)")
    ap.add_argument("--keep-location", action="store_true",
                    help="keep cities/countries (only when location is a stated job requirement)")
    ap.add_argument("--identity-map", action="store_true",
                    help="print the ID -> identity mapping instead of the redacted documents")
    args = ap.parse_args(argv)
    data = read_json(args.parsed, "parsed resumes")
    docs = documents_by_id(data)
    names = parse_names(args.name)
    unknown = sorted(set(names) - set(docs))
    if unknown:
        fail("unknown candidate IDs in --name: %s" % ", ".join(unknown))

    blind, identities, summary, needs_name = [], {}, {}, []
    for cid, doc in docs.items():
        text = document_text(doc)
        name, source = (names[cid], "supplied") if cid in names else detect_name(doc, text)
        if not name:
            needs_name.append(cid)
        identities[cid] = {"file": doc.get("file"), "sha256": doc.get("sha256"), "name": name,
                           "name_source": source, "emails": sorted(set(EMAIL_RE.findall(text))),
                           "phones": sorted({p.strip() for p in PHONE_RE.findall(text)}),
                           "links": sorted(set(LINK_RE.findall(text)))}
        redact, counts = redactor(name, args.keep_location)
        out = {k: doc[k] for k in ("id", "sha256", "format", "method", "confidence", "pages",
                                   "layouts", "characters", "lines") if k in doc}
        out["chunks"] = [dict(c, text=redact(c.get("text", ""), c.get("index") == 1))
                         for c in doc.get("chunks", [])]
        out["warnings"] = [redact(w) for w in doc.get("warnings", [])]
        out["hidden_text"] = redact(doc.get("hidden_text", ""))
        out["instruction_flags"] = [redact(f) for f in doc.get("instruction_flags", [])]
        blind.append(out)
        summary[cid] = dict(counts, name_found=bool(name))

    if args.identity_map:
        emit({"tool": "redact", "kind": "identity_map", "version": SKILL_VERSION,
              "note": "Keep this file separate from the blind results until decisions are made.",
              "identities": identities})
    else:
        emit({"tool": "redact", "kind": "blind_documents", "version": SKILL_VERSION, "blind": True,
              "location_kept": args.keep_location,
              "documents": blind, "redactions": summary, "needs_name": needs_name,
              "failures": [{k: v for k, v in f.items() if k != "file"}
                           for f in data.get("failures", [])]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
