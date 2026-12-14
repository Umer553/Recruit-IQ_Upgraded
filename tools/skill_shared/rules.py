STATUS_VALUE = {"met": 1.0, "partial": 0.5, "not_found": 0.0, "not_met": 0.0}
MUST_WEIGHT = 0.8
NICE_WEIGHT = 0.2
STRONG_MIN_MUST = 0.85
PARTIAL_MIN_MUST = 0.5
EXPERIENCE_PARTIAL_SHARE = 0.6
DEAL_BREAKER_SCORE_CAP = 39
BAND_LABELS = {"strong": "Strong match on stated requirements", "partial": "Partial match",
               "low": "Low match - review manually"}
SCORING_RULES = {
    "status_value": STATUS_VALUE, "must_weight": MUST_WEIGHT, "nice_weight": NICE_WEIGHT,
    "strong": "must-have ratio >= %.2f and no must-have unmet" % STRONG_MIN_MUST,
    "partial": "must-have ratio >= %.2f" % PARTIAL_MIN_MUST,
    "experience": "met at >= minimum years, partial at >= %d%% of it; never penalised above "
                  "the maximum" % int(EXPERIENCE_PARTIAL_SHARE * 100),
    "deal_breaker": "unmet -> band low and score capped at %d; partial -> band at most partial"
                    % DEAL_BREAKER_SCORE_CAP,
}
