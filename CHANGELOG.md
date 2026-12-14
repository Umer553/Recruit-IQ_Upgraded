# Changelog

All notable changes to RecruitIQ. Defect numbers refer to the v2 upgrade
brief (code review of `AI_powered_Resume_screening-` at commit `5fc9fa9`).

## [Unreleased] - upgrade/v2

### Project
- New standalone project, separate from the original portfolio repository
  (which keeps its Streamlit dashboard). Baseline imported unchanged from
  `5fc9fa9`; the dashboard and the print-only `test_*.py` scripts were not
  carried over.
- MIT `LICENSE` added (#18).

### Phase 4 - Agent Skill (`skills/recruitiq-resume-screener/`)
- `SKILL.md` (spec frontmatter only; `agentskills validate` passes) with an
  11-step workflow: inputs, parse, blind-mode redaction, requirements the user
  confirms, quoted labels, quote verification, experience, scoring, optional
  fairness check, audit record, report. References: requirements and labels
  schemas, scoring rules, compliance notes (EU AI Act with the Digital Omnibus
  date of 2 December 2027, NYC Local Law 144, Illinois HB 3773, Colorado
  SB 26-189 from 1 January 2027) with a candidate-notice template, and a worked
  example from a real run.
- Seven standalone scripts (Python 3.8+, standard library plus optional
  pdfplumber/pypdf; no network, no environment variables, JSON to stdout):
  `parse_resumes.py` (same text as the library on every fixture and synthetic
  resume; stdlib DOCX reader that also reads text boxes; flags hidden
  white/tiny PDF text and text addressed to AI screeners), `redact.py`,
  `verify_evidence.py`, `experience.py` (same months as the library),
  `score.py`, `fairness_audit.py`, `audit_record.py`.
- `tools/build_skill.py`: injects `tools/skill_shared/` into each script,
  enforces <= 20 KB and stdlib-only imports, runs a local model of Agensi's 8
  security checks (0 fails; 2 justified warnings for `subprocess` and the OCR
  temp folder), validates with skills-ref, builds a deterministic zip. CI runs
  it with `--check`, runs the scripts on Python 3.8 (Windows and Ubuntu), and
  uploads the zip.
- `eval/skill.py` (section 4 of `eval/results.md`): on the held-out synthetic
  set the scripts match the library on 100% of resumes, hide name, email and
  city in blind mode for 100%, accept 100% of genuine quotes (and of genuine
  quotes with a typo) and reject 100% of altered and borrowed quotes. The first
  held-out run rejected 99.8%; the fix was developed on the dev seeds.
- Bugs found and fixed with a failing test first: a fuzzy quote match let a
  substituted word through (`Java` for `Python`, `80` for `18`), then matched
  words out of order (found on dev seed 7); the library's blind mode redacted
  name tokens inside other words ("Ali" in "quality").
- `.gitattributes`: LF line endings for the skill files on every OS (added
  below the existing `* text=auto` rule). `skills-ref` added to the `dev` extra.
- Finding: `skills-ref` 0.1.1 installs the command as `agentskills`, not
  `skills-ref`, and rejects any top-level frontmatter field outside the spec,
  so Agensi listing fields (summary, tags, keywords, use_cases, version) go in
  the listing, not in `SKILL.md`.

### Phase 3 - evaluation harness
- `eval/` (run with `python -m eval.run`; `--write` regenerates
  `eval/results.json`, `eval/results.md` and the README block; `--check`
  verifies the committed numbers reproduce, and runs in CI).
- `eval/synthetic.py`: seeded resumes with known ground truth across 6
  layouts and 8 date formats, including formats never used while building the
  parser. Development seeds 7 and 1013; held-out seed 2029 (600 resumes) is
  reported. Result: total experience within +/-1 month for 100% of
  month-precise resumes, 90.3% overall; year-only dates have a mean error of
  5.4 months by nature; skills precision 79.6%.
- `eval/benchmark.py`: Fit vs No Fit on the public HuggingFace datasets with
  ROC-AUC, bootstrap CI and per-job precision@3, next to TF-IDF, job-ignoring
  and job-only baselines, plus a train/test overlap report. Not run yet: the
  data can't be downloaded from this environment and has no license to bundle.
- `eval/golden/`: 30 synthetic resume-JD pairs (5 jobs, tech and non-tech)
  with a reading packet, labelling guide and blank label sheets;
  `eval/golden.py` fits band thresholds on the labels (leave-one-out
  accuracy reported) and gates scoring changes against a saved baseline.
  `python -m eval.golden import labels.xlsx` copies labels from the
  labelling workbook (a Sheet with the jobs, resumes and dropdowns).
- Bugs found by the synthetic evaluation, each with a regression test: ISO
  `2019-08` dates; a wrapped line such as "leadership." read as a section
  header; jobs at schools/colleges discarded as education; a sentence above
  a date line taken as the job title; a short right-hand column not detected;
  a full-width row split where its word gap met the gutter.
- Bugs found while preparing the golden set, each with a test: company
  descriptions turned into requirements ("logistics company" -> logistics);
  "SAP or another ERP" split into two requirements; "BLS (ACLS preferred)"
  made BLS nice-to-have.
- `[eval]` extra (reportlab, scikit-learn, pyarrow, openpyxl).
- Golden set labelled by Claude at the maintainer's request (recorded in a
  new `labeller` column and stated in `eval/results.md`): 192 requirement
  lines judged with verbatim evidence, overall labels from a fixed rule
  (`derive_overall`). Result: AUC 0.92 strong-vs-rest and 0.81 fit-vs-low;
  current bands agree with 67% of labels (kappa 0.47); fitted thresholds
  reach only 50% leave-one-out, so the 0.60 / 0.42 bands are kept. Failure
  modes: synonyms (strong nurses and HR people scored low), unmodelled
  qualifications and heavy experience weights (adjacent roles scored high).
  Gate baseline saved in `eval/golden/baseline.json`.

### Phase 2 - installable `recruitiq` package
- `pyproject.toml`: package `recruitiq` (Python 3.11-3.13). Core dependencies
  are only `pdfplumber`, `python-docx` and `rapidfuzz`; extras `[ocr]`,
  `[semantic]`, `[ner]`, `[llm]`, `[dev]`. `python-dateutil`, `pymupdf`,
  `pandas`, `numpy`, `torch` and `requests` are no longer required.
- Layout: `parsing/`, `extraction/`, `domains.py`, `requirements.py`,
  `scoring.py`, `semantic.py`, `pipeline.py`, `export.py`, `audit.py`,
  `config.py`, `cli.py` (see `CLAUDE.md`).
- `config.Settings`: every network feature is an explicit flag, off by
  default; importing the package loads no network or ML libraries (tested).
- `requirements.py` (new): JD -> must-have / nice-to-have groups; "X or Y" is
  one requirement either option satisfies; years as a range; human overrides
  (`--must`, `--nice`, `--min-years`) recorded in the output.
- Scoring: must-haves weigh 1.0 and nice-to-haves 0.5 (replaces the v1
  core-skill boost); 3-5 reasons per candidate quote the resume line behind
  each matched skill; unmatched requirements are "not found in the resume".
- `audit.py` (new): run record with SHA-256 of the JD, resumes and outputs,
  requirements as used, weights, thresholds, conventions, versions and
  settings. Contains no names.
- `export.py`: JSON (with notice and summary), CSV, Markdown report; blind
  mode with a separate identity map.
- CLI `recruitiq` with `screen`, `requirements`, `parse`, `doctor`; also
  `python -m recruitiq`. The console never crashes on unencodable characters.
- BERT NER kept as an opt-in research module (`extraction/ner.py`); the
  original validation scripts are ported to `scripts/validate_ner.py`.
- PDFs are opened through our own file handle so it always closes (Windows
  file locking).
- CI: GitHub Actions on `windows-latest` and `ubuntu-latest`, Python
  3.11/3.12/3.13 (ruff, pytest, offline CLI smoke test), plus an Ubuntu job
  with Tesseract and Poppler for the OCR tests.
- README rewritten for Windows/macOS/Linux setup; `CLAUDE.md` updated;
  `requirements.txt` now installs the package.

### Phase 1 - defects reproduced with failing tests, then fixed
Every fix below has a test in `tests/` that failed before the change.

**Parsing**
- #1 PDF columns: pages are no longer split at the midpoint. Words are grouped
  into rows and a page is split only when a real gutter exists (an empty band
  almost no row crosses, with left-aligned text on both sides). Narrow date
  columns ("timeline" layouts) are not split. Single-column, two-column,
  sidebar and timeline fixtures are covered.
- #2 `clean_text` keeps one line per visual line (no paragraph merging, no
  fuzzy de-duplication). Title Case headers now work.
- #3 Tesseract/Poppler are found via `RECRUITIQ_TESSERACT_CMD` /
  `RECRUITIQ_POPPLER_PATH` or PATH; nothing hardcoded. OCR is optional and
  degrades to a clear warning.
- New finding: bullets and `|` separators counted as "noise" sent ordinary
  PDFs to OCR, and without Tesseract the real text was replaced by an empty
  string. Breakage is now judged on unmapped-glyph share, single characters
  and alphanumeric density, and OCR output never replaces a better text layer.
- DOCX: paragraphs and tables are read in document order; merged cells once.
- Plain-text resumes (`.txt`, `.md`) are supported.
- Largest-font text on page 1 is used as a name hint, so a sidebar read first
  doesn't turn "IFRS" into the candidate's name.

**Extraction**
- #4 Skill boundaries work for `C++`, `C#`, `.NET`; single-letter `R` no longer
  matches `R&D` or `Mr.`.
- #5 Vocabulary extended with accounting, healthcare, legal, HR, design,
  marketing and general business skills, plus surface forms (tax -> taxation).
  JD-specific tools (CamelCase names, acronyms, capitalised names after
  "with/in/using") are taken from requirement lines and looked for in resumes.
- #6 One combined date-range regex: each range is matched once (no extra
  January-start duplicate). Month precision, inclusive months, injectable
  `today=`, mid-year convention for year-only dates (flagged), two-digit-year
  pivot. Gaps between jobs are reported.
- #7 Section headers are recognised only on short header-shaped lines; a
  sentence containing "experience" or a bullet mentioning "skills" no longer
  starts or ends a section.
- #8 Job blocks are anchored on dated lines (no job-title whitelist), roles are
  read from the job header only, every range in a block counts, and the role
  taxonomy covers accountant, doctor, nurse, lawyer, HR and designer roles.
- Regex name fallback limited to the first five lines (it was picking
  employers such as "Meridian Supply Co" as the candidate's name).

**Scoring**
- #8 Domains without a role taxonomy (general, LLM-created) report role
  experience as not applicable and its weight is redistributed, so a perfect
  candidate can reach 1.0.
- #9 One `experience_score` (in `experience_extractor`), monotonic, exactly
  1.0 at the requirement.
- #10 JD years parsed as a range ("3-5 years" -> min 3, max 5); mentions
  without experience context ("founded 25 years ago") are ignored.
- #11 Semantic similarity reads the whole resume in overlapping chunks
  instead of the first 1,500 characters. It is now opt-in (`use_semantic`),
  because it needs the model download. Calibrating its raw cosine range is
  deferred to the evaluation phase.
- #12 Domain detection uses whole-word matches, job titles weigh more than
  topic words, and a clear lead is required; "ca", "bar", "school" etc. no
  longer mislabel JDs. Marketing and nurse JDs now fall back to `general`.
- #14 Decisions are neutral bands (Strong / Partial / Low match - review
  manually) with a human-decision notice; the summary counts each band.
  Thresholds 0.60 / 0.42 are provisional until measured.
- #15 Implied skills are added to the candidate side only and reported
  separately as `implied_skills`. Implications trimmed to near-certain ones.
- #16 No pickle cache and no directory created at import; embeddings are
  cached in memory, and the semantic layer is optional.

**Pipeline and network**
- #13 Fixed the undefined `pdf_path`; a resume without an extractable name is
  kept (file name as label, flagged for review). Unreadable files are returned
  and exported as `failures_*.json` instead of disappearing.
- #17 Offline by default. HuggingFace NER (`use_bert=True`) and the Anthropic
  domain fallback (`allow_llm=True`) are explicit opt-ins; API keys are read
  only at call time; non-200 responses fall back cleanly. `requests` and
  `python-dotenv` are optional.
- #18 pytest suite with synthetic, generated fixtures and a network guard;
  hardcoded `C:\` paths removed from `__main__` blocks.
