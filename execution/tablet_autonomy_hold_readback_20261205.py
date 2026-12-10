"""Read saved tablet autonomy evidence without running or changing any controller."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
from typing import Any

MAX_LOG_BYTES = 16 * 1024 * 1024
RECOVERY_ACTIONS = frozenset({
    "REFRESH_MARKET_DATA", "EXPAND_MARKET_COVERAGE", "RECHECK_DEGRADED_SOURCES",
})


def row(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def unit(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    return float(value) if 0 <= value <= 1 else None


def label(value: Any) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_:.-]{1,160}", value) else None


def source_health_direction(report, delta):
    """Infer direction only for a blocked preview with one feasible prior score."""
    gate = row(report.get("v382_autonomous_gate"))
    kpis = row(report.get("v382_kpis"))
    current = unit(row(kpis.get("dimensions")).get("source_health"))
    if gate.get("allow_execution") is not False or current is None or delta is None or delta <= 0:
        return "UNKNOWN"
    # Components are rounded to six decimals. Keep boundary uncertainty.
    margin = 0.0000005 + 1e-12
    could_increase = current - delta >= -margin
    could_decrease = current + delta <= 1 + margin
    if could_increase and not could_decrease:
        return "INCREASED"
    if could_decrease and not could_increase:
        return "DECREASED"
    return "UNKNOWN"


def summarize(report: Any) -> dict:
    data = row(report)
    gates = []
    for key, value in data.items():
        match = re.fullmatch(r"v(\d{3})_autonomous_gate", key)
        if match and isinstance(value, dict):
            gates.append((int(match[1]), key, value))
    blocked = sorted(g for g in gates if g[2].get("allow_execution") is False)
    first = blocked[0] if blocked else None
    drift = row(data.get("v382_drift"))
    components = {key: score for key, value in row(drift.get("components")).items()
                  if key in {"market_freshness", "market_coverage", "source_health",
                             "neural_consensus", "resource_headroom"}
                  and (score := unit(value)) is not None}
    policy = row(data.get("policy_evolution_v381"))
    selection = row(policy.get("selection"))
    champion = row(selection.get("champion"))
    samples = champion.get("verified_samples")
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 0:
        samples = None
    candidates = policy.get("candidate_actions")
    recovery = sorted({item["action_id"] for item in candidates
                       if isinstance(item, dict) and label(item.get("action_id"))
                       and item["action_id"] in RECOVERY_ACTIONS}
                      ) if isinstance(candidates, list) else []
    gate382 = row(data.get("v382_autonomous_gate"))
    reasons382 = gate382.get("reasons")
    write = row(row(data.get("v382_state")).get("write"))
    # This is an observation about this saved cycle, never proof of a continuing stall.
    not_requested = (write.get("status") == "V382_STATE_WRITE_NOT_REQUESTED"
                     and write.get("written") is False)
    reasons = first[2].get("reasons") if first else []
    return {
        "schema": "tablet-autonomy-hold-readback-20261205",
        "status": "HOLD_REQUIRES_REVIEW" if first else "HOLD_NOT_ESTABLISHED",
        "first_reported_blocking_gate": first[1] if first else None,
        "first_gate_status": label(first[2].get("status")) if first else None,
        "first_gate_reasons": [s for s in reasons if label(s)] if isinstance(reasons, list) else [],
        "execution_status": label(row(data.get("execution")).get("status")),
        "drift_level": label(drift.get("level")),
        "drift_score": unit(drift.get("score")),
        "absolute_changes": components,
        "source_health_direction": source_health_direction(data, components.get("source_health")),
        "largest_change_dimension": max(components, key=components.get) if components else None,
        "change_direction": "NOT_ESTABLISHED_FROM_ABSOLUTE_CHANGES",
        "selected_policy_action": label(selection.get("champion_action")),
        "selection_status": label(selection.get("status")),
        "verified_samples": samples,
        "selected_gate_action": label(gate382.get("selected_action")),
        "recovery_action_candidates": recovery,
        "candidate_presence_is_execution_permission": False,
        "observation_write_not_requested_in_saved_cycle": not_requested,
        "repeated_hold_risk": bool(not_requested and gate382.get("allow_execution") is False
                                   and isinstance(reasons382, list)
                                   and "HIGH_DRIFT_RECOVERY_ONLY" in reasons382),
        "saved_record_only": True,
        "current_device_status_verified": False,
        "writes_or_updates_performed": False,
    }


def read_log(path: Path) -> dict:
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_LOG_BYTES:
            raise ValueError("regular log file up to 16 MiB required")
        raw = source.read(MAX_LOG_BYTES + 1)
    if len(raw) > MAX_LOG_BYTES:
        raise ValueError("log grew beyond size limit")
    report = None
    for line in raw.decode("utf-8").splitlines():
        try:
            value = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(value, dict) and "v382_autonomous_gate" in value:
            report = value
    if report is None:
        raise ValueError("no matching autonomy evidence in log")
    return summarize(report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="저장된 자율 실행 보류 로그 읽기 전용 요약")
    parser.add_argument("log", type=Path)
    args = parser.parse_args(argv)
    try:
        result = read_log(args.log)
    except (OSError, ValueError, UnicodeError, RecursionError):
        print(json.dumps({"status": "LOG_EVIDENCE_UNAVAILABLE", "writes_or_updates_performed": False}))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
