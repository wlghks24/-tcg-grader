"""Budgets change only after exact source proof; no checks or gates disappear."""
import ast
from pathlib import Path
import unittest
from unittest.mock import patch

from execution import ci_worker_budget_successor_20261204 as proof


class WorkerBudgetTests(unittest.TestCase):
    def before(self, name):
        return proof._git('show', proof.EXPECTED['base'] + ':' + name)

    def test_exact_transition_and_all_commands_partitions_events_stay_identical(self):
        after = proof.validate_worker_budget()
        for name in (proof.ALIGN, proof.EXHAUSTIVE, proof.FULL, proof.SLOW):
            old = self.before(name)
            new = after[name]
            if name == proof.SLOW:
                before = b'          - version: 374\n            timeout_minutes: 25\n'
                updated = b'          - version: 374\n            timeout_minutes: 45\n'
                self.assertEqual(1, new.count(updated))
                new = new.replace(updated, before, 1)
            else:
                self.assertEqual(2 if name == proof.FULL else 1,
                                 new.count(b'    timeout-minutes: 120\n'))
                new = new.replace(b'    timeout-minutes: 120\n', b'    timeout-minutes: 75\n')
            self.assertEqual(old, new, name)

    def test_original_regression_methods_and_final_gates_are_preserved(self):
        for name, boundary in ((proof.ALIGN, b'  alignment:\n'),
                               (proof.EXHAUSTIVE, b'  exhaustive:\n'),
                               (proof.FULL, b'  full_gate:\n')):
            before = self.before(name)
            self.assertEqual(before.split(boundary)[1], proof.budget_bytes(name, before).split(boundary)[1])
        methods = lambda b: sorted(n.name for n in ast.walk(ast.parse(b))
                                   if isinstance(n, ast.FunctionDef) and n.name.startswith('test_'))
        old = self.before(proof.TEST)
        self.assertEqual(methods(old), methods(proof.budget_bytes(proof.TEST, old)))

    def test_wrong_prior_unknown_path_and_cross_checkout_are_rejected(self):
        for name, prior, root in ((proof.ALIGN, b'unreviewed', proof.ROOT),
                                  ('unknown.yml', b'', proof.ROOT),
                                  (proof.ALIGN, self.before(proof.ALIGN), proof.ROOT.parent)):
            with self.subTest(name=name, root=root), self.assertRaises(AssertionError):
                proof.reviewed_worker_budget_file(name, prior, repo=root)

    def test_forged_path_inventory_never_widens_scope(self):
        expected = dict(proof.EXPECTED, files={**proof.EXPECTED['files'], 'unknown.py': {}})
        with patch.object(proof, 'EXPECTED', expected), self.assertRaises(AssertionError):
            proof.validate_worker_budget()

    def test_live_workflow_test_and_manifest_tamper_are_not_cached(self):
        real = Path.read_bytes
        proof.validate_worker_budget()
        for name in (*proof.PATHS, 'integrity_manifest.json'):
            def changed(p, name=name):
                raw = real(p)
                return raw + b'\n# unreviewed' if p == proof.ROOT / name else raw
            with self.subTest(name=name), patch.object(Path, 'read_bytes', changed), self.assertRaises(AssertionError):
                proof.validate_worker_budget()

    def test_linked_parent_and_changed_committed_source_are_rejected(self):
        real = Path.is_symlink
        with patch.object(Path, 'is_symlink', lambda p: p == proof.ROOT / '.github/workflows' or real(p)), self.assertRaises(AssertionError):
            proof.validate_worker_budget()
        git = proof._git
        def changed(*args):
            raw = git(*args)
            return raw + b'unreviewed' if args == ('show', 'HEAD:' + proof.ALIGN) else raw
        with patch.object(proof, '_git', changed), self.assertRaises(AssertionError):
            proof.validate_worker_budget()


if __name__ == '__main__':
    unittest.main()
