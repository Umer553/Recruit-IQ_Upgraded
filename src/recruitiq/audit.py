"""
Run record for documenting a screening process.

Each run writes one JSON record with: SHA-256 hashes of the JD, every resume
and every output file; the requirements as used (including human overrides);
weights, band thresholds and conventions; software versions; settings (which
network features, if any, were enabled); timestamps; and the ranking by
candidate ID. It contains no names or contact details.

This supports an employer's own record-keeping. It is not a bias audit and
does not by itself make a process compliant with any law.
"""

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

from recruitiq import __version__
from recruitiq.extraction.skills import MATCH_QUALITY
from recruitiq.pipeline import ScreeningRun, sha256_file
from recruitiq.scoring import BAND_THRESHOLDS, DECISION_NOTICE, KIND_WEIGHT

CONVENTIONS = {
    "months": "inclusive of start and end month; overlapping jobs merged",
    "present": "resolved to the month of settings.today (or the run date)",
    "year_only_dates": "mid-year convention: start year = July, end year = June",
    "gaps": "reported for information only; not scored",
    "requirements": "must-have weight 1.0, nice-to-have 0.5; 'or' groups met by any option",
}


def build_audit_record(run: ScreeningRun, outputs: dict[str, Path] | None = None) -> dict:
    blind = run.settings.blind
    return {
        "record_type": "recruitiq.screening_run",
        "schema_version": 1,
        "software": {"recruitiq": __version__, "python": sys.version.split()[0],
                     "platform": platform.platform()},
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "settings": run.settings.to_dict(),
        "network_features_enabled": run.settings.network_features,
        "job_description_sha256": run.jd_sha256,
        "requirements": run.requirements.to_dict(),
        "scoring": {
            "band_thresholds": BAND_THRESHOLDS,
            "band_thresholds_status": "provisional (not yet calibrated on evaluation data)",
            "requirement_kind_weights": KIND_WEIGHT,
            "match_quality": MATCH_QUALITY,
            "component_weights": run.requirements.domain_config.get("scoring_weights"),
            "conventions": CONVENTIONS,
        },
        "inputs": [{**i, "file": None} if blind else i for i in run.inputs],
        "results": [{
            "candidate_id": r.candidate_id, "resume_sha256": r.sha256, "rank": r.rank,
            "final_score": r.final_score, "band": r.band, "components": r.components,
            "weights": r.scoring_weights, "must_met": r.must_met, "must_total": r.must_total,
            "needs_review": r.needs_review,
        } for r in run.results],
        "failures": [{**f, "file": None} if blind else f for f in run.failures],
        "outputs": [{"kind": k, "file": p.name, "sha256": sha256_file(p)}
                    for k, p in sorted((outputs or {}).items())],
        "human_review": "required: scores are decision support only",
        "notice": DECISION_NOTICE,
    }


def write_audit_record(run: ScreeningRun, out_dir, outputs: dict[str, Path] | None = None,
                       stamp: str = "") -> Path:
    path = Path(out_dir) / (f"audit_{stamp}.json" if stamp else "audit.json")
    path.write_text(json.dumps(build_audit_record(run, outputs), indent=2, default=str),
                    encoding="utf-8")
    return path
