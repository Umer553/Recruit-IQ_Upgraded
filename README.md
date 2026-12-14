# RecruitIQ

Offline, auditable resume screening. RecruitIQ reads resumes (PDF in single-column, two-column and sidebar layouts, DOCX, plain text, and scanned files with optional OCR), works out dated work history with explicit arithmetic, matches each candidate against the requirements in a job description, and ranks them with reasons that quote the resume.

It runs on Windows, macOS and Linux, needs no API keys, and makes no network calls unless you turn a feature on.

> **Decision support only.** Scores reflect the stated requirements and the text extracted from each resume. A human reviewer makes every hiring decision.

**Status:** v2 in development (`2.0.0.dev0`). The defects found in the v1 review are fixed and covered by tests. Extraction accuracy is measured on synthetic resumes with known ground truth, and ranking quality on a 30-pair golden set (AI-labelled for now; human review pending). The public benchmark is prepared but not yet run, and decision-band thresholds stay provisional. RecruitIQ also ships as an [Agent Skill](#agent-skill) for Claude Code and other agents.

---

## What it does

| Step | What happens |
|---|---|
| Parse | PDF text is read word by word; columns are split only where a real gutter exists, so right-aligned dates stay on the job's line. DOCX tables are read in order. Scanned pages fall back to OCR if installed. |
| Requirements | The JD becomes must-have and nice-to-have requirements. "PyTorch or TensorFlow" is one requirement that either satisfies. "3-5 years of experience" becomes a range. You can override any of it. |
| Experience | Every date range is matched once, overlapping jobs are merged, months are counted inclusively, and gaps are reported. Conventions are documented and recorded in the audit file. |
| Score | Must-haves weigh twice as much as nice-to-haves; experience is scored against the JD's minimum years. Weights of components that don't apply are redistributed. |
| Explain | 3-5 reasons per candidate, quoting the resume line behind each matched skill. Unmatched requirements are reported as "not found in the resume", never as a skill the person lacks. |
| Record | Every run writes an audit record: SHA-256 hashes of the JD, each resume and each output; requirements as used; weights; versions; settings. No names. |

---

## Measured accuracy

<!-- eval:start -->
| What | Result |
|---|---|
| Total experience within ±1 month, month-precise dates | 100.0% |
| Total experience within ±1 month, all formats incl. year-only | 90.3% |
| Year-only dates ("2019 - 2021"), mean error | 5.4 months |
| Jobs recovered (count correct) | 100.0% |
| Skills precision / recall | 79.6% / 100.0% |
| Candidate name extracted | 100.0% |
| Skill scripts: genuine quotes accepted / altered or borrowed rejected | 100.0% / 100.0% |
| Skill blind mode: name, email and city hidden | 100.0% |
| Public benchmark (Fit vs No Fit) | **not run yet** (data must be downloaded locally; see `eval/benchmark.py`) |
| Golden set (30 labelled pairs) | 30 pairs: AUC fit-vs-low 0.810, band agreement 66.7% (**AI-labelled; human review pending**) |

Synthetic results: 600 generated resumes (seed 2029, held out) across 6 layouts and 8 date formats. They are an **upper bound**: the generator and parser share an author, and real resumes are messier. Full tables and caveats: [`eval/results.md`](eval/results.md).
<!-- eval:end -->

Reproduce with `pip install -e ".[eval]"` and `python -m eval.run --check`.

---

## Install

Requires Python 3.11, 3.12 or 3.13.

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

The core install is small: `pdfplumber`, `python-docx`, `rapidfuzz`.

### Optional extras

| Extra | Adds | Network at run time? |
|---|---|---|
| `pip install -e ".[ocr]"` | OCR for scanned PDFs and images | No |
| `pip install -e ".[semantic]"` | Embedding similarity (sentence-transformers) | Downloads a model the first time you use `--semantic` |
| `pip install -e ".[ner]"` | spaCy names (local) and the BERT NER research layer | Only with `--bert-ner` |
| `pip install -e ".[llm]"` | Anthropic API fallback for unknown job domains | Only with `--llm-domain` |
| `pip install -e ".[dev]"` | pytest, reportlab, ruff | No |
| `pip install -e ".[eval]"` | Evaluation harness (reportlab, scikit-learn, pyarrow) | No |

### OCR tools (only for scanned resumes)

OCR needs the Tesseract and Poppler programs as well as the `[ocr]` extra. RecruitIQ finds them on your `PATH`, or through these environment variables:

| Variable | Points to |
|---|---|
| `RECRUITIQ_TESSERACT_CMD` | the `tesseract` executable |
| `RECRUITIQ_POPPLER_PATH` | the folder containing `pdftoppm` |

- **Windows:** install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) and [Poppler for Windows](https://github.com/oschwartz10612/poppler-windows/releases/), then either add both `bin` folders to `PATH` or set the variables, for example `$env:RECRUITIQ_TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"`.
- **macOS:** `brew install tesseract poppler`
- **Debian / Ubuntu:** `sudo apt install tesseract-ocr poppler-utils`

Run `recruitiq doctor` to see what was found.

---

## Use it

```bash
recruitiq screen --jd jd.txt --resumes ./resumes --out ./results
```

Output with the synthetic test fixtures and an accountant JD:

```
Job: Accountant | domain: accountant | must-have: 10 | nice-to-have: 0 | years: 3+
#1   Sara Malik                    92.0%  Strong match on stated requirements  must 8/10
#2   Ayesha Khan                   41.3%  Low match - review manually          must 2/10
#3   no_name_resume                41.3%  Low match - review manually          must 2/10  [review]
#4   Daniel Okafor                 37.3%  Low match - review manually          must 1/10
#5   Bilal Ahmed                   33.3%  Low match - review manually          must 0/10

Wrote results_<time>.json, results_<time>.csv and audit_<time>.json to ./results
Decision support only: ...
```

`[review]` marks a resume that needs a human look (here: no name could be found).

Useful options:

| Option | Effect |
|---|---|
| `--format json,csv,md` | Also write a Markdown report |
| `--blind` | Replace names, contact details and file names with candidate IDs (an identity map is written separately) |
| `--must "sql,excel"` / `--nice "tableau"` | Correct which skills are required |
| `--min-years 4` | Override the minimum years of experience |
| `--today 2026-12-15` | Fix the date used for "Present" (reproducible runs) |
| `--semantic`, `--bert-ner`, `--llm-domain` | Opt-in features (see the table above) |

Check how a JD was understood before screening:

```bash
recruitiq requirements --jd jd.txt
recruitiq parse resume.pdf          # extracted text and dated work history
```

### From Python

```python
from datetime import date
from recruitiq import Settings, screen
from recruitiq.export import write_outputs
from recruitiq.audit import write_audit_record

run = screen(open("jd.txt", encoding="utf-8").read(), "resumes/", Settings(today=date.today()))
for r in run.results:
    print(r.rank, r.name, r.final_score, r.decision, r.reasons)

outputs = write_outputs(run, "results/", ["json", "csv", "md"])
write_audit_record(run, "results/", outputs)
```

---

## How scoring works

| Component | Meaning |
|---|---|
| Skills | Weighted share of requirements met. Must-have 1.0, nice-to-have 0.5. Match quality: exact 1.0, fuzzy 0.9, implied (e.g. pandas implies Python) 0.75. |
| Total experience | Months of dated work history vs the JD's minimum years. `ratio^1.5` below the requirement, exactly 1.0 at or above it. |
| Role experience | Months in job titles matching the detected domain (e.g. accountant roles for an accountant JD). Not applicable for domains without a role list. |
| Semantic (opt-in) | Similarity between the whole resume (chunked) and the JD. Uncalibrated. |

Component weights come from the detected domain (`src/recruitiq/domains.py`). Bands are **Strong match on stated requirements** (≥ 0.60), **Partial match** (≥ 0.42) and **Low match - review manually**. These thresholds are carried over from v1 and are provisional.

Experience conventions: months count the start and end month; "Present" is the run date (or `--today`); a year-only date uses a mid-year convention ("2017-2019" = 24 months) and is flagged; employment gaps are reported but never scored.

---

## Privacy and network access

By default RecruitIQ reads only the files you give it and writes only to `--out`. It reads no environment variables except the optional OCR tool paths. Three features are opt-in and say so when enabled:

- `--bert-ner` sends resume text to the HuggingFace Inference API (reads `HF_API_TOKEN`).
- `--llm-domain` sends the job description to the Anthropic API (reads `ANTHROPIC_API_KEY`).
- `--semantic` downloads a model from the HuggingFace Hub the first time.

Resumes are personal data. Don't commit real ones; the test fixtures are synthetic and generated at test time.

### Research component: BERT NER (opt-in)

The original RecruitIQ introduced a 4-window cascade over `dslim/bert-base-NER` that extracts the candidate's name (PER), employers (ORG) and location (LOC) in one pass and picks the right person by matching name candidates against the email, LinkedIn slug and file name. spaCy's small model misses many non-Western names; BERT's wider context and merging of split PER tokens ("Gail L" + "Lugo") address that. It lives in `src/recruitiq/extraction/ner.py` and runs only with `--bert-ner`. `scripts/validate_ner.py` compares it with the offline layers on your own files.

---

## Agent Skill

`skills/recruitiq-resume-screener/` packages the screening workflow as an [Agent Skill](https://agentskills.io): a `SKILL.md` that an agent (Claude Code or another skills-compatible agent) follows, plus seven standalone Python scripts. The agent does the judgement; the scripts do everything that must be exact or checkable.

| Step | Who | What |
|---|---|---|
| Parse | `parse_resumes.py` | Same layout-aware PDF reading as the library (pdfplumber, else pypdf, else `pdftotext`), DOCX with the standard library (tables, merged cells, text boxes), OCR only if Tesseract is installed. Never truncates. Flags hidden white/tiny text and text addressed to AI screeners. |
| Blind mode (default) | `redact.py` | Hides names, emails, phones, links, header locations and personal-detail lines (date of birth, gender, nationality, religion, ID numbers...). The ID-to-identity map is printed separately. |
| Requirements | agent + user | The agent drafts must-haves, nice-to-haves, a years range and deal-breakers; the user confirms them before anything is scored. |
| Labels | agent | Met / partial / not found per requirement, each met or partial with an exact quote. |
| Verify | `verify_evidence.py` | Every quote is checked against the resume text (normalised exact match, else a >= 90% match containing all the quote's words in order). Unsupported quotes, or quotes found only in hidden text, become "not found in the resume". |
| Experience | `experience.py` | Same date arithmetic as the library; the agent picks which jobs are relevant, the script counts the months. Gaps are not computed. |
| Score | `score.py` | Must-haves 80%, nice-to-haves 20%; strong / partial / low bands; deal-breakers cap the result; experience above the maximum is never penalised. JSON, CSV or Markdown. |
| Fairness (optional) | `fairness_audit.py` | Four-fifths rule and Fisher exact test on self-reported groups the user supplies. Not a NYC LL144 bias audit. |
| Audit | `audit_record.py` | Hashes of every input and output, requirements, rules, versions, settings, timestamp; no names or file names. |

The scripts need only Python 3.8+ (pdfplumber or pypdf is optional for PDFs), read only the files passed to them, print JSON to stdout, make no network calls and read no environment variables. Each is a single self-contained file under 20 KB; shared helpers live in `tools/skill_shared/` and are copied into each script by `tools/build_skill.py`, which also runs a local version of Agensi's 8-check security scan, validates the skill against the Agent Skills spec with `skills-ref`, and builds `dist/recruitiq-resume-screener.zip`.

Install it in Claude Code by copying the folder into `.claude/skills/` (project) or `~/.claude/skills/` (personal), then ask Claude to screen a folder of resumes against a job description. Measured accuracy of the scripts is in section 4 of [`eval/results.md`](eval/results.md); the agent's own labelling is not measured yet (that needs an independent human labeller).

---

## Limitations

- Accuracy is measured on synthetic resumes only so far; real-world accuracy will be lower (see Measured accuracy).
- Matching is lexical. On the golden set it under-scores strong candidates who use other words ("Basic Life Support",
  "talent acquisition", "Workday") and over-scores adjacent roles with long experience (an audit associate or a
  recruiter applying for an accountant or HR generalist job), because experience weighs heavily and qualifications
  such as "ACCA qualified" or "RN registration" are not modelled. In the agent skill the agent judges synonyms and
  qualifications instead, with every verdict tied to a verified quote, but that judgement is not measured yet.
- Skills mentioned only in company names, degree titles or job titles count as found (e.g. "Excel Logistics" -> Excel).
- Skill extraction is vocabulary- and pattern-based. Uncommon tools are picked up from the JD's requirement lines, but synonyms that share no words ("bookkeeping" vs "ledger maintenance") are only matched with `--semantic`.
- Experience comes only from dated entries. Undated roles are not counted.
- Column detection handles two columns per page; three-column layouts are read as two.
- Image-only resumes need OCR; OCR quality depends on the scan.
- The tool does not infer age, gender, ethnicity or any protected characteristic, and does not look at photos.

---

## Develop

```bash
pip install -e ".[dev]"
python -m pytest -q
ruff check src tests scripts eval skills tools
python tools/build_skill.py          # sync shared code, scan, validate, build the skill zip
python tools/skill_smoke.py          # run every skill script alone (works on Python 3.8)
```

CI runs on Windows and Ubuntu with Python 3.11-3.13, the skill scripts on Python 3.8 (Windows and Ubuntu), an Ubuntu job with Tesseract and Poppler for the OCR tests, a job that checks the published evaluation numbers reproduce, and a job that builds the skill zip. See `CHANGELOG.md` for what changed from v1.

---

## Credits and license

Created by **Umer Aftab**. RecruitIQ began as [AI_powered_Resume_screening-](https://github.com/Umer553/AI_powered_Resume_screening-), which keeps the original Streamlit dashboard. MIT licensed; see `LICENSE`.
