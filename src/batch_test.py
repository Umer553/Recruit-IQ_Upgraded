"""
batch_test.py - command-line entry point (Phase 1 layout).

Usage:
    python batch_test.py --folder path/to/resumes --jd path/to/jd.txt
    python batch_test.py --folder resumes --test          # sample ML Engineer JD

Fully offline by default. Network features are explicit opt-ins:
    --bert-ner    send resume text to the HuggingFace NER API (needs HF_API_TOKEN)
    --llm-domain  send the JD to the Anthropic API for unknown domains (needs ANTHROPIC_API_KEY)
    --semantic    load the MiniLM embedding model (downloads it on first use)
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from matcher import DECISION_NOTICE
from ranker import rank_resumes

SAMPLE_JD = """
We are hiring a Machine Learning Engineer.

Requirements:
- Strong Python programming skills
- PyTorch or TensorFlow experience
- Natural Language Processing (NLP)
- Deep Learning and neural networks
- Model deployment and MLOps
- REST APIs using FastAPI or Flask
- Docker and version control (Git)

Minimum 2+ years of relevant experience required.
"""


def get_job_description(jd_file: str | None) -> str:
    if jd_file:
        return Path(jd_file).read_text(encoding="utf-8").strip()
    print("Paste the job description, then an empty line twice to finish:")
    lines: list[str] = []
    try:
        while True:
            line = input()
            if line == "" and lines and lines[-1] == "":
                break
            lines.append(line)
    except EOFError:
        pass
    return "\n".join(lines).strip()


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="RecruitIQ resume screening (offline by default)")
    p.add_argument("--folder", default="resumes", help="folder of resumes (PDF, DOCX, TXT, images)")
    p.add_argument("--jd", default=None, help="job description .txt file")
    p.add_argument("--out", default="outputs", help="output folder for JSON/CSV")
    p.add_argument("--today", default=None, help="YYYY-MM-DD used for 'Present' (default: today)")
    p.add_argument("--test", action="store_true", help="use the sample ML Engineer JD")
    p.add_argument("--semantic", action="store_true", help="opt in to embedding similarity")
    p.add_argument("--bert-ner", action="store_true", help="opt in to HuggingFace NER (network)")
    p.add_argument("--llm-domain", action="store_true", help="opt in to Anthropic domain fallback (network)")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.bert_ner or args.llm_domain:
        import env_loader  # noqa: F401 - loads API keys from .env for opt-in features

    jd_text = SAMPLE_JD if args.test else get_job_description(args.jd)
    if not jd_text:
        sys.exit("No job description given (use --jd or --test).")
    if not Path(args.folder).is_dir():
        sys.exit(f"Resume folder not found: {args.folder}")

    results, failures = rank_resumes(
        jd_text, args.folder, output_dir=args.out,
        today=date.fromisoformat(args.today) if args.today else None,
        return_failures=True, use_semantic=args.semantic,
        use_bert=args.bert_ner, allow_llm=args.llm_domain,
    )
    for r in results:
        flag = "  [needs review]" if r.needs_review else ""
        print(f"#{r.rank:<3} {r.name:<28} {r.final_score * 100:5.1f}%  {r.decision}{flag}")
    for f in failures:
        print(f"FAILED  {f['file']}: {f['reason']}")
    print(f"\nResults written to {Path(args.out).resolve()}")
    print(DECISION_NOTICE)


if __name__ == "__main__":
    main()
