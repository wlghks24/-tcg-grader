"""Replay the actual final script and reject unproved paths/changed evidence."""
import copy
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from execution import ci_freshness_gate_successor_20261205 as proof


def script(raw):
    marker = '      - name: Fail visibly when watched changes are not covered by the latest verified delta\n'
    return textwrap.dedent(raw.decode().split(marker, 1)[1].split('        run: |\n', 1)[1])


class FreshnessGateTests(unittest.TestCase):
    def event(self, path):
        head = proof._git('rev-parse', 'HEAD').decode().strip()
        Path(path).write_text(json.dumps({'pull_request': {
            'base': {'sha': '7f5adbc25f9967207edace9fa314bc0a646e19f2'},
            'head': {'sha': head}}}))
        return head

    def test_exact_transition_and_all_other_workflow_bytes_preserved(self):
        old = proof._git('show', proof.EXPECTED['base'] + ':' + proof.ALIGN)
        current = proof.validate_freshness_gate()
        self.assertEqual(current, proof.freshness_bytes(old))
        for old_token, new_token in reversed(proof.EDITS):
            self.assertEqual(1, current.count(new_token))
            current = current.replace(new_token, old_token, 1)
        self.assertEqual(old, current)

    def test_historical_worker_budget_and_capacity_stay_bound_to_current_source(self):
        from execution import ci_worker_budget_successor_20261204 as budget
        from execution import ci_capacity_successor as capacity
        old = budget.validate_worker_budget()[proof.ALIGN]
        self.assertEqual(old, proof._git('show', proof.EXPECTED['base'] + ':' + proof.ALIGN))
        self.assertEqual(proof.validate_freshness_gate(), budget.reviewed_worker_budget_file(
            proof.ALIGN, budget._git('show', budget.EXPECTED['base'] + ':' + proof.ALIGN), repo=proof.ROOT))
        historical = capacity.validate_capacity()
        self.assertEqual(historical[proof.ALIGN], proof._git('show', capacity.BASE + ':' + proof.ALIGN))

    def test_real_final_script_reproduces_old_failure_and_passes_pr_and_push(self):
        old = proof._git('show', proof.EXPECTED['base'] + ':' + proof.ALIGN)
        current = (proof.ROOT / proof.ALIGN).read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            event = str(Path(directory) / 'event.json')
            self.event(event)
            for raw, event_name, expected in ((old, 'pull_request', False),
                                               (current, 'pull_request', True),
                                               (current, 'push', True)):
                result = subprocess.run(['bash', '--noprofile', '--norc', '-e', '-o', 'pipefail', '-c', script(raw)],
                    cwd=proof.ROOT, env=dict(os.environ, GITHUB_EVENT_NAME=event_name, GITHUB_EVENT_PATH=event),
                    capture_output=True, text=True, timeout=180)
                with self.subTest(event=event_name, reviewed=expected):
                    self.assertEqual(expected, result.returncode == 0, result.stdout + result.stderr)
                    self.assertIn('TABLET_GPT_SYNC_REVIEWED_SUCCESSOR_COVERED' if expected else 'TABLET_GPT_SYNC_STALE',
                                  result.stdout)

    def test_an_unreviewed_retouch_of_an_existing_watched_path_is_rejected(self):
        from execution.tests.test_tablet_sync_successor_v1039 import CANDIDATE
        binary = shutil.which('git')
        self.assertIsNotNone(binary)
        with tempfile.TemporaryDirectory() as directory:
            event = str(Path(directory) / 'event.json')
            head = self.event(event)
            wrapper = Path(directory) / 'git'
            # Forward every original argument to the fixed Git executable.
            # Only the final script's exact diff receives an extra watched path;
            # immutable-proof reads retain their own no-replace-objects commands.
            wrapper.write_text('#!/bin/sh\n'
                'if [ "$#" -eq 3 ] && [ "$1" = diff ] && [ "$2" = --name-only ] && '
                '[ "$3" = ' + shlex.quote(CANDIDATE + '..' + head) + ' ]; then\n'
                + shlex.quote(binary) + ' "$@" || exit "$?"\n'
                'printf "%s\\n" tcg_updater.py\n'
                'printf "%s\\n" FIXTURE_WATCHED_RETOUCH >&2\n'
                'else\nexec ' + shlex.quote(binary) + ' "$@"\nfi\n')
            wrapper.chmod(0o700)
            result = subprocess.run(['bash', '--noprofile', '--norc', '-e', '-o', 'pipefail', '-c',
                script((proof.ROOT / proof.ALIGN).read_bytes())], cwd=proof.ROOT,
                env=dict(os.environ, GITHUB_EVENT_NAME='pull_request', GITHUB_EVENT_PATH=event,
                         PATH=directory + os.pathsep + os.environ.get('PATH', '')),
                capture_output=True, text=True, timeout=180)
            self.assertNotEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertIn('FIXTURE_WATCHED_RETOUCH', result.stderr)
            self.assertIn('AssertionError', result.stderr)

    def test_missing_or_failed_feature_proof_cannot_open_the_gate(self):
        from execution import tablet_feature_review_successor_20261203 as feature
        from execution.tests.test_tablet_sync_successor_v1039 import CANDIDATE, assert_latest_reviewed_scope
        with patch.object(feature, 'reviewed_feature_paths', return_value=set()), self.assertRaises(AssertionError):
            assert_latest_reviewed_scope(self, 1039, CANDIDATE, ['index.html', 'update_promo_events.py'])
        with patch.object(feature, 'reviewed_feature_paths', side_effect=AssertionError('invalid source proof')), self.assertRaises(AssertionError):
            assert_latest_reviewed_scope(self, 1039, CANDIDATE, ['index.html', 'update_promo_events.py'])

    def test_unknown_prior_and_another_checkout_cannot_borrow_proof(self):
        prior = proof._git('show', proof.EXPECTED['base'] + ':' + proof.ALIGN)
        for name, raw, root in (('unknown.yml', prior, proof.ROOT),
                                (proof.ALIGN, b'unreviewed', proof.ROOT),
                                (proof.ALIGN, prior, proof.ROOT.parent)):
            with self.subTest(name=name, root=root), self.assertRaises(AssertionError):
                proof.reviewed_freshness_gate_file(name, raw, repo=root)

    def test_live_workflow_and_manifest_tamper_are_rechecked(self):
        proof.validate_freshness_gate()
        original = Path.read_bytes
        for name in (proof.ALIGN, 'integrity_manifest.json'):
            def changed(path, name=name):
                raw = original(path)
                return raw + b' ' if path == proof.ROOT / name else raw
            with self.subTest(name=name), patch.object(Path, 'read_bytes', changed), self.assertRaises(AssertionError):
                proof.validate_freshness_gate()

    def test_committed_source_wrong_parent_and_linked_parent_are_rejected(self):
        git = proof._git
        for bad in (('show', 'HEAD:' + proof.ALIGN),
                    ('show', 'HEAD:integrity_manifest.json'),
                    ('rev-list', '--parents', '-n', '1', proof.EXPECTED['candidate'])):
            def changed(*args, bad=bad):
                return b'wrong evidence' if args == bad else git(*args)
            with self.subTest(args=bad), patch.object(proof, '_git', changed), self.assertRaises(AssertionError):
                proof.validate_freshness_gate()
        linked = Path.is_symlink
        with patch.object(Path, 'is_symlink', lambda p: p == proof.ROOT / '.github' or linked(p)), self.assertRaises(AssertionError):
            proof.validate_freshness_gate()

    def test_forged_inventory_and_duplicate_branch_are_rejected(self):
        forged = copy.deepcopy(proof.EXPECTED)
        forged['files']['unknown.yml'] = {}
        with patch.object(proof, 'EXPECTED', forged), self.assertRaises(AssertionError):
            proof.validate_freshness_gate()
        old = proof._git('show', proof.EXPECTED['base'] + ':' + proof.ALIGN)
        with self.assertRaises(AssertionError):
            proof.freshness_bytes(old + proof.EDITS[0][0])


if __name__ == '__main__':
    unittest.main()
