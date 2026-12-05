"""Regression for bounded verification of PR #1286's immutable payload."""
import unittest
from unittest.mock import patch

from execution import feature_fix_successor_20261205 as proof


class FeatureFixSuccessorTests(unittest.TestCase):
    def test_exact_current_features_and_unrelated_path_not_allowed(self):
        actual = proof.reviewed_fix_paths(proof.PATHS | {"main"}, source=proof.BASE)
        self.assertEqual(actual, sorted(proof.PATHS))

    def test_uncommitted_worktree_and_manifest_are_not_cached(self):
        name = "box_knowledge_stats.js"
        self.assertEqual(proof.reviewed_fix_paths([name], source=proof.BASE), [name])
        read_live = proof._live
        for changed in (name, proof.MANIFEST):
            with self.subTest(changed=changed), patch.object(
                proof, "_live", side_effect=lambda n: read_live(n) + (b" " if n == changed else b"")
            ), self.assertRaises(AssertionError):
                proof.reviewed_fix_paths([name], source=proof.BASE)

    def test_invalid_predecessor_and_other_ref_cannot_authorize(self):
        name = "box_knowledge_stats.js"
        with self.assertRaises(AssertionError):
            proof.reviewed_fix_paths([name], source="HEAD")
        self.assertEqual(proof.reviewed_fix_paths([name], source=proof.BASE, current=proof.CANDIDATE), [])
