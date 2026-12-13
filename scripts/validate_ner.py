"""
Research script: compare name / employer / location extraction with and
without the BERT NER layer (ported from the original test_ner_bert_layer.py
and test_ner_multientity.py, which used hardcoded local paths).

    python scripts/validate_ner.py path/to/resume1.pdf path/to/resume2.docx
    python scripts/validate_ner.py --bert resumes/*.pdf     # opt in: sends text to HuggingFace

--bert sends each resume's text to the HuggingFace Inference API and needs
HF_API_TOKEN (and `pip install -e ".[ner]"`). Without --bert nothing leaves
the machine.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from recruitiq.extraction.contact import extract_contact_info
from recruitiq.parsing import extract_text


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="+")
    p.add_argument("--bert", action="store_true", help="opt in to the HuggingFace NER API (network)")
    args = p.parse_args(argv)

    if args.bert:
        from recruitiq.extraction.ner import hf_token

        if not hf_token():
            print("HF_API_TOKEN is not set; the BERT layer will be skipped.", file=sys.stderr)

    for path in args.files:
        parsed = extract_text(path)
        offline = extract_contact_info(parsed.text, Path(path).name, parsed.title_lines)
        print(f"\n--- {Path(path).name} ({parsed.extraction_method}, layouts {parsed.layouts})")
        src = f"{offline['name_source']} @ {offline['name_confidence']}"
        print(f"  offline : {offline['name']!s:<28} [{src}]")
        if args.bert:
            bert = extract_contact_info(parsed.text, Path(path).name, parsed.title_lines, use_bert=True)
            print(f"  bert    : {bert['name']!s:<28} [{bert['name_source']} @ {bert['name_confidence']}]")
            print(f"  ORG     : {bert['companies'] or '(none)'}")
            print(f"  LOC     : {bert['location'] or '(none)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
