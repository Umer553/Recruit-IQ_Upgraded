# Scoring and ranking (`score.py`)

Everything here is computed by `score.py` from the confirmed requirements, the verified
labels and the experience maths. You never adjust a score by hand.

## Requirement values

| Status | Value |
|---|---|
| met | 1 |
| partial | 0.5 |
| not found in the resume | 0 |
| experience below the stated minimum | 0 |

**Experience** (`EXP`) uses relevant years when you supplied `relevant.json`, otherwise
total years: met at or above `min_years`, partial at 60% of it or more, otherwise below
the minimum. Years above `max_years` are never penalised.

## Score

- Must-have ratio *r* = mean value of the must-haves (including `EXP` unless it is a nice-to-have).
- Nice-to-have ratio *n* = mean value of the nice-to-haves.
- Score = 100 x (0.8 x *r* + 0.2 x *n*); with no nice-to-haves, 100 x *r*.

## Bands

| Band | Label | Rule |
|---|---|---|
| strong | Strong match on stated requirements | *r* >= 0.85 and no must-have at 0 |
| partial | Partial match | *r* >= 0.5 |
| low | Low match - review manually | otherwise |

**Deal-breakers**: an unmet deal-breaker sets the band to low and caps the score at 39;
a partly met one caps the band at partial. "Not found in the resume" is not proof of
absence, so the reason text asks the reviewer to confirm with the candidate.

Ranking: band, then score, then *r*, then candidate ID. Equal band and score are listed
in `ties`; tell the user the order between tied candidates means nothing.

## Example

Four must-haves (met, met, partial, not found) and two nice-to-haves (met, not found):
*r* = (1 + 1 + 0.5 + 0) / 4 = 0.625, *n* = 0.5, score = 100 x (0.5 + 0.1) = 60.0. A must-have
is at 0, so the band cannot be strong; *r* >= 0.5 gives "Partial match".

## What is never scored

Employment gaps (they are not computed), age or graduation year, years above the
maximum, names, photos, addresses, schools' prestige, employers' prestige, hobbies, and
anything outside the confirmed requirements.

## Reasons

Each candidate gets 3-5 reasons generated from the same data: deal-breakers, how many
must-haves are met, must-haves not found in the resume, experience, the strongest quoted
evidence and nice-to-haves met. Use these reasons; do not write new ones.

## Limits

The band thresholds follow a common structured-screening rule and are provisional: they
have not been validated against real hiring outcomes. The score measures how well the
resume text evidences the stated requirements, not how good a candidate is. Resumes that
describe skills in unusual words, or that extract badly from PDF, can be under-scored;
that is why every result needs human review.
