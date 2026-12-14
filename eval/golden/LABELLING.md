# Labelling guide: golden set

30 resume-job pairs: 5 jobs (ML engineer, data analyst, accountant, registered
nurse, HR generalist) with 6 resumes each. All people and employers are
invented. Read the jobs and resumes in `PACKET.md` (or `jobs/` and `resumes/`).

**Label before looking at any RecruitIQ score.** The point is an independent
human judgement; seeing the score first anchors it.

## 1. Overall fit (required): `labels.csv`

Fill two columns per pair, judging only what the resume says against what the
job asks for, as a careful recruiter doing a first screen would.

| Column | Values | Meaning |
|---|---|---|
| `overall` | `strong` | Meets essentially all must-haves; you'd move them forward without hesitation. |
| | `partial` | Meets some must-haves or is close (adjacent role, slightly short on years, synonyms you'd accept). Worth a closer look. |
| | `low` | Misses most must-haves or is a different field. |
| `interview` | `yes` / `no` | Would you put them on the phone-screen list for this job? |
| `notes` | free text | Optional: what drove the call, especially for hard cases. |
| `labeller` | who labelled | Your name, or `human`. Labels made by an AI model say so here and in `eval/results.md`. |

Rules:
- Count a skill as present if the resume clearly shows it, even in other words
  ("International Financial Reporting Standards" = IFRS, "Basic Life Support" =
  BLS). That's exactly where the tool may disagree with you, and that's useful.
- Don't reward length, polish, school names or employer prestige.
- Ignore name, location, gender, age signals and employment gaps.
- Unsure between two levels? Pick the lower one and say why in `notes`.

## 2. Requirement lines (optional, valuable): `requirement_labels.csv`

One row per requirement bullet of the job, per pair (192 rows). Set `label` to:

- `met`: the resume clearly shows it; paste the exact supporting text into `evidence`.
- `partial`: some of it (e.g. "PyTorch or TensorFlow" met but "Strong Python" unclear).
- `not_found`: the resume doesn't show it.

These rows will test the agent skill's requirement-by-requirement judgements
(Phase 4) as well as the library's skill matching.

## Time

About 1-1.5 hours for the overall labels; another 1-2 hours for the
requirement lines. Partial labelling is fine: unlabelled rows are skipped.

When done, save the CSVs (UTF-8) and run `python -m eval.run --write`, or send
them back and the numbers, thresholds and baseline will be computed for you.
