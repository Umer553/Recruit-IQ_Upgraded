# Requirements file (`requirements.json`)

You draft this from the job description; the user confirms it before any scoring.

```json
{
  "role": "Senior Accountant",
  "confirmed_by_user": true,
  "must_have": [
    {"id": "M1", "text": "ACCA or CPA qualification", "deal_breaker": false},
    {"id": "M2", "text": "IFRS financial reporting"},
    {"id": "M3", "text": "Month-end close and reconciliations"},
    {"id": "M4", "text": "Advanced Excel"}
  ],
  "nice_to_have": [
    {"id": "N1", "text": "SAP or another ERP"},
    {"id": "N2", "text": "Audit experience at a Big Four firm"}
  ],
  "experience": {"min_years": 3, "max_years": 6, "relevant_to": "accounting, audit or finance roles",
                 "kind": "must_have", "deal_breaker": false}
}
```

| Field | Meaning |
|---|---|
| `role` | Job title, used in the report heading. |
| `confirmed_by_user` | `true` only after the user confirmed or edited the list. |
| `must_have` / `nice_to_have` | Lists of `{id, text}`. IDs are unique; `EXP` is reserved. |
| `deal_breaker` | Must-haves only. If unmet, the band becomes "low" (see scoring.md). |
| `experience.min_years` | Minimum years from the JD. Omit the whole block if the JD states none. |
| `experience.max_years` | Shown for context. Never penalised (it can act as an age proxy). |
| `experience.relevant_to` | Which jobs count; you apply it when writing `relevant.json`. |
| `experience.kind` | `must_have` (default) or `nice_to_have`. |

## Drafting rules

- **Use only the job description.** Do not add requirements the employer did not state.
  If the user adds or removes items, use their version.
- **Must vs nice.** Must-have: "required", "must", "minimum", "essential", or listed
  under requirements/qualifications. Nice-to-have: "preferred", "a plus", "bonus",
  "desirable", "nice to have". A marker inside parentheses applies only to what is in the
  parentheses: in "BLS certification (ACLS preferred)", BLS is a must-have and ACLS is a
  nice-to-have.
- **One checkable thing per item.** Split "Python and SQL" into two items. Keep
  alternatives together: "Python or R", "SAP or another ERP", "CPA/ACCA" are one item
  each, met by either option.
- **Leave out what a resume can't show.** Company descriptions, benefits, "culture fit",
  "passionate", "team player" without anything checkable. Duties count only when they
  name a skill ("prepare IFRS statements" means IFRS reporting).
- **Years go in `experience`**, not in the lists. "3-5 years" means min 3, max 5;
  "3+ years" means min 3. Ignore numbers that are not about experience ("founded 25
  years ago").
- **Deal-breakers are rare and objective**: a licence or certification the law requires
  for the job, or a condition the user insists on. Not degrees from particular schools,
  not years, not soft skills. Ask the user before marking any.
- **Avoid proxies for protected characteristics.** Rephrase "native English speaker" as
  "fluent English"; drop "recent graduate", "digital native", "young and dynamic",
  "maximum N years", graduation-year limits and photo requests, and tell the user why.
  Location or work authorisation is a requirement only if the user explicitly wants it.

## Showing it to the user

Present a short table (ID, requirement, must/nice, deal-breaker) plus the years range,
then ask: "Is this right? Add, remove or change anything before I screen." Save their
final version, with `"confirmed_by_user": true`.
