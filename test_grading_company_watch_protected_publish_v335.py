from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
WORKFLOW=ROOT/'.github'/'workflows'/'grading-company-watch.yml'
FINALIZER=ROOT/'.github'/'workflows'/'grading-watch-v335-finalize.yml'


class GradingCompanyWatchProtectedPublishV335Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=WORKFLOW.read_text(encoding='utf-8')

    def test_no_direct_main_push_and_no_push_trigger(self):
        self.assertNotIn('git push origin HEAD:main',self.source)
        self.assertNotIn('git push origin main',self.source)
        trigger=self.source.split('\npermissions:',1)[0]
        self.assertIn('workflow_dispatch:',trigger)
        self.assertIn('schedule:',trigger)
        self.assertNotIn('\n  push:',trigger)
        self.assertIn("cron: '23 */3 * * *'",trigger)

    def test_candidate_branch_and_pr_only_publish(self):
        self.assertIn('candidate_branch="auto/grading-company-watch-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"',self.source)
        self.assertIn('git push origin "HEAD:refs/heads/${candidate_branch}"',self.source)
        self.assertIn('gh api --method POST "repos/${REPO}/pulls"',self.source)
        self.assertIn('pull-requests: write',self.source)
        self.assertIn('actions: write',self.source)
        self.assertIn('checks: read',self.source)

    def test_exact_main_and_integrity_are_rechecked(self):
        refresh='git fetch origin +refs/heads/main:refs/remotes/origin/main'
        self.assertGreaterEqual(self.source.count(refresh),3)
        self.assertNotIn('git fetch origin main\n',self.source)
        self.assertIn('if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then',self.source)
        self.assertIn('if [ "$(git rev-parse origin/main)" != "${base_sha}" ]; then',self.source)
        self.assertIn('if [ "$(git rev-parse origin/main)" != "${BASE_SHA}" ]; then',self.source)
        self.assertNotIn('git restore --worktree -- .', self.source)
        self.assertIn('::error::Unexpected tracked collector side effects; candidate withheld', self.source)
        self.assertIn('if ! git diff --quiet --; then', self.source)
        self.assertIn('python static_integrity_manifest.py --check', self.source)
        manifest=self.source.index('python static_integrity_manifest.py --write')
        diagnose=self.source.index('python fault_injection_healing.py --diagnose',manifest)
        publish=self.source.index('git push origin "HEAD:refs/heads/${candidate_branch}"')
        self.assertLess(manifest,diagnose)
        self.assertLess(diagnose,publish)

    def test_unexpected_tracked_mutation_fails_without_discarding_evidence(self):
        """Exercise the actual workflow shell guard against a disposable Git tree."""
        begin = self.source.index('          if ! git diff --quiet --; then')
        finish = self.source.index('\n          fi', begin) + len('\n          fi')
        snippet = '\n'.join(line[10:] for line in self.source[begin:finish].splitlines())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            subprocess.run(['git', 'config', 'user.email', 'ci@example.invalid'], cwd=root, check=True)
            subprocess.run(['git', 'config', 'user.name', 'CI Test'], cwd=root, check=True)
            record = root / 'tracked.txt'
            record.write_text('approved\n', encoding='utf-8')
            subprocess.run(['git', 'add', '--', 'tracked.txt'], cwd=root, check=True)
            subprocess.run(['git', 'commit', '-qm', 'seed'], cwd=root, check=True)
            record.write_text('unreviewed collection evidence\n', encoding='utf-8')
            out = subprocess.run(['bash', '-euo', 'pipefail', '-c', snippet],
                                 cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(1, out.returncode, out.stderr + out.stdout)
            self.assertIn('candidate withheld', out.stdout)
            self.assertIn('tracked.txt', out.stdout)
            self.assertEqual('unreviewed collection evidence\n', record.read_text(encoding='utf-8'))
            status = subprocess.check_output(['git', 'status', '--short'], cwd=root, text=True)
            self.assertIn(' M tracked.txt', status)
    def test_unreviewed_snapshot_is_retained_and_never_reaches_candidate(self):
        import os
        start = self.source.index('          if git diff --cached --quiet HEAD --; then')
        end = self.source.index('          git add -- grading_company_updates.json', start)
        snippet = '\n'.join(line[10:] for line in self.source[start:end].splitlines())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
            subprocess.run(['git', 'config', 'user.email', 'ci@example.invalid'], cwd=root, check=True)
            subprocess.run(['git', 'config', 'user.name', 'CI Test'], cwd=root, check=True)
            snapshot = root / 'grading_company_updates.json'
            snapshot.write_text('{"approved":true}\n', encoding='utf-8')
            tracked = root / 'already_tracked.py'
            tracked.write_text('approved\n', encoding='utf-8')
            subprocess.run(['git', 'add', '--', snapshot.name, tracked.name], cwd=root, check=True)
            subprocess.run(['git', 'commit', '-qm', 'seed'], cwd=root, check=True)
            output = root / 'outputs'
            env = dict(os.environ, GITHUB_OUTPUT=str(output))
            def run():
                return subprocess.run(['bash', '-euo', 'pipefail', '-c',
                    snippet + '\nprintf "candidate-stage-reached\\n"'],
                    cwd=root, env=env, capture_output=True, text=True, check=False)
            clean = run()
            self.assertEqual(0, clean.returncode, clean.stderr)
            self.assertIn('candidate-stage-reached', clean.stdout)
            # An unchanged grading snapshot must not hide other tracked edits.
            tracked.write_text('unreviewed\n', encoding='utf-8')
            other_dirty = run()
            self.assertEqual(1, other_dirty.returncode, other_dirty.stderr)
            self.assertNotIn('candidate-stage-reached', other_dirty.stdout)
            self.assertIn('status=REVIEW_REQUIRED', output.read_text(encoding='utf-8'))
            self.assertEqual(tracked.name + '\n',
                (root / 'GRADING_COMPANY_WORKTREE_REVIEW_PATHS.txt').read_text(encoding='utf-8'))
            self.assertEqual('unreviewed\n', tracked.read_text(encoding='utf-8'))
            tracked.write_text('approved\n', encoding='utf-8')
            self.assertEqual(0, run().returncode)
            for staged in (False, True):
                snapshot.write_text('{"unreviewed":true}\n', encoding='utf-8')
                if staged:
                    subprocess.run(['git', 'add', '--', snapshot.name], cwd=root, check=True)
                result = run()
                self.assertEqual(1, result.returncode, result.stderr)
                self.assertNotIn('candidate-stage-reached', result.stdout)
                self.assertIn('status=REVIEW_REQUIRED', output.read_text(encoding='utf-8'))
                self.assertEqual('{"unreviewed":true}\n', snapshot.read_text(encoding='utf-8'))
            # An index edit can disappear from the combined HEAD/worktree diff.
            snapshot.write_text('{"approved":true}\n', encoding='utf-8')
            combined = subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', snapshot.name],
                cwd=root, check=False)
            self.assertEqual(0, combined.returncode)
            masked = run()
            self.assertEqual(1, masked.returncode, masked.stderr)
            self.assertNotIn('candidate-stage-reached', masked.stdout)
            self.assertIn('unreviewed', (root / 'GRADING_COMPANY_STAGED_REVIEW.patch').read_text())
            self.assertIn(snapshot.name, (root / 'GRADING_COMPANY_STAGED_REVIEW_PATHS.txt').read_text())
            # No unrelated staged file may turn a clean grading snapshot into a PR.
            subprocess.run(['git', 'reset', '-q', 'HEAD', '--', snapshot.name], cwd=root, check=True)
            other = root / 'unrelated.py'
            other.write_text('unreviewed\n', encoding='utf-8')
            subprocess.run(['git', 'add', '--', other.name], cwd=root, check=True)
            unrelated = run()
            self.assertEqual(1, unrelated.returncode, unrelated.stderr)
            self.assertNotIn('candidate-stage-reached', unrelated.stdout)
            self.assertIn(other.name, (root / 'GRADING_COMPANY_STAGED_REVIEW_PATHS.txt').read_text())
            self.assertEqual('unreviewed\n', other.read_text())
            # Git comparison errors must never authorize a candidate.
            broken = subprocess.run(['bash', '-euo', 'pipefail', '-c',
                'git() { return 128; }\n' + snippet], cwd=root, env=env,
                capture_output=True, text=True, check=False)
            self.assertEqual(128, broken.returncode)
        artifact = self.source.split('      - name: Upload provider RCA diagnostics', 1)[1]
        self.assertIn('if: always()', artifact)
        self.assertIn('grading_company_updates.json', artifact)
        self.assertIn('if-no-files-found: error', artifact)
        self.assertIn('GRADING_COMPANY_STAGED_REVIEW_PATHS.txt', artifact)
        self.assertIn('GRADING_COMPANY_WORKTREE_REVIEW_PATHS.txt', artifact)
        self.assertIn('GRADING_COMPANY_STAGED_REVIEW.patch', artifact)

    def test_final_index_gate_withholds_errors_and_late_staging(self):
        import os
        start = self.source.index('          if git diff --cached --quiet; then')
        end = self.source.index('\n      - name: Build protected-main candidate branch', start)
        snippet = '\n'.join(line[10:] for line in self.source[start:end].splitlines())
        for scenario, expected in (('clean', 0), ('error128', 128), ('error2', 2),
                                   ('late_grading', 1), ('late_other', 1)):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
                subprocess.run(['git', 'config', 'user.email', 'ci@example.invalid'], cwd=root, check=True)
                subprocess.run(['git', 'config', 'user.name', 'CI Test'], cwd=root, check=True)
                snapshot = root / 'grading_company_updates.json'
                other = root / 'other.txt'
                snapshot.write_text('approved\n', encoding='utf-8')
                other.write_text('approved\n', encoding='utf-8')
                subprocess.run(['git', 'add', '--', snapshot.name, other.name], cwd=root, check=True)
                subprocess.run(['git', 'commit', '-qm', 'seed'], cwd=root, check=True)
                prefix = ''
                if scenario.startswith('error'):
                    prefix = 'git() { return ' + scenario[5:] + '; }\n'
                if scenario.startswith('late'):
                    target = snapshot if scenario == 'late_grading' else other
                    target.write_text('unreviewed-private-marker\n', encoding='utf-8')
                    subprocess.run(['git', 'add', '--', target.name], cwd=root, check=True)
                before = subprocess.check_output(['git', 'diff', '--cached', '--binary'], cwd=root)
                output = root / 'outputs'
                output.touch()
                result = subprocess.run(['bash', '-euo', 'pipefail', '-c', prefix + snippet],
                    cwd=root, env=dict(os.environ, GITHUB_OUTPUT=str(output)),
                    capture_output=True, text=True, check=False)
                self.assertEqual(expected, result.returncode, result.stderr + result.stdout)
                self.assertNotIn('changed=true', output.read_text())
                self.assertEqual(before, subprocess.check_output(['git', 'diff', '--cached', '--binary'], cwd=root))
                if scenario == 'clean':
                    self.assertIn('changed=false', output.read_text())
                elif scenario.startswith('error'):
                    self.assertEqual('', output.read_text())
                else:
                    self.assertIn('status=REVIEW_REQUIRED', output.read_text())
                    self.assertEqual(target.name + '\n', (root / 'GRADING_COMPANY_STAGED_REVIEW_PATHS.txt').read_text())
                    self.assertEqual('unreviewed-private-marker\n', target.read_text())
                    patch_text = (root / 'GRADING_COMPANY_STAGED_REVIEW.patch').read_text()
                    if scenario == 'late_grading':
                        self.assertIn('unreviewed-private-marker', patch_text)
                    else:
                        self.assertEqual('', patch_text)

    def test_all_protected_checks_gate_merge(self):
        checks={
            'Tablet GPT TCG Grader Main Alignment','Repository Integrity Guard','Main SELFREFINE',
            'Deep SELFREFINE Guard','Exhaustive SELFREFINE Guard','Tablet Termux Main Guard','Android Updater Guard',
        }
        for check in checks:
            with self.subTest(check=check): self.assertIn(check,self.source)
        self.assertIn('status=REQUIRED_CHECK_FAILED',self.source)
        self.assertIn('status=REQUIRED_CHECK_TIMEOUT',self.source)
        self.assertIn('merge_method=merge -f sha="${CANDIDATE_SHA}"',self.source)

    def test_one_shot_finalizer_is_absent_from_final_tree(self):
        self.assertFalse(FINALIZER.exists())

    def test_provider_policy_remains_fail_closed(self):
        for text in ('official_sources_only','community_posts_are_leads_only','automatic_source_code_mutation','service_availability_status_only_no_price_promotion','price_facts_promoted'):
            with self.subTest(text=text): self.assertIn(text,self.source)


if __name__=='__main__':
    unittest.main(verbosity=2)
