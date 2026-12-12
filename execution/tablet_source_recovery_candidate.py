"""Stage a bounded source-health observation candidate; never grant execution.

Call with two independently collected, local V400 previews and the same V382
last-good state. This is a review contract, not a supervisor or state writer.
"""
from datetime import datetime, timedelta
from math import isfinite

from tablet_autonomous_evolution_v382 import DRIFT_HIGH, DRIFT_MEDIUM

MIN_INTERVAL = timedelta(minutes=30)
MAX_INTERVAL = timedelta(hours=6)
MAX_SOURCE_SPREAD = 0.05
PROTECTED_DIMENSIONS = (
    "market_freshness", "market_coverage", "resource_headroom",
    "policy_contract", "safety_boundary", "evidence_commit",
    "state_integrity", "recovery_integrity", "proposal_boundary",
)
HEALTH_DIMENSIONS = ("source_health", "neural_consensus", *PROTECTED_DIMENSIONS)
RECOVERY_RECIPE = "READ_ONLY_SOURCE_OBSERVATION"


def _obj(value):
    return value if isinstance(value, dict) else {}


def _score(value):
    if type(value) not in (int, float) or not 0 <= value <= 1 or not isfinite(value):
        return None
    return value


def _dimensions(kpis):
    data = _obj(_obj(kpis).get("dimensions"))
    scores = {name: _score(data.get(name)) for name in HEALTH_DIMENSIONS}
    return scores if all(value is not None for value in scores.values()) else None


def _source_sample(report, baseline, baseline_dimensions):
    report = _obj(report)
    upstream = _obj(report.get("autonomous_decision"))
    gate = _obj(report.get("v382_autonomous_gate"))
    state = _obj(report.get("v382_state"))
    policy = _obj(report.get("policy_evolution_v381"))
    drift = _obj(report.get("v382_drift"))
    scheduler = _obj(report.get("v385_resource_scheduler"))
    calibration = _obj(report.get("v382_neural_calibration"))
    reliability = _obj(report.get("v382_verified_reliability"))
    dimensions = _dimensions(report.get("v382_kpis"))
    if (
        report.get("v400_status") != "PLAN_ONLY"
        or upstream.get("allow_execution") is not True
        or upstream.get("hard_blockers") != []
        or gate.get("allow_execution") is not False
        or gate.get("reasons") != ["HIGH_DRIFT_RECOVERY_ONLY"]
        or state.get("load_status") != "loaded"
        or state.get("corruption_hold") is not False
        or _obj(state.get("write")).get("written") is not False
        or policy.get("corruption_hold") is not False
        or calibration.get("hold_recommended") is not False
        or reliability.get("quarantine_recommended") is not False
        or scheduler.get("resource_state") != "NORMAL"
        or dimensions is None
    ):
        return None
    source = dimensions["source_health"]
    previous = baseline_dimensions["source_health"]
    if (
        drift.get("level") != "HIGH"
        or drift.get("market_regime") != "HEALTHY"
        or baseline.get("last_market_regime") != "HEALTHY"
        or not baseline.get("last_model_signature")
        or baseline["last_model_signature"] != drift.get("model_signature")
        or _score(drift.get("neural_calibration_delta")) != 0
        or round(source - previous, 6) < DRIFT_HIGH
        or _score(drift.get("score")) != round(source - previous, 6)
        or _score(_obj(drift.get("components")).get("source_health")) != drift["score"]
        or abs(dimensions["neural_consensus"] - baseline_dimensions["neural_consensus"]) >= DRIFT_MEDIUM
        or any(dimensions[name] < baseline_dimensions[name] for name in PROTECTED_DIMENSIONS)
        or any(dimensions[name] != 1.0 for name in (
            "policy_contract", "safety_boundary", "evidence_commit", "state_integrity",
            "recovery_integrity", "proposal_boundary",
        ))
    ):
        return None
    return source


def stage_candidate(baseline, first, second, *, first_at, second_at):
    """Return review data, not permission to write or to run any controller.

    Timestamps must come from distinct local observations, not log replay.
    The caller must bind them to its own observation provenance.
    """
    result = {"status": "OBSERVATION_HOLD", "allow_execution": False,
              "allow_state_write": False, "recovery_recipe": None}
    if not isinstance(first_at, datetime) or not isinstance(second_at, datetime):
        return result
    if first_at.utcoffset() is None or second_at.utcoffset() is None or not (
        MIN_INTERVAL <= second_at - first_at <= MAX_INTERVAL
    ):
        return result
    baseline = _obj(baseline)
    dimensions = _dimensions(baseline.get("last_kpis"))
    if dimensions is None or baseline.get("quarantines") != {}:
        return result
    sources = [_source_sample(report, baseline, dimensions) for report in (first, second)]
    if None in sources or round(abs(sources[0] - sources[1]), 6) > MAX_SOURCE_SPREAD:
        return result
    return {**result, "status": "OBSERVATION_CANDIDATE_REVIEW_ONLY",
            "recovery_recipe": RECOVERY_RECIPE, "proposed_source_health": min(sources),
            "previous_source_health": dimensions["source_health"],
            "observed_at": [first_at.isoformat(), second_at.isoformat()]}
