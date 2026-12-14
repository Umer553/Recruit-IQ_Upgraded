# Compliance notes

Not legal advice. Laws on AI in hiring change often; the user should check the current
rules where they hire and talk to counsel. Never tell the user this skill makes them
compliant with any law.

## How this skill is designed

- A person reviews every result and makes every decision; the output is labelled
  decision support.
- Blind mode by default; no inference of protected characteristics; no photo analysis;
  gaps, age signals and over-experience are not scored.
- Every met or partial verdict has a verified quote; anything else is reported as "not
  found in the resume".
- An audit record stores file hashes, the confirmed requirements, scoring rules, the
  skill version, settings and a timestamp, without candidate names.
- Everything runs on the user's machine; nothing is sent anywhere by the scripts.

## EU: AI Act (Regulation (EU) 2024/1689)

- AI used to recruit or select people, including filtering applications and evaluating
  candidates, is listed as high-risk in Annex III (employment).
- The Digital Omnibus on AI, adopted in 2026, moved the start of the Annex III high-risk
  obligations from 2 August 2026 to **2 December 2027**.
- Employers using such a system (deployers) will need, among other things, trained human
  oversight, use according to the instructions, monitoring, log keeping, and informing
  the people affected. AI literacy duties (Article 4) already apply.
- The GDPR applies now: a lawful basis, transparency to candidates, data minimisation and
  retention limits, and Article 22 limits on decisions based solely on automated
  processing. A data protection impact assessment is often expected.
- This skill is not a certified or conformity-assessed system. Do not claim AI Act
  compliance.

## New York City: Local Law 144 (automated employment decision tools)

- Applies when an automated tool substantially assists or replaces discretionary
  hiring or promotion decisions for jobs in New York City.
- Requires an **independent** bias audit within one year before use, a public summary of
  the results, and notice to candidates (at least 10 business days before use) that
  explains the qualifications and characteristics the tool assesses and how to request an
  alternative process or accommodation.
- `fairness_audit.py` is **not** a Local Law 144 bias audit. It is an internal four-fifths
  rule check on groups the user supplies.

## Illinois: HB 3773 (Illinois Human Rights Act, 775 ILCS 5/2-102(L))

- In force since 1 January 2026.
- Prohibits employers from using AI in recruitment, hiring, promotion and other
  employment decisions in a way that has a discriminatory effect on protected classes,
  and from using zip codes as a proxy for them.
- Requires notice to applicants and employees when AI is used for these decisions; the
  Illinois Department of Human Rights sets the details by rule.

## Colorado: SB 26-189 (automated decision-making technology)

- Signed 14 May 2026; replaces the 2024 Colorado AI Act; takes effect **1 January 2027**.
- Covers technology that materially influences consequential decisions, including
  employment, for Colorado applicants and employees.
- Duties for employers include notice and disclosure (including after adverse decisions),
  recordkeeping, and a route to human review or reconsideration. Enforced by the
  Colorado Attorney General.

## Other places

California regulations under the Fair Employment and Housing Act cover automated
decision systems and record keeping, and other states and countries have rules of their
own. Tell the user to check the jurisdictions where candidates live and where the job is.

## Fairness check (`fairness_audit.py`)

- Use only self-reported groups the user supplies. Never infer anyone's group.
- Selection rate per group, impact ratio against the highest-rate group, and a Fisher
  exact p-value. Ratios below 0.8 are flagged (the "four-fifths rule").
- With small groups (under 5) ratios swing widely; say so. A flag is a reason to look
  closer at the requirements and labels, not proof of discrimination, and no flag is not
  proof of fairness.

## Candidate notice template

Adapt this to each jurisdiction and have it reviewed before use.

> **How we review applications for [ROLE]**
>
> We use software to help us review applications. It compares the text of your resume
> with the requirements in the job posting ([LIST THE MAIN REQUIREMENTS OR LINK TO THE
> POSTING]) and shows our reviewers the lines of your resume that match each
> requirement. It does not make hiring decisions: a member of our team reviews every
> application and makes every decision.
>
> The software does not use or try to work out your age, sex, gender, race, ethnicity,
> nationality, religion, disability or other protected characteristics, and it does not
> look at photos. [IF BLIND MODE IS USED: Reviewers first see applications without names
> or contact details.]
>
> Your resume is processed on our own systems and kept for [RETENTION PERIOD], then
> deleted. To ask for a review without the software, for an accommodation, or for more
> information about the data we use, contact [CONTACT] [by DATE].
