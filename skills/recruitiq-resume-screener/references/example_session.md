# Example session (synthetic resumes)

A shortened run: five synthetic resumes screened for an Accountant role in blind mode.
Outputs are abridged from a real run of the scripts.

## Requirements shown to the user

Job description: "Accountant with 3-5 years of experience. Requirements: IFRS and GAAP
financial reporting; QuickBooks and SAP; payroll, audit and tax; strong communication
skills and advanced Excel."

| ID | Requirement | Type |
|---|---|---|
| M1 | IFRS financial reporting | must-have |
| M2 | GAAP financial reporting | must-have |
| M3 | QuickBooks | must-have |
| M4 | SAP | must-have |
| M5 | Payroll | must-have |
| M6 | Audit | must-have |
| M7 | Tax | must-have |
| M8 | Advanced Excel | must-have |
| EXP | 3-5 years of accounting, audit or finance experience | must-have |

Note to the user: "I left out 'strong communication skills' because a resume can't show
how strong someone's communication is. Add it back if you want it checked."

## One candidate's labels (blind text)

```json
{"id": "C03", "labels": [
  {"requirement": "M1", "status": "met", "quote": "Prepared IFRS financial statements and led the year-end audit"},
  {"requirement": "M3", "status": "met", "quote": "reconciled ledgers in QuickBooks for small businesses."},
  {"requirement": "M8", "status": "partial", "quote": "Excel", "note": "Excel listed; no evidence of advanced use"}
]}
```

`verify_evidence.py` summary: 10 quotes checked, 10 exact, 0 fuzzy, 0 downgraded.

`relevant.json`: `{"C01": [], "C02": [], "C03": [1, 2], "C04": [], "C05": []}`; C03's two
accounting jobs give 10.0 years of relevant experience. That is above the 5-year maximum,
which is never penalised.

## Report in chat

> Decision support only: results reflect the stated requirements and the text in each
> resume. A human reviewer makes every hiring decision.

| Rank | Candidate | Band | Score | Must-haves | Experience | Top reason |
|---|---|---|---|---|---|---|
| 1 | C03 | Strong match on stated requirements | 94.4 | 8 of 9 (1 partly) | 10.0 y | Evidence for "IFRS financial reporting": "Prepared IFRS financial statements and led the year-end audit" |
| 2 | C01 | Low match - review manually | 5.6 | 0 of 9 (1 partly) | 0.0 y | Must-haves not found in the resume: IFRS financial reporting; GAAP financial reporting; QuickBooks; and 4 more |
| 3 | C04 | Low match - review manually | 5.6 | 0 of 9 (1 partly) | 0.0 y | (tied with C01) |
| 4 | C02 | Low match - review manually | 0.0 | 0 of 9 | 0.0 y | (tied with C05) |
| 5 | C05 | Low match - review manually | 0.0 | 0 of 9 | 0.0 y | |

Warnings: C01 has no name in the file, so no name was redacted (only its contact details
were); C01 uses year-only dates for one job; ties C01/C04 and C02/C05 have no meaningful
order.

Files: `screening/results.csv`, `results.md`, `results.json`, `audit_record.json`.
`screening/identity_map.json` and `parsed.json` contain personal data; keep, share and
delete them under your own data policy.
