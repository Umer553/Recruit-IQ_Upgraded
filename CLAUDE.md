# CLAUDE.md

Guidance for Claude Code (and other agents) working in this repository.

## Project

RecruitIQ v2: an installable, offline-by-default resume screening library and
CLI (`recruitiq`). Separate from the original portfolio repo
(`Umer553/AI_powered_Resume_screening-`), which keeps the Streamlit dashboard.

## Commands

```bash
pip install -e ".[dev]"            # core + tests/lint (add ,ocr for OCR tests)
python -m pytest -q                # full suite (network is blocked in tests)
ruff check src tests scripts
recruitiq screen --jd jd.txt --resumes ./resumes --out ./results --today 2026-12-15
recruitiq requirements --jd jd.txt
recruitiq parse resume.pdf
recruitiq doctor
python -m eval.run                 # evaluation (needs ".[eval]"); --write to publish, --check to verify
python -m eval.golden build        # rebuild the golden kit (never overwrites labels)
python tools/build_skill.py        # Agent Skill: sync shared code, scan, validate, zip (--check in CI)
python tools/skill_smoke.py        # run each skill script alone; works on Python 3.8
```

## Layout

```
src/recruitiq/
  config.py        Settings (all network features default off); OCR tool discovery via env/PATH
  parsing/         pdf.py (gutter-based column detection), word.py (DOCX in body order),
                   image.py (optional OCR), text.py (line-preserving cleaning, quality score)
  extraction/      sections.py (header-line detection), experience.py (date ranges, months,
                   gaps, roles), skills.py (vocabulary, JD terms, matching, evidence lines),
                   contact.py (offline names/contact), ner.py (opt-in BERT research layer)
  domains.py       domain configs + whole-word detection; opt-in Anthropic fallback
  requirements.py  JD -> must/nice requirement groups, years range, overrides
  scoring.py       experience_score, weighted score, bands, reasons
  semantic.py      optional embeddings (model download; opt-in)
  pipeline.py      screen() -> ScreeningRun; nothing is dropped silently
  export.py        JSON / CSV / Markdown, blind mode + identity map
  audit.py         run record (hashes, requirements, weights, versions, settings)
  cli.py
skills/recruitiq-resume-screener/   the Agent Skill: SKILL.md, references/, scripts/ (7 standalone
                   scripts, stdlib + optional pdfplumber/pypdf, Python 3.8+), LICENSE.txt (synced)
tools/             build_skill.py (sync/scan/validate/zip), skill_shared/ (code injected into the
                   scripts between "# --- BEGIN shared: X ---" markers), skill_smoke.py
tests/             pytest; fixtures generated at test time (tests/fixtures/builders.py)
scripts/validate_ner.py   opt-in research comparison of name extraction layers
eval/              synthetic.py (ground-truth generator), extraction.py, benchmark.py (public
                   data, local only), golden.py + golden/ (hand labels), skill.py (skill
                   scripts), run.py, results.md
```

## Rules

- Offline by default. Anything that touches the network must be an explicit
  flag on `Settings` / the CLI and must read API keys only at call time.
- Write a failing test before fixing a bug. Freeze dates with `today=`.
- Cross-platform: `pathlib`, `encoding="utf-8"` on every text read/write, no
  shell commands, no hardcoded paths. CI runs Windows and Ubuntu.
- Never commit real resumes. Fixtures must be synthetic.
- Report unmatched requirements as "not found in the resume". Don't infer
  protected characteristics; don't score employment gaps.
- Decision bands are provisional until the golden-set labels set them.
- Evaluation hygiene: debug on synthetic seeds 7 and 1013 only; seed 2029 is
  the held-out set for reporting. Never tune thresholds on the public
  benchmark. Regenerate published numbers with `python -m eval.run --write`
  and never edit `eval/results.*` or the README eval block by hand.
- Skill scripts: never import `recruitiq` or each other; edit shared code in
  `tools/skill_shared/` and run `python tools/build_skill.py`, never inside the
  BEGIN/END shared blocks. No network, no environment variables, no file writes
  (print JSON to stdout), Python 3.8 syntax, <= 20 KB each. Keep the skill text
  free of phrases the prompt-injection scan rejects. SKILL.md frontmatter takes
  only spec fields (the validator rejects Agensi's summary/tags/keywords/etc.).
- Keep `CHANGELOG.md` current.
