"""
recruitiq command line.

    recruitiq screen --jd jd.txt --resumes ./folder --out ./results
    recruitiq requirements --jd jd.txt          # show how the JD was understood
    recruitiq parse resume.pdf                  # show extracted text / experience
    recruitiq doctor                            # which optional features are available

Offline by default. Network features are explicit opt-ins:
    --semantic    load the MiniLM embedding model (downloads it on first use)
    --bert-ner    send resume text to the HuggingFace NER API (needs HF_API_TOKEN)
    --llm-domain  send the JD to the Anthropic API for unknown domains (needs ANTHROPIC_API_KEY)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime
from pathlib import Path

from recruitiq import __version__
from recruitiq.config import Settings, feature_report


def _read_jd(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"Job description not found: {path}")
    if p.suffix.lower() in {".txt", ".md", ""}:
        return p.read_text(encoding="utf-8-sig")
    from recruitiq.parsing import extract_text

    return extract_text(p).text


def _csv_list(value: str | None) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()] if value else []


def _load_dotenv():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(Path.cwd() / ".env")


def cmd_screen(args) -> int:
    from recruitiq.audit import write_audit_record
    from recruitiq.export import write_outputs
    from recruitiq.pipeline import screen
    from recruitiq.requirements import parse_requirements
    from recruitiq.scoring import BAND_LABELS, DECISION_NOTICE

    settings = Settings(
        today=date.fromisoformat(args.today) if args.today else None,
        use_semantic=args.semantic, use_bert_ner=args.bert_ner, allow_llm=args.llm_domain,
        blind=args.blind,
    )
    if settings.network_features:
        _load_dotenv()
        print("Network features enabled: " + ", ".join(settings.network_features), file=sys.stderr)

    jd_text = _read_jd(args.jd)
    requirements = parse_requirements(
        jd_text, allow_llm=settings.allow_llm, must_override=_csv_list(args.must),
        nice_override=_csv_list(args.nice), min_years_override=args.min_years,
    )
    resumes = args.resumes if len(args.resumes) > 1 else args.resumes[0]
    if isinstance(resumes, str) and not Path(resumes).exists():
        print(f"Resume path not found: {resumes}", file=sys.stderr)
        return 2

    run = screen(jd_text, resumes, settings, requirements=requirements)
    formats = [f for f in _csv_list(args.format)] or ["json", "csv"]
    bad = [f for f in formats if f not in ("json", "csv", "md")]
    if bad:
        print(f"Unknown format(s): {', '.join(bad)} (use json, csv, md)", file=sys.stderr)
        return 2
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    outputs = write_outputs(run, args.out, formats, blind=settings.blind, stamp=stamp)
    audit = write_audit_record(run, args.out, outputs, stamp)

    if not args.quiet:
        req = run.requirements
        print(f"Job: {req.title or '(untitled)'} | domain: {req.domain} | "
              f"must-have: {len(req.must_have)} | nice-to-have: {len(req.nice_to_have)} | "
              f"years: {req.required_years:g}+")
        for r in run.results[: args.top or None]:
            who = r.candidate_id if settings.blind else f"{r.name}"
            flag = "  [review]" if r.needs_review else ""
            print(f"#{r.rank:<3} {who[:28]:<28} {r.final_score * 100:5.1f}%  "
                  f"{BAND_LABELS[r.band]:<36} must {r.must_met}/{r.must_total}{flag}")
        for f in run.failures:
            print(f"FAILED  {'(hidden)' if settings.blind else f['file']}: {f['reason']}")
        print(f"\nWrote {', '.join(p.name for p in outputs.values())} and {audit.name} "
              f"to {Path(args.out).resolve()}")
        print(DECISION_NOTICE)
    return 0 if run.results else 1


def cmd_requirements(args) -> int:
    from recruitiq.requirements import parse_requirements

    req = parse_requirements(_read_jd(args.jd), allow_llm=args.llm_domain,
                             must_override=_csv_list(args.must), nice_override=_csv_list(args.nice),
                             min_years_override=args.min_years)
    print(json.dumps(req.to_dict(), indent=2))
    return 0


def cmd_parse(args) -> int:
    from recruitiq.extraction.experience import extract_work_experience
    from recruitiq.parsing import extract_text

    today = date.fromisoformat(args.today) if args.today else None
    for path in args.files:
        parsed = extract_text(path)
        exp = extract_work_experience(parsed.text, today=today)
        if args.json:
            print(json.dumps({"file": Path(path).name, "method": parsed.extraction_method,
                              "confidence": parsed.confidence, "pages": parsed.page_count,
                              "layouts": parsed.layouts, "warnings": parsed.warnings,
                              "text": parsed.text, "experience_months": exp.total_months,
                              "jobs": exp.jobs, "gaps": exp.gaps}, indent=2))
            continue
        print(f"== {Path(path).name}: {parsed.extraction_method}, confidence {parsed.confidence}, "
              f"layouts {parsed.layouts}")
        print(parsed.text)
        print(f"-- {exp.total_years} years across {exp.blocks_found} jobs")
        for job in exp.jobs:
            print(f"   {job['start']}..{job['end']} ({job['months']} mo, {job['precision']}) {job['title']}")
    return 0


def cmd_doctor(_args) -> int:
    print(json.dumps({"recruitiq": __version__, "python": sys.version.split()[0],
                      **feature_report()}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="recruitiq", description="Offline, auditable resume screening.")
    p.add_argument("--version", action="version", version=f"recruitiq {__version__}")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)

    def jd_options(sp):
        sp.add_argument("--jd", required=True, help="job description (.txt, .md, .pdf or .docx)")
        sp.add_argument("--must", help="comma-separated skills to treat as must-have")
        sp.add_argument("--nice", help="comma-separated skills to treat as nice-to-have")
        sp.add_argument("--min-years", type=float, help="override the minimum years of experience")
        sp.add_argument("--llm-domain", action="store_true",
                        help="opt in: send the JD to the Anthropic API if the domain is unclear")

    s = sub.add_parser("screen", help="screen and rank resumes against a job description")
    jd_options(s)
    s.add_argument("--resumes", required=True, nargs="+", help="folder or resume files")
    s.add_argument("--out", required=True, help="output folder")
    s.add_argument("--format", default="json,csv", help="comma-separated: json, csv, md")
    s.add_argument("--today", help="YYYY-MM-DD used for 'Present' (default: today)")
    s.add_argument("--blind", action="store_true", help="hide names/contact details in outputs")
    s.add_argument("--top", type=int, default=0, help="show only the top N in the console")
    s.add_argument("--quiet", action="store_true")
    s.add_argument("--semantic", action="store_true", help="opt in: embedding similarity (model download)")
    s.add_argument("--bert-ner", action="store_true", help="opt in: HuggingFace NER API (network)")
    s.set_defaults(func=cmd_screen)

    r = sub.add_parser("requirements", help="show the structured requirements parsed from a JD")
    jd_options(r)
    r.set_defaults(func=cmd_requirements)

    pa = sub.add_parser("parse", help="show extracted text and work history for resume files")
    pa.add_argument("files", nargs="+")
    pa.add_argument("--today")
    pa.add_argument("--json", action="store_true")
    pa.set_defaults(func=cmd_parse)

    d = sub.add_parser("doctor", help="report optional features available on this machine")
    d.set_defaults(func=cmd_doctor)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:  # never crash on a console that can't print a character
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
