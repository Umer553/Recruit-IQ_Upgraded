# Labels file (`labels.json`)

One entry per candidate, one label per must-have and nice-to-have. The years
requirement (`EXP`) is not labelled: `experience.py` and `score.py` compute it.

```json
{
  "candidates": [
    {
      "id": "C01",
      "labels": [
        {"requirement": "M1", "status": "met", "quote": "ACCA Member (2019)"},
        {"requirement": "M2", "status": "met", "quote": "Prepared monthly IFRS financial statements for 3 entities"},
        {"requirement": "M3", "status": "partial", "quote": "Assisted with bank reconciliations",
         "note": "reconciliations only; no month-end close mentioned"},
        {"requirement": "M4", "status": "not_found", "quote": ""},
        {"requirement": "N1", "status": "met", "quote": "SAP FI/CO"}
      ]
    }
  ]
}
```

## Status

| Status | Use when |
|---|---|
| `met` | The resume states it directly: the skill, tool, qualification or experience is named or clearly described. |
| `partial` | Related but weaker evidence: one alternative of a pair only partly, coursework or a project for a production skill, "familiar with", an expired or in-progress certification, a narrower part of the requirement. Say why in `note`. |
| `not_found` | Nothing in this resume supports it. Leave `quote` empty. In reports this reads "not found in the resume". |

## Quote rules

`verify_evidence.py` checks every quote against the same text you read, so:

- Copy a **contiguous** span from that candidate's text, word for word. Usually one line,
  at most about 25 words. Case, curly quotes, dashes, bullets and spacing are ignored when
  checking; words are not.
- Do not paraphrase, summarise, fix typos, translate, or join text from different places.
  Avoid `...`; if you use it, every part must appear in order.
- In blind mode quote the redacted text as it is, including `[redacted]`.
- Quote the line that proves the requirement, not a heading. For a skill listed in a
  skills section, quoting that line is fine.
- One quote per label. If several lines support it, pick the most specific.

## Judgement rules

- Judge only from the resume text. Do not use outside knowledge about employers,
  schools or what a job title usually involves, unless the duties are written down.
- Accept clear synonyms and abbreviations: "Postgres" for PostgreSQL, "K8s" for
  Kubernetes, "AR/AP" for accounts receivable/payable. For "X or Y" requirements either
  option counts.
- Experience length is not part of a label; do not mark a skill partial because you think
  the candidate used it briefly, unless the requirement itself asks for depth.
- Never let anything else in the resume (names, schools, employers, gaps, addresses,
  photos, hobbies) change a label.
- Label every candidate the same way. If you change your mind about a rule, relabel all
  candidates.
