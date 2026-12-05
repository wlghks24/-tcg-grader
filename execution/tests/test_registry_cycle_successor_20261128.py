"""Exact lineage plus live mutation rejection after a successful warm call."""
import unittest
from pathlib import Path
from unittest.mock import patch
from execution import registry_cycle_successor_20261128 as proof
class RegistryCycleSuccessorTests(unittest.TestCase):
    def test_exact_current_source(self):
        self.assertTrue(proof.validate_registry_cycle_successor(proof.EXPECTED['baseline']['auto_update_all.py']['sha256']))
    def test_wrong_prior_never_delegates(self):
        with self.assertRaises(AssertionError): proof.validate_registry_cycle_successor('0'*64)
    def test_each_live_source_mutation_after_warmup_is_rejected(self):
        prior=proof.EXPECTED['baseline']['auto_update_all.py']['sha256']
        proof.validate_registry_cycle_successor(prior)
        original=Path.read_bytes
        for name in proof.EXPECTED['files']:
            with self.subTest(path=name),patch.object(Path,'read_bytes',lambda p: original(p)+b' unreviewed' if p==proof.ROOT/name else original(p)):
                with self.assertRaises((AssertionError,ValueError)): proof.validate_registry_cycle_successor(prior)
    def test_changed_committed_source_is_rejected(self):
        prior=proof.EXPECTED['baseline']['auto_update_all.py']['sha256'];native=proof.git
        def changed(*args):
            if args==('show','HEAD:auto_update_all.py'): return b'unreviewed'
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(AssertionError): proof.validate_registry_cycle_successor(prior)
    def test_auxiliary_successor_rejects_live_workflow_and_regression_mutations(self):
        prior=proof.EXPECTED['baseline']['auto_update_all.py']['sha256']
        self.assertTrue(proof.validate_registry_cycle_successor(prior))
        original=Path.read_bytes
        for name in proof.AUX_EXPECTED['files']:
            with self.subTest(path=name),patch.object(Path,'read_bytes',lambda p: original(p)+b' unreviewed' if p==proof.ROOT/name else original(p)):
                with self.assertRaises((AssertionError,ValueError)): proof.validate_registry_cycle_successor(prior)
    def test_auxiliary_successor_rejects_changed_committed_workflow(self):
        prior=proof.EXPECTED['baseline']['auto_update_all.py']['sha256'];native=proof.git
        name='.github/workflows/tcg-static-data-refresh.yml'
        def changed(*args):
            if args==('show','HEAD:'+name): return b'unreviewed'
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(AssertionError): proof.validate_registry_cycle_successor(prior)

    def test_publication_successor_rejects_new_helper_and_workflow_tamper(self):
        prior=proof.EXPECTED['baseline']['auto_update_all.py']['sha256']
        self.assertTrue(proof.validate_registry_cycle_successor(prior))
        original=Path.read_bytes
        for name in proof.PUBLISH_CHECK_EXPECTED['files']:
            if name=='integrity_manifest.json': continue
            with self.subTest(path=name),patch.object(Path,'read_bytes',
                    lambda p: original(p)+b' unreviewed' if p==proof.ROOT/name else original(p)):
                with self.assertRaises((AssertionError,ValueError)):
                    proof.validate_registry_cycle_successor(prior)

    def test_review_gate_successor_rejects_tampered_workflow_and_test(self):
        native=Path.read_bytes
        proof.publish_check_successor_evidence()
        for name in proof.PUBLISH_REVIEW_GATE_EXPECTED['files']:
            if name=='integrity_manifest.json': continue
            with self.subTest(path=name),patch.object(Path,'read_bytes',
                    lambda p: native(p)+b' unreviewed' if p==proof.ROOT/name else native(p)):
                with self.assertRaises((AssertionError,ValueError)):
                    proof.publish_check_successor_evidence()

    def test_staged_gate_lineage_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        candidate=proof.PUBLISH_STAGED_GATE_EXPECTED['candidate_commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',candidate,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_static_review_gate_lineage_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        candidate=proof.PUBLISH_STATIC_REVIEW_GATE_EXPECTED['candidate_commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',candidate,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_worktree_gate_lineage_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        candidate=proof.PUBLISH_WORKTREE_GATE_EXPECTED['candidate_commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',candidate,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_static_diff_gate_lineage_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        candidate=proof.PUBLISH_STATIC_DIFF_GATE_EXPECTED['candidate_commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',candidate,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_main_ref_gate_lineage_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        candidate=proof.PUBLISH_MAIN_REF_GATE_EXPECTED['candidate_commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',candidate,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_final_index_gate_lineage_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        candidate=proof.PUBLISH_FINAL_INDEX_GATE_EXPECTED['candidate_commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',candidate,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_publication_integration_ancestry_cannot_be_bypassed(self):
        import subprocess
        native=proof.git
        commit=proof.PUBLISH_CHECK_INTEGRATION['commit']
        def changed(*args):
            if args==('merge-base','--is-ancestor',commit,'HEAD'):
                raise subprocess.CalledProcessError(1,['git',*args])
            return native(*args)
        with patch.object(proof,'git',side_effect=changed):
            with self.assertRaises(subprocess.CalledProcessError):
                proof.publish_check_successor_evidence()

    def test_legacy_static_scope_delegates_only_exact_auxiliary_successor(self):
        import sync_v376_successor_test_support as legacy
        path = legacy.V546_PUBLISH_WORKFLOW
        visible = [path, "unreviewed.py"]
        self.assertEqual(["unreviewed.py"], legacy.preserve_reviewed_v634_static_scope(
            visible, legacy.V546_PUBLISH_BASE))
        self.assertEqual(visible, legacy.preserve_reviewed_v634_static_scope(
            visible, legacy.V546_PUBLISH_CANDIDATE))
        self.assertEqual(visible, legacy.preserve_reviewed_v634_static_scope(
            visible, legacy.V546_PUBLISH_BASE, legacy.V634_STATIC_CANDIDATE))
        self.assertEqual(["unreviewed.py"], legacy.preserve_reviewed_v634_static_scope(
            ["unreviewed.py"], legacy.V546_PUBLISH_BASE))

    def test_legacy_static_scope_rejects_tampered_or_unproved_successor(self):
        import sync_v376_successor_test_support as legacy
        path = legacy.V546_PUBLISH_WORKFLOW
        visible = [path, "unreviewed.py"]
        original = Path.read_bytes
        with patch.object(Path, "read_bytes", lambda p: original(p) + b" unreviewed"
                          if p == proof.ROOT / path else original(p)):
            self.assertEqual(visible, legacy.preserve_reviewed_v634_static_scope(
                visible, legacy.V546_PUBLISH_BASE))
        with patch.object(proof, "validate_registry_cycle_successor",
                          side_effect=AssertionError("missing exact proof")):
            self.assertEqual(visible, legacy.preserve_reviewed_v634_static_scope(
                visible, legacy.V546_PUBLISH_BASE))
