"""RecruitIQ - offline, auditable resume screening.

Quick start::

    from recruitiq import Settings, screen
    run = screen(open("jd.txt").read(), "resumes/", Settings())
    for r in run.results:
        print(r.rank, r.name, r.final_score, r.decision)
"""

__version__ = "2.0.0.dev0"

from recruitiq.config import Settings  # noqa: E402
from recruitiq.pipeline import CandidateResult, ScreeningRun, score_resume, screen  # noqa: E402
from recruitiq.requirements import JobRequirements, parse_requirements  # noqa: E402
from recruitiq.scoring import DECISION_NOTICE  # noqa: E402

__all__ = [
    "__version__", "Settings", "screen", "score_resume", "ScreeningRun", "CandidateResult",
    "parse_requirements", "JobRequirements", "DECISION_NOTICE",
]
