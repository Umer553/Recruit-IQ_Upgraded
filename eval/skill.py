"""
Accuracy of the Agent Skill's scripts (skills/recruitiq-resume-screener) on synthetic resumes.

The scripts run as subprocesses, exactly as an agent runs them, in blind mode:
parse_resumes -> redact -> experience, then verify_evidence on generated quotes.

Measured
- experience: total months within +/-1 month of the ground truth, and the share of
  resumes where the skill gives the same text and months as the library;
- blind mode: share of resumes whose name, email and city no longer appear in the
  redacted text, and how often the name was detected for the identity map;
- quote checking, four generated quotes per resume:
    genuine  - a span of 6-14 words copied from the resume (should be accepted),
    typo     - the same span with two letters swapped in one long word (should be
               accepted by the fuzzy fallback, recording the resume's wording),
    altered  - the same span with one word replaced by a word from another resume
               (should be rejected; this is a claim the resume does not make),
    borrowed - a line from another resume with at least one word this resume never uses
               (should be rejected).

Not measured here: the agent's own requirement drafting and labelling (that needs an
independent human labeller), and the band rule's validity (the golden labels were
derived with the same rule, so agreement would be circular). The generator and the
scripts share an author, so these numbers are an upper bound for real resumes.
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from eval import synthetic

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "recruitiq-resume-screener" / "scripts"


def _run(script: str, *args, out: Path | None = None) -> dict:
    done = subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, timeout=1800)
    if done.returncode != 0:
        raise RuntimeError(f"{script} failed: {done.stdout.decode()[:500]} {done.stderr.decode()[:500]}")
    text = done.stdout.decode("utf-8")
    if out:
        out.write_text(text, encoding="utf-8")
    return json.loads(text)


def _text(doc: dict) -> str:
    return "\n".join(c["text"] for c in doc["chunks"])


def _words(line: str) -> list[str]:
    return [w for w in line.split() if w != "[redacted]"]


def _make_quotes(texts: dict[str, str], seed: int) -> dict[str, dict[str, str]]:
    rng = random.Random(seed)
    lines = {cid: [ln.strip() for ln in t.split("\n") if len(_words(ln)) >= 6 and "[redacted]" not in ln]
             for cid, t in texts.items()}
    vocab = sorted({w for ls in lines.values() for ln in ls for w in re.findall(r"[A-Za-z]{4,}", ln)})
    ids = sorted(texts)
    quotes = {}
    for cid in ids:
        if not lines[cid]:
            continue
        words = rng.choice(lines[cid]).split()
        k = min(len(words), rng.randint(6, 14))
        start = rng.randint(0, len(words) - k)
        genuine = words[start:start + k]
        pos = [i for i, w in enumerate(genuine) if re.fullmatch(r"[A-Za-z]{4,}[.,;:]?", w)]
        altered = list(genuine)
        i = rng.choice(pos) if pos else len(altered) - 1
        own = set(re.findall(r"[a-z]+", texts[cid].lower()))
        altered[i] = rng.choice([w for w in vocab if w.lower() not in own])
        lowered = " ".join(texts[cid].split()).lower()
        # a borrowed line must make a claim this resume doesn't: at least one of its words is absent
        other = [ln for o in ids if o != cid for ln in lines[o]
                 if " ".join(ln.split()).lower() not in lowered
                 and set(re.findall(r"[a-z]{4,}", ln.lower())) - own]
        typo = list(genuine)
        long_words = [i for i, w in enumerate(typo) if re.fullmatch(r"[A-Za-z]{6,}", w)]
        if long_words:
            j = rng.choice(long_words)
            w = typo[j]
            typo[j] = w[:2] + w[3] + w[2] + w[4:]
        quotes[cid] = {"G": " ".join(genuine), "T": " ".join(typo), "A": " ".join(altered),
                       "B": rng.choice(other)}
    return quotes


def run(n: int = 600, seed: int = 2029) -> dict:
    from recruitiq.extraction.experience import extract_work_experience
    from recruitiq.parsing import extract_text

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        pairs = synthetic.generate(n, tmp / "res", seed)
        parsed = _run("parse_resumes.py", tmp / "res", out=tmp / "parsed.json")
        blind = _run("redact.py", tmp / "parsed.json", out=tmp / "blind.json")
        ids = _run("redact.py", tmp / "parsed.json", "--identity-map")["identities"]
        exp = _run("experience.py", "--documents", tmp / "blind.json", "--today", synthetic.TODAY.isoformat())
        by_file = {d["file"]: d["id"] for d in parsed["documents"]}
        raw = {d["id"]: _text(d) for d in parsed["documents"]}
        texts = {d["id"]: _text(d) for d in blind["documents"]}
        months = {c["id"]: c["total_months"] for c in exp["candidates"]}

        rows = []
        for cand, path in pairs:
            cid = by_file[path.name]
            lib_text = extract_text(path).text
            lib_months = extract_work_experience(lib_text, today=synthetic.TODAY).total_months
            blind_low = texts[cid].lower()
            name_parts = [p for p in re.split(r"[\s-]+", cand.name) if len(p) > 2]
            rows.append({
                "error": abs(months[cid] - cand.truth["total_months"]),
                "year_only": cand.date_format == "year_only",
                "same_as_library": raw[cid] == lib_text and months[cid] == lib_months,
                "name_hidden": not any(re.search(rf"(?<![a-z]){re.escape(p.lower())}(?![a-z])", blind_low)
                                       for p in name_parts),
                "email_hidden": cand.email.lower() not in blind_low,
                "city_hidden": cand.city.lower() not in blind_low,
                "name_detected": ids[cid]["name"] == cand.name,
            })

        quotes = _make_quotes(texts, seed)
        labels = {"candidates": [
            {"id": cid, "labels": [{"requirement": k, "status": "met", "quote": q} for k, q in qs.items()]}
            for cid, qs in quotes.items()]}
        (tmp / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
        verified = _run("verify_evidence.py", "--documents", tmp / "blind.json",
                        "--labels", tmp / "labels.json")

    outcome = {"G": [], "T": [], "A": [], "B": []}
    for c in verified["candidates"]:
        for lab in c["labels"]:
            outcome[lab["requirement"]].append(lab["verification"])
    share = lambda xs, pred: sum(map(pred, xs)) / len(xs)  # noqa: E731
    month_rows = [r for r in rows if not r["year_only"]]
    return {
        "n": n, "seed": seed,
        "experience_within_1m_month_precise": share(month_rows, lambda r: r["error"] <= 1),
        "experience_within_1m_all": share(rows, lambda r: r["error"] <= 1),
        "same_text_and_months_as_library": share(rows, lambda r: r["same_as_library"]),
        "blind_name_hidden": share(rows, lambda r: r["name_hidden"]),
        "blind_email_hidden": share(rows, lambda r: r["email_hidden"]),
        "blind_city_hidden": share(rows, lambda r: r["city_hidden"]),
        "name_detected_for_identity_map": share(rows, lambda r: r["name_detected"]),
        "quotes": {
            "genuine_accepted": share(outcome["G"], lambda v: v in ("exact", "fuzzy")),
            "typo_accepted": share(outcome["T"], lambda v: v in ("exact", "fuzzy")),
            "altered_rejected": share(outcome["A"], lambda v: v == "unsupported"),
            "borrowed_rejected": share(outcome["B"], lambda v: v == "unsupported"),
            "per_kind": len(outcome["G"]),
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else 60, 7), indent=2))
