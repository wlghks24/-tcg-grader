"""Focused scope-refactor regression; no device or network operations."""
import subprocess
import unittest
from unittest.mock import patch

from execution import precollect_boundary_successor_20261129 as scope


class PrecollectScopeRefactorTests(unittest.TestCase):
    def test_shared_proof_checks_ancestry_before_diff(self):
        with patch.object(scope, 'git', side_effect=[b'', b'']) as git:
            self.assertTrue(scope._unchanged_to_review_baseline('source', scope.NAME, scope.EXPECTED))
        base = scope.EXPECTED['baseline_commit']
        self.assertEqual([('merge-base', '--is-ancestor', 'source', base),
                          ('diff', '--no-renames', '--name-only', '-z', 'source', base, '--', scope.NAME)],
                         [call.args for call in git.call_args_list])

    def test_older_edit_stays_visible_and_strict_rejects(self):
        paths = [scope.NAME, 'unknown']
        with patch.object(scope, 'git', side_effect=[b'', b'changed', b'', b'changed']), \
             patch.object(scope, 'validate_precollect_successor') as check:
            self.assertEqual(paths, scope.preserve_precollect_scope(paths, 'source'))
            with self.assertRaises(AssertionError):
                scope.reviewed_precollect_paths(paths, source='source')
            check.assert_not_called()

    def test_non_ancestor_keeps_visible_and_strict_raises(self):
        paths = [scope.NAME]
        with patch.object(scope, 'git', side_effect=subprocess.CalledProcessError(1, ['git'])):
            self.assertEqual(paths, scope.preserve_precollect_scope(paths, 'source'))
            with self.assertRaises(subprocess.CalledProcessError):
                scope.reviewed_precollect_paths(paths, source='source')

    def test_approved_only_removes_known_path(self):
        paths = [scope.NAME, 'unknown']
        with patch.object(scope, 'git', return_value=b''), \
             patch.object(scope, 'validate_precollect_successor', return_value=True):
            self.assertEqual(['unknown'], scope.preserve_precollect_scope(paths, 'source'))
            self.assertEqual({scope.NAME}, scope.reviewed_precollect_paths(paths, source='source'))

    def test_no_proof_needed_for_unknown_or_historical_head(self):
        with patch.object(scope, 'git') as git:
            self.assertEqual([scope.NAME], scope.preserve_precollect_scope([scope.NAME], 'source', 'old'))
            self.assertEqual(set(), scope.reviewed_precollect_paths(['unknown'], source='source'))
            git.assert_not_called()


if __name__ == '__main__':
    unittest.main()
