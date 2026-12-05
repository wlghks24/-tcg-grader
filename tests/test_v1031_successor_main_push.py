"""V1031 main-push and full-gate regression; history stays immutable."""
import os
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from execution.ci_capacity_successor import partition_sync_generations, sync_inventory

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/v1025-full-coverage-successor.yml"


class V1031MainPushSuccessorTests(unittest.TestCase):
    def setUp(self):
        self.workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))

    def test_main_push_and_existing_events_are_all_enabled(self):
        events = self.workflow.get("on", self.workflow.get(True))
        self.assertEqual({"pull_request", "push", "workflow_dispatch"}, set(events))
        self.assertEqual({"branches": ["main"]}, events["push"])

    def test_full_gate_requires_all_shards_and_original_gates(self):
        jobs = self.workflow["jobs"]
        self.assertEqual(["root_regressions", "sync_generations"], jobs["full_gate"]["needs"])
        for key in ("root_regressions", "sync_generations"):
            count = 16 if key == "root_regressions" else 17
            self.assertEqual(list(range(count)), jobs[key]["strategy"]["matrix"]["shard"])
            self.assertIs(False, jobs[key]["strategy"]["fail-fast"])
        names = {step.get("name") for step in jobs["full_gate"]["steps"]}
        self.assertIn("Require every root and sync shard to pass", names)
        self.assertIn("Execute every original final gate script without bypass", names)

    def test_actual_sync_inventory_is_covered_once_and_only_v372_moves(self):
        names = sync_inventory(ROOT)
        names = sorted(names, key=lambda n: int(Path(n).stem.rsplit('v', 1)[1]))
        groups = partition_sync_generations(names)
        heavy = 'test_tablet_gpt_tcg_grader_sync_v372.py'
        self.assertGreater(len(names), 100)
        self.assertEqual(Counter(names), Counter(n for group in groups for n in group))
        self.assertEqual([heavy], groups[16])
        for i in range(16):
            self.assertEqual([n for n in names[i::16] if n != heavy], groups[i])
        self.assertEqual(groups, partition_sync_generations(reversed(names)))
        for bad in ([], names + [heavy], names + [heavy.replace('372', '0372')],
                    [n for n in names if n != heavy], names + ['bad.py'], [heavy]):
            with self.subTest(bad_count=len(bad)), self.assertRaises(ValueError):
                partition_sync_generations(bad)

    def test_worker_and_gate_share_partition_and_worker_fails_on_partial_output(self):
        jobs = self.workflow["jobs"]
        run = next(step["run"] for step in jobs["sync_generations"]["steps"]
                   if step.get("name") == "Run all assigned generations exactly once")
        gate = next(step["run"] for step in jobs["full_gate"]["steps"]
                    if step.get("name") == "Check complete partition and immutable historical workflows")
        self.assertIn("partition_sync_generations(sync_inventory", run)
        self.assertIn("sync = sync_inventory(Path('.'))", gate)
        self.assertIn("sync_groups = partition_sync_generations(sync)", gate)
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'python'
            fake.write_text("#!/bin/sh\nprintf 'partial.py\\n'\nexit 128\n", encoding='utf-8')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH'], SYNC_SHARD='5')
            result = subprocess.run(['bash','--noprofile','--norc','-e','-o','pipefail','-c',run],
                                    env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(128, result.returncode)
            self.assertNotIn('V1025_SYNC_START', result.stdout)
            self.assertNotIn('V1025_SYNC_PASS', result.stdout)

    def test_read_only_permissions_and_ref_scoped_concurrency(self):
        self.assertEqual({"contents": "read"}, self.workflow["permissions"])
        self.assertIn("${{ github.ref }}", self.workflow["concurrency"]["group"])
        self.assertIs(True, self.workflow["concurrency"]["cancel-in-progress"])
        self.assertNotIn("schedule", self.workflow.get("on", self.workflow.get(True)))

    def test_this_guard_and_existing_integrity_guards_still_execute(self):
        commands = "\n".join(step.get("run", "") for step in self.workflow["jobs"]["full_gate"]["steps"])
        self.assertIn("test_v1031_successor_main_push.py", commands)
        self.assertIn("test_v1026_legacy_browser_review.py", commands)
        self.assertIn("repository_integrity_guard.py", commands)


if __name__ == "__main__":
    unittest.main()
