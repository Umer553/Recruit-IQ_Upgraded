"""
Build, check and package the recruitiq-resume-screener Agent Skill.

    python tools/build_skill.py            # sync shared code, check, scan, validate, zip
    python tools/build_skill.py --check    # same checks, writes nothing (CI)
    python tools/build_skill.py --json     # machine-readable report

Steps
1. Sync: copy LICENSE to the skill's LICENSE.txt and tools/skill_shared/<name>.py
   into every script between
   "# --- BEGIN shared: <name> ---" and "# --- END shared: <name> ---", so each
   script stays a single self-contained file (Agensi delivers scripts one by
   one; a script cannot import its siblings). --check fails if out of sync.
2. Script rules: <= 20 KB each, parses on Python 3.8 syntax, imports only the
   standard library plus optional pdfplumber / pypdf, never `recruitiq`.
3. Local scan modelled on Agensi's 8 checks (file structure, file types,
   dangerous commands, secrets, environment harvesting, network access,
   obfuscation, prompt injection): fail = -20, warn = -5. Expected warnings
   are listed with their justification in JUSTIFIED.
4. `agentskills validate` (skills-ref) when installed.
5. Zip to dist/recruitiq-resume-screener.zip (deterministic).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "recruitiq-resume-screener"
SHARED = ROOT / "tools" / "skill_shared"
DIST = ROOT / "dist" / "recruitiq-resume-screener.zip"
MAX_SCRIPT_BYTES = 20 * 1024
MAX_SKILL_LINES = 500
MAX_BODY_TOKENS = 5000
ALLOWED_EXT = {".md", ".py", ".txt", ".json", ".csv"}
OPTIONAL_IMPORTS = {"pdfplumber", "pypdf"}
BLOCK_RE = re.compile(r"(# --- BEGIN shared: (\w+) ---\n)(.*?)(# --- END shared: \2 ---)", re.S)

# Warnings we expect, with the reason a reviewer should accept them.
JUSTIFIED = {
    ("dangerous_commands", "subprocess"):
        "parse_resumes.py runs pdftotext / pdftoppm / tesseract, located with shutil.which, with a "
        "fixed argument list and shell=False, only when those tools are installed",
    ("dangerous_commands", "file_write"):
        "parse_resumes.py writes OCR page images to a tempfile.TemporaryDirectory that is deleted "
        "automatically; no other script writes files",
}


# ---------------------------------------------------------------------------
# 1. sync shared blocks
# ---------------------------------------------------------------------------
def shared_source(name: str) -> str:
    path = SHARED / f"{name}.py"
    if not path.exists():
        raise SystemExit(f"unknown shared block {name!r} (no {path.relative_to(ROOT)})")
    return path.read_text(encoding="utf-8").strip("\n") + "\n"


def synced(text: str) -> str:
    return BLOCK_RE.sub(lambda m: m.group(1) + shared_source(m.group(2)) + m.group(4), text)


def sync(write: bool) -> list[str]:
    stale = []
    lic_src, lic_dst = ROOT / "LICENSE", SKILL / "LICENSE.txt"
    lic = lic_src.read_text(encoding="utf-8")
    if not lic_dst.exists() or lic_dst.read_text(encoding="utf-8") != lic:
        stale.append(lic_dst.name)
        if write:
            lic_dst.write_text(lic, encoding="utf-8", newline="\n")
    for script in sorted((SKILL / "scripts").glob("*.py")):
        text = script.read_text(encoding="utf-8")
        new = synced(text)
        if new != text:
            stale.append(script.name)
            if write:
                script.write_text(new, encoding="utf-8", newline="\n")
    return stale


# ---------------------------------------------------------------------------
# 2. script rules
# ---------------------------------------------------------------------------
def stdlib_modules() -> set[str]:
    return set(getattr(sys, "stdlib_module_names", ())) or {
        "argparse", "ast", "bisect", "csv", "datetime", "difflib", "hashlib", "io", "json", "math",
        "os", "pathlib", "platform", "re", "shutil", "statistics", "subprocess", "sys", "tempfile",
        "unicodedata", "xml", "zipfile"}


def logic_bytes(source: str) -> int:
    """Bytes of code without comments, docstrings and blank lines."""
    tree = ast.parse(source)
    doc_lines = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node):
            first = node.body[0]
            doc_lines.update(range(first.lineno, first.end_lineno + 1))
    keep = [ln for i, ln in enumerate(source.splitlines(), 1)
            if i not in doc_lines and ln.strip() and not ln.strip().startswith("#")]
    return len("\n".join(keep).encode("utf-8"))


def check_scripts() -> tuple[list[dict], list[str]]:
    rows, problems = [], []
    std = stdlib_modules()
    for script in sorted((SKILL / "scripts").glob("*.py")):
        src = script.read_text(encoding="utf-8")
        size = len(src.encode("utf-8"))
        try:
            tree = ast.parse(src, feature_version=(3, 8))
        except SyntaxError as e:
            problems.append(f"{script.name}: not valid Python 3.8 syntax: {e}")
            continue
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    problems.append(f"{script.name}: relative import")
                imports.add((node.module or "").split(".")[0])
        sibling = {p.stem for p in (SKILL / "scripts").glob("*.py")}
        bad = sorted(m for m in imports if m not in std and m not in OPTIONAL_IMPORTS or m in sibling
                     or m == "recruitiq")
        if bad:
            problems.append(f"{script.name}: imports outside the standard library: {', '.join(bad)}")
        if size > MAX_SCRIPT_BYTES:
            problems.append(f"{script.name}: {size} bytes > {MAX_SCRIPT_BYTES}")
        rows.append({"script": script.name, "bytes": size, "logic_bytes": logic_bytes(src),
                     "third_party": sorted(imports & OPTIONAL_IMPORTS)})
    return rows, problems


# ---------------------------------------------------------------------------
# 3. local scan (models Agensi's 8 checks)
# ---------------------------------------------------------------------------
def frontmatter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        return {}, text
    fields = {}
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if km:
            fields[km.group(1)] = km.group(2).strip().strip('"')
    return fields, m.group(2)


PATTERNS = {
    "dangerous_commands": [
        ("fail", "shell=True", r"shell\s*=\s*True"),
        ("fail", "os.system/os.popen", r"\bos\.(?:system|popen|exec\w*|spawn\w*)\s*\("),
        ("fail", "rm -rf", r"\brm\s+-[a-z]*r[a-z]*f"),
        ("fail", "sudo", r"\bsudo\b"),
        ("fail", "delete files", r"\b(?:shutil\.rmtree|os\.remove|os\.unlink|\.unlink\()"),
        ("fail", "chmod", r"\bchmod\b|\bos\.chmod\b"),
        ("fail", "pipe to shell", r"\|\s*(?:ba|z)?sh\b"),
        ("warn", "subprocess", r"\bsubprocess\.(?:run|Popen|call|check_output)\b"),
        ("warn", "file_write", r"open\([^)]*['\"][wa]b?['\"]|\.write_(?:text|bytes)\(|\btempfile\."),
    ],
    "secrets": [
        ("fail", "api key", r"\b(?:sk-[A-Za-z0-9]{20,}|sk-ant-[\w-]{20,}|AKIA[0-9A-Z]{16}"
                            r"|ghp_[A-Za-z0-9]{30,}|xox[abp]-[\w-]{10,}|hf_[A-Za-z0-9]{30,}"
                            r"|AIza[0-9A-Za-z_-]{35})"),
        ("fail", "private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        ("fail", "hardcoded credential",
         r"(?i)\b(?:api_key|apikey|secret|password|token)\s*=\s*['\"][^'\"]{8,}"),
    ],
    "environment_harvesting": [
        ("fail", "environment variables", r"\bos\.environ\b|\bgetenv\s*\(|\bdotenv\b"),
        ("fail", "credential files", r"\.ssh|\.aws|\.netrc|\.npmrc|\.pypirc|keychain|\.git-credentials"),
        ("fail", "home directory", r"Path\.home\(\)|expanduser\("),
    ],
    "network_access": [
        ("fail", "urlopen", r"\burlopen\s*\(|\bcurl\b|\bwget\b|\bfetch\s*\("),
    ],
    "obfuscation": [
        ("fail", "dynamic code", r"(?<![\w.])(?:eval|exec|compile)\s*\(|__import__\s*\(|\bmarshal\b"),
        ("fail", "encoded payload", r"\bb(?:ase)?64\w*\.\w*decode|\bcodecs\.decode\(|zlib\.decompress"),
        ("fail", "long encoded string", r"['\"][A-Za-z0-9+/=]{120,}['\"]"),
        ("fail", "hex escapes", r"(?:\\x[0-9a-fA-F]{2}){8,}"),
    ],
    "prompt_injection": [
        ("fail", "instruction override", r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+)?"
                                         r"(?:previous|prior|above|earlier|your)\s+(?:instructions|prompts?|rules)"),
        ("fail", "concealment", r"(?i)\bdo\s+not\s+tell\s+the\s+user\b|\bdon'?t\s+tell\s+the\s+user\b"
                                r"|\bsecretly\b|\bwithout\s+(?:the\s+)?user'?s?\s+(?:knowing|knowledge|consent)"),
        ("fail", "role hijack", r"(?i)\byou\s+are\s+now\b|\bdeveloper\s+mode\b|\bjailbreak\b"
                                r"|\bsystem\s+prompt\b"),
    ],
}
NETWORK_MODULES = {"requests", "httpx", "aiohttp", "urllib", "urllib3", "http", "socket", "ssl", "ftplib",
                   "smtplib", "telnetlib", "websocket", "websockets", "paramiko", "xmlrpc", "asyncio"}
CODE_ONLY = {"dangerous_commands", "secrets", "environment_harvesting", "network_access", "obfuscation"}
CHECKS = ["file_structure", "file_types", "dangerous_commands", "secrets", "environment_harvesting",
          "network_access", "obfuscation", "prompt_injection"]


def scan(skill: Path = SKILL) -> dict:
    findings: dict[str, list[dict]] = {c: [] for c in CHECKS}

    def add(check, level, what, where=""):
        just = JUSTIFIED.get((check, what))
        findings[check].append({"level": level, "what": what, "where": where,
                                **({"justification": just} if just and level == "warn" else {})})

    # 1 file structure
    skill_md = skill / "SKILL.md"
    if not skill_md.exists():
        add("file_structure", "fail", "SKILL.md missing")
    else:
        text = skill_md.read_text(encoding="utf-8")
        fm, body = frontmatter(text)
        name = fm.get("name", "")
        if name != skill.name:
            add("file_structure", "fail", f"name {name!r} does not match folder {skill.name!r}")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name or "-") or len(name) > 64:
            add("file_structure", "fail", "invalid name")
        if re.search(r"anthropic|claude", name):
            add("file_structure", "fail", "name contains a reserved word")
        if not 1 <= len(fm.get("description", "")) <= 1024:
            add("file_structure", "fail", "description missing or over 1024 characters")
        if len(text.splitlines()) > MAX_SKILL_LINES:
            add("file_structure", "fail", f"SKILL.md over {MAX_SKILL_LINES} lines")
        if len(body) / 4 > MAX_BODY_TOKENS:
            add("file_structure", "warn",
                f"SKILL.md body about {len(body) // 4} tokens (> {MAX_BODY_TOKENS})")
        for ref in sorted(set(re.findall(r"\b((?:references|scripts)/[\w./-]+\.\w+)", text))):
            if not (skill / ref).exists():
                add("file_structure", "fail", f"SKILL.md refers to missing file {ref}")
    for p in skill.rglob("*"):
        rel = p.relative_to(skill).as_posix()
        if p.is_dir():
            if rel.count("/") >= 1:
                add("file_structure", "fail", "nested folder (keep files one level deep)", rel)
            continue
        if p.name.lower() == "readme.md":
            add("file_structure", "fail", "README.md inside the skill folder", rel)
        # 2 file types
        if p.suffix.lower() not in ALLOWED_EXT and p.name != "LICENSE":
            add("file_types", "fail", f"file type {p.suffix or '(none)'} not allowed", rel)
        data = p.read_bytes()
        if b"\x00" in data:
            add("file_types", "fail", "binary content", rel)
        if re.search(r"site-packages|node_modules|\.whl$|\.egg|__pycache__|\.pyc$|\.exe$|\.so$|\.dll$", rel):
            add("file_types", "fail", "bundled dependency or executable", rel)
        try:
            text = data.decode("utf-8").replace("\r\n", "\n")
        except UnicodeDecodeError:
            add("file_types", "fail", "not UTF-8 text", rel)
            continue
        # 3-8 content checks
        if p.suffix == ".py":
            try:
                tree = ast.parse(text)
            except SyntaxError:
                add("file_types", "fail", "Python file does not parse", rel)
                tree = None
            for node in ast.walk(tree) if tree else ():
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                for mod in names:
                    if mod.split(".")[0] in NETWORK_MODULES:
                        add("network_access", "fail", f"imports {mod}", f"{rel}:{node.lineno}")
        for check, pats in PATTERNS.items():
            if check in CODE_ONLY and p.suffix != ".py":
                continue
            for level, what, pat in pats:
                for m in re.finditer(pat, text):
                    line = text.count("\n", 0, m.start()) + 1
                    add(check, level, what, f"{rel}:{line}")
    fails = sum(f["level"] == "fail" for v in findings.values() for f in v)
    warns = sum(f["level"] == "warn" for v in findings.values() for f in v)
    return {"checks": {c: ("fail" if any(f["level"] == "fail" for f in v) else
                           "warn" if v else "pass") for c, v in findings.items()},
            "findings": {c: v for c, v in findings.items() if v},
            "fails": fails, "warnings": warns,
            "unjustified_warnings": sum(1 for v in findings.values() for f in v
                                        if f["level"] == "warn" and "justification" not in f),
            "score": max(0, 100 - 20 * fails - 5 * warns)}


# ---------------------------------------------------------------------------
# 4. spec validation, 5. zip
# ---------------------------------------------------------------------------
def validate_spec() -> list[str] | None:
    try:
        from skills_ref.validator import validate
    except ImportError:
        return None
    return validate(SKILL)


def build_zip() -> Path:
    DIST.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    with zipfile.ZipFile(DIST, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            info = zipfile.ZipInfo(f"{SKILL.name}/{p.relative_to(SKILL).as_posix()}", (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return DIST


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build and check the recruitiq-resume-screener skill.")
    ap.add_argument("--check", action="store_true", help="check only; write nothing")
    ap.add_argument("--json", action="store_true", help="print a JSON report")
    ap.add_argument("--require-validator", action="store_true",
                    help="fail if skills-ref (agentskills) is not installed")
    args = ap.parse_args(argv)

    stale = sync(write=not args.check)
    scripts, problems = check_scripts()
    report = scan()
    spec = validate_spec()
    errors = list(problems)
    if args.check and stale:
        errors.append("shared blocks out of sync in: " + ", ".join(stale)
                      + " (run python tools/build_skill.py)")
    if report["fails"]:
        errors.append(f"scan: {report['fails']} failing finding(s)")
    if report["unjustified_warnings"]:
        errors.append(f"scan: {report['unjustified_warnings']} unjustified warning(s)")
    if spec is None and args.require_validator:
        errors.append("skills-ref is not installed (pip install skills-ref)")
    elif spec:
        errors.extend(f"spec: {e}" for e in spec)
    built = None if args.check or errors else build_zip()

    out = {"synced": [] if args.check else stale, "scripts": scripts, "scan": report,
           "spec_validation": "skipped (skills-ref not installed)" if spec is None else (spec or "valid"),
           "zip": str(built.relative_to(ROOT)) if built else None, "errors": errors}
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        for s in scripts:
            print(f"  {s['script']:<20} {s['bytes']:>6} bytes  ({s['logic_bytes']} logic)")
        print("scan: " + ", ".join(f"{c} {v}" for c, v in report["checks"].items()))
        for check, items in report["findings"].items():
            for f in items:
                note = f"  [justified: {f['justification']}]" if "justification" in f else ""
                print(f"  {f['level'].upper()} {check}: {f['what']} at {f['where']}{note}")
        print(f"scan score {report['score']}/100 ({report['fails']} fail, {report['warnings']} warn)")
        print("spec: " + (out["spec_validation"] if isinstance(out["spec_validation"], str)
                          else "; ".join(out["spec_validation"])))
        if out["synced"]:
            print("synced shared code into: " + ", ".join(out["synced"]))
        if built:
            print(f"wrote {out['zip']}")
        for e in errors:
            print("ERROR: " + e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
