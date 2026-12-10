import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

from execution import tablet_autonomy_hold_readback_20261205 as readback


def saved_cycle():
    return {
        "execution": {"status": "V400_UPSTREAM_HOLD"},
        "v400_autonomous_gate": {"status": "V400_UPSTREAM_HOLD", "allow_execution": False},
        "v382_autonomous_gate": {
            "status": "V382_DRIFT_RECOVERY_ONLY", "allow_execution": False,
            "selected_action": "TRAIN_JOB_STRATEGY", "reasons": ["HIGH_DRIFT_RECOVERY_ONLY"],
        },
        "v382_drift": {"level": "HIGH", "score": .605263,
                       "components": {"source_health": .605263, "neural_consensus": .015491}},
        "v382_state": {"write": {"status": "V382_STATE_WRITE_NOT_REQUESTED", "written": False}},
        "policy_evolution_v381": {
            "selection": {"status": "BOOTSTRAP_ADVISORY_ONLY", "champion_action": "TRAIN_JOB_STRATEGY",
                          "champion": {"verified_samples": 0, "promotion_eligible": False}},
            "candidate_actions": [{"action_id": action, "verified_samples": 0}
                                  for action in sorted(readback.RECOVERY_ACTIONS)],
        },
    }


class HoldReadbackTests(unittest.TestCase):
    def test_actual_reported_cycle_traces_first_gate_and_advisory_selection(self):
        result = readback.summarize(saved_cycle())
        self.assertEqual(result["first_reported_blocking_gate"], "v382_autonomous_gate")
        self.assertEqual(result["largest_change_dimension"], "source_health")
        self.assertEqual(result["verified_samples"], 0)
        self.assertEqual(result["selection_status"], "BOOTSTRAP_ADVISORY_ONLY")
        self.assertEqual(len(result["recovery_action_candidates"]), 3)
        self.assertTrue(result["repeated_hold_risk"])
        self.assertFalse(result["candidate_presence_is_execution_permission"])

    def test_absolute_change_does_not_claim_deterioration_or_improvement(self):
        result = readback.summarize(saved_cycle())
        self.assertEqual(result["change_direction"], "NOT_ESTABLISHED_FROM_ABSOLUTE_CHANGES")
        self.assertFalse(result["current_device_status_verified"])

    def test_source_direction_requires_one_possible_baseline_and_a_blocked_preview(self):
        report = saved_cycle()
        for current, delta, direction in (
            (.763158, .605263, "INCREASED"), (.157895, .605263, "DECREASED"),
            (.5, .1, "UNKNOWN"), (.4, .7, "UNKNOWN"), (.5, .5000004, "UNKNOWN"),
            (True, .605263, "UNKNOWN"), (.763158, None, "UNKNOWN"),
        ):
            with self.subTest(current=current, delta=delta):
                report["v382_kpis"] = {"dimensions": {"source_health": current}}
                report["v382_drift"]["components"]["source_health"] = delta
                self.assertEqual(readback.summarize(report)["source_health_direction"], direction)
        report["v382_drift"]["components"]["source_health"] = .605263
        report["v382_autonomous_gate"]["allow_execution"] = True
        self.assertEqual(readback.summarize(report)["source_health_direction"], "UNKNOWN")

    def test_no_mutation_and_no_gate_promotion(self):
        report = saved_cycle()
        before = copy.deepcopy(report)
        result = readback.summarize(report)
        self.assertEqual(before, report)
        self.assertNotIn("allow_execution", result)
        self.assertFalse(result["writes_or_updates_performed"])

    def test_unknown_evidence_is_not_ready(self):
        self.assertEqual(readback.summarize(None)["status"], "HOLD_NOT_ESTABLISHED")

    def test_malformed_fields_and_nonfinite_scores_stay_unknown(self):
        report = saved_cycle()
        report["v382_drift"]["components"] = {"source_health": float("nan"), "neural_consensus": True}
        report["v382_drift"]["score"] = 10 ** 400
        report["policy_evolution_v381"]["selection"]["champion"]["verified_samples"] = True
        report["policy_evolution_v381"]["candidate_actions"] = [{"action_id": []}, None]
        report["v382_autonomous_gate"]["reasons"] = 123
        result = readback.summarize(report)
        self.assertIsNone(result["drift_score"])
        self.assertIsNone(result["verified_samples"])
        self.assertEqual(result["absolute_changes"], {})
        self.assertFalse(result["repeated_hold_risk"])

    def test_latest_matching_record_not_unrelated_trailing_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            path.write_text("start\n" + json.dumps(saved_cycle()) + '\n{"unrelated":true}\n', encoding="utf-8")
            before = path.read_bytes()
            self.assertEqual(readback.read_log(path)["drift_score"], .605263)
            self.assertEqual(path.read_bytes(), before)

    def test_missing_record_and_symlink_and_large_log_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log"
            path.write_text("{}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                readback.read_log(path)
            link = Path(folder) / "link"
            link.symlink_to(path)
            with self.assertRaises(OSError):
                readback.read_log(link)
            with patch.object(readback, "MAX_LOG_BYTES", 1):
                with self.assertRaises(ValueError):
                    readback.read_log(path)

    def test_repeated_controller_previews_keep_high_drift_without_observation_write(self):
        import tablet_autonomous_evolution_v382 as controller
        report = saved_cycle()
        report["autonomous_decision"] = {"allow_execution": True}
        old = controller._default_state()
        dimensions = {"source_health": .157895, "neural_consensus": .26,
                      "market_freshness": 1., "market_coverage": 1., "resource_headroom": .6}
        old["last_kpis"] = {"score": .9, "dimensions": dimensions}
        current = {"score": .926978, "dimensions": {**dimensions, "source_health": .763158,
                                                  "neural_consensus": .244509}}
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(controller.v381, "run_cycle", return_value=report), \
             patch.object(controller, "load_state", return_value={"state": old, "status": "loaded"}), \
             patch.object(controller, "kpis", return_value=current), \
             patch.object(controller, "neural_calibration", return_value={"hold_recommended": False}), \
             patch.object(controller, "shadow_challenger", return_value={}), \
             patch.object(controller, "feature_contracts", return_value=[]), \
             patch.object(controller, "save_state") as save:
            for _ in range(2):
                result = controller.run_cycle(root=Path(folder), persist_outputs=False,
                                              now=datetime(2026, 12, 5, tzinfo=timezone.utc))
                self.assertEqual(result["v382_drift"]["score"], .605263)
                self.assertFalse(result["v382_autonomous_gate"]["allow_execution"])
                self.assertFalse(result["v382_state"]["write"]["written"])
            save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
