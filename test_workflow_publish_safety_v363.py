import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


WORKFLOW_DIR = Path('.github/workflows')
HELPER = Path('scripts/publish_candidate_pr.sh')
MANIFEST_RECONCILER = Path('scripts/manifest_semantic_reconcile.py')
SAFETY_WORKFLOW = WORKFLOW_DIR / 'workflow-publish-safety-v363.yml'

# Direct updates of protected main from Actions are forbidden.  Keep these
# patterns focused on git push destinations so comments/documentation do not
# create noise while common spelling variants remain covered.
FORBIDDEN = (
    re.compile(r'git\s+push[^\n]*(?:HEAD:main|HEAD:refs/heads/main)'),
    re.compile(r'git\s+push[^\n]*origin\s+main(?:\s|$)'),
    re.compile(r'git\s+push[^\n]*refs/heads/main'),
)
REQUIRED_PUBLISH_PERMISSIONS = (
    'contents: write',
    'pull-requests: write',
    'actions: write',
    'checks: read',
)
REQUIRED_CHECKS = (
    'Tablet GPT TCG Grader Main Alignment',
    'Repository Integrity Guard',
    'Main SELFREFINE',
    'Deep SELFREFINE Guard',
    'Exhaustive SELFREFINE Guard',
    'Tablet Termux Main Guard',
    'Android Updater Guard',
)


class WorkflowPublishSafetyV363Tests(unittest.TestCase):
    def test_main_ref_resolution_errors_are_not_stale_success(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True).strip()
            git('init', '-q')
            git('config', 'user.email', 'ci@example.invalid')
            git('config', 'user.name', 'CI Test')
            git('commit', '--allow-empty', '-qm', 'base')
            base = git('rev-parse', 'HEAD')
            git('commit', '--allow-empty', '-qm', 'next')
            advanced = git('rev-parse', 'HEAD')
            git('reset', '--hard', base)
            prefix = '''git() {
  if [ "$1" = rev-parse ]; then
    case "$*" in
      *HEAD*) if [ "$FAULT" = fault-head ] || [ "$FAULT" = fault-both ]; then return 128; fi ;;
      *origin/main*) if [ "$FAULT" = fault-main ] || [ "$FAULT" = fault-both ]; then return 128; fi ;;
    esac
  fi
  command git "$@"
}
'''
            for filename in ('grading-company-watch.yml', 'tcg-static-data-refresh.yml'):
                source = (WORKFLOW_DIR / filename).read_text(encoding='utf-8')
                starts = [m.start() for m in re.finditer(
                    r"(?m)^ {10}if current_main_sha=", source)]
                self.assertEqual(3, len(starts), filename)
                for phase, start in enumerate(starts):
                    if phase == 0:
                        start = source.rindex('          if stage_head_sha=', 0, start)
                    main_start = starts[phase]
                    end_main = source.index('\n          fi', main_start) + len('\n          fi')
                    end = source.index('\n          fi', end_main) + len('\n          fi')
                    snippet = '\n'.join(line[10:] for line in source[start:end].splitlines())
                    cases = ('clean', 'advanced', 'missing-main', 'fault-main')
                    if phase == 0:
                        cases += ('fault-head', 'fault-both')
                    for case in cases:
                        with self.subTest(workflow=filename, phase=phase, case=case):
                            if case == 'missing-main':
                                git('update-ref', '-d', 'refs/remotes/origin/main')
                            else:
                                git('update-ref', 'refs/remotes/origin/main',
                                    advanced if case == 'advanced' else base)
                            output = root / 'output'
                            output.write_text('', encoding='utf-8')
                            env = dict(os.environ, FAULT=case, GITHUB_OUTPUT=str(output),
                                       base_sha=base, BASE_SHA=base)
                            proc = subprocess.run(
                                ['bash', '-euo', 'pipefail', '-c', prefix + snippet + '\necho REACHED\n'],
                                cwd=root, env=env, text=True, capture_output=True)
                            result = output.read_text(encoding='utf-8')
                            if case == 'clean':
                                self.assertEqual(0, proc.returncode, proc.stderr)
                                self.assertIn('REACHED', proc.stdout)
                                self.assertEqual('', result)
                            elif case == 'advanced':
                                self.assertEqual(0, proc.returncode, proc.stderr)
                                self.assertNotIn('REACHED', proc.stdout)
                                self.assertTrue('advanced' in (result + proc.stdout), result)
                            else:
                                self.assertEqual(128, proc.returncode, proc.stderr)
                                self.assertIn('::error::', proc.stderr)
                                self.assertNotIn('REACHED', proc.stdout)
                                self.assertEqual('', result)

    def test_no_workflow_directly_pushes_main(self):
        offenders = []
        for path in sorted(WORKFLOW_DIR.glob('*.yml')):
            text = path.read_text(encoding='utf-8')
            for pattern in FORBIDDEN:
                if pattern.search(text):
                    offenders.append(f'{path}:{pattern.pattern}')
                    break
        self.assertEqual([], offenders, '\n'.join(offenders))

    def test_candidate_publishers_have_complete_permissions(self):
        publishers = []
        missing = []
        for path in sorted(WORKFLOW_DIR.glob('*.yml')):
            text = path.read_text(encoding='utf-8')
            # Count only actual publisher invocations.  The safety workflow itself
            # references the helper path in triggers and `bash -n`, but it does not
            # publish a candidate and therefore must not be treated as one.
            if 'bash scripts/publish_candidate_pr.sh' not in text:
                continue
            publishers.append(str(path))
            absent = [value for value in REQUIRED_PUBLISH_PERMISSIONS if value not in text]
            if absent:
                missing.append(f'{path}:{absent}')
        self.assertGreater(len(publishers), 0)
        self.assertEqual([], missing, '\n'.join(missing))

    def test_shared_publisher_is_fail_closed_and_exact_check_gated(self):
        text = HELPER.read_text(encoding='utf-8')
        for marker in (
            'BASE_ADVANCED',
            'BASE_ADVANCED_BEFORE_MERGE',
            'REQUIRED_CHECK_FAILED',
            'REQUIRED_CHECK_TIMEOUT',
            'MERGE_REJECTED',
            'refs/heads/${candidate_branch}',
            'pulls/${pr_number}/merge',
            '-f merge_method=merge -f sha="${candidate_sha}"',
        ):
            self.assertIn(marker, text)
        for name in REQUIRED_CHECKS:
            self.assertIn(name, text)
        self.assertNotIn('HEAD:main', text)
        self.assertNotRegex(text, r'git\s+(?:push|reset)[^\n]*--force')
        self.assertNotIn('--admin', text)

    def test_candidate_checks_use_all_pages_and_reject_inconsistent_results(self):
        if not shutil.which('bash') or not shutil.which('jq'):
            self.skipTest('bash and jq required')
        helper = Path('scripts/candidate_check_runs.sh')
        for path in (HELPER, WORKFLOW_DIR / 'grading-company-watch.yml',
                     WORKFLOW_DIR / 'tcg-static-data-refresh.yml'):
            content = path.read_text(encoding='utf-8')
            self.assertIn('source scripts/candidate_check_runs.sh', content)
            self.assertIn('candidate_check_runs ', content)
            self.assertIn('candidate_check_state ', content)
        script = r'''
set -euo pipefail
source scripts/candidate_check_runs.sh
gh() { [[ "$*" == *--paginate* ]] || return 9; cat; }
checks="$(candidate_check_runs owner/repo abc)"
printf '%s' "$checks" | candidate_check_state required
'''
        self.assertTrue(helper.is_file())
        rows = [dict(id=i, head_sha='abc', name='other', status='completed',
                     conclusion='success') for i in range(1, 203)]
        rows[-1]['name'] = 'required'

        def pages(records, total=202):
            return [dict(total_count=total, check_runs=records[i:i+100])
                    for i in range(0, len(records), 100)]

        def check(payload, expected=None):
            result = subprocess.run(['bash', '-c', script],
                input='\n'.join(json.dumps(page) for page in payload),
                text=True, capture_output=True, timeout=10)
            if expected is None:
                self.assertNotEqual(0, result.returncode, result.stdout)
            else:
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(expected, result.stdout.strip())

        check(pages(rows), 'success')
        rows[-1]['conclusion'] = 'failure'
        check(pages(rows), 'failure')
        rows[-1].update(status='queued', conclusion=None)
        rows[0]['name'] = 'required'
        check(pages(rows), 'pending')  # old success never hides queued duplicate
        check(pages(rows[:100]))
        check(pages(rows[:-1] + [rows[0]]))
        check(pages(rows[:-1] + [dict(rows[-1], head_sha='wrong')]))
        check(pages(rows, total=203))
        check([dict(total_count=0, check_runs=[])], 'missing')

    def test_static_refresh_withholds_unreviewed_grading_before_staging(self):
        import os
        import textwrap
        if not shutil.which('bash') or not shutil.which('git'):
            self.skipTest('bash and git required')
        source = (WORKFLOW_DIR / 'tcg-static-data-refresh.yml').read_text(encoding='utf-8')
        marker = '          # Review boundary:'
        start = source.index(marker)
        stop = source.index('          git add --', start)
        guard = textwrap.dedent(source[start:stop])
        self.assertIn('grading_company_updates.json', guard)
        self.assertIn('STATIC_DATA_STAGED_REVIEW.patch', source.split('name: Upload publish evidence', 1)[1])
        cases = (('clean', 0), ('other-unstaged', 0), ('grading-unstaged', 1),
                 ('grading-staged', 1), ('masked-staged', 1), ('other-staged', 1),
                 ('git-error', 128))
        for case, expected in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                output = root / 'output'
                output.touch()
                def git(*args):
                    subprocess.run(['git', *args], cwd=root, check=True,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                git('init')
                git('config', 'user.name', 'Test')
                git('config', 'user.email', 'test@example.invalid')
                grading = root / 'grading_company_updates.json'
                other = root / 'other.json'
                grading.write_text('{}', encoding='utf-8')
                other.write_text('{}', encoding='utf-8')
                git('add', '--', grading.name, other.name)
                git('commit', '-m', 'base')
                if case.startswith('grading') or case == 'masked-staged':
                    grading.write_text('{"new":1}', encoding='utf-8')
                if case in ('grading-staged', 'masked-staged'):
                    git('add', '--', grading.name)
                if case == 'masked-staged':
                    grading.write_text('{}', encoding='utf-8')
                if case.startswith('other-'):
                    other.write_text('{"other":1}', encoding='utf-8')
                if case == 'other-staged':
                    git('add', '--', other.name)
                if case == 'git-error':
                    git('update-ref', '-d', 'HEAD')
                before = (grading.read_bytes(), other.read_bytes())
                result = subprocess.run(['bash', '-euo', 'pipefail', '-c', guard],
                                        cwd=root, env={**os.environ, 'GITHUB_OUTPUT': str(output)},
                                        capture_output=True, timeout=10)
                self.assertEqual(expected, result.returncode, result.stderr)
                self.assertEqual(before, (grading.read_bytes(), other.read_bytes()))
                if expected == 1:
                    self.assertIn('status=REVIEW_REQUIRED', output.read_text())
                if case == 'other-staged':
                    self.assertEqual(b'', (root / 'STATIC_DATA_STAGED_REVIEW.patch').read_bytes())

    def test_static_refresh_diff_errors_do_not_publish_or_restore_partial_list(self):
        import os
        import textwrap
        if not shutil.which('bash') or not shutil.which('git'):
            self.skipTest('bash and git required')
        source = (WORKFLOW_DIR / 'tcg-static-data-refresh.yml').read_text(encoding='utf-8')
        start = source.index('          data_changed=false')
        stop = source.index('          integrity_refresh=false', start)
        end = source.index('          if git diff --cached --quiet; then', stop)
        final_stop = source.index('      - name: Commit validated static data candidate', end)
        guard = textwrap.dedent(source[start:stop])
        final = textwrap.dedent(source[end:final_stop])
        wrapper = r'''
git() {
  if [[ "$*" == 'diff --cached --quiet' ]]; then
    cached_calls=$((cached_calls+1))
    if [[ "$MODE" == cached-first && "$cached_calls" == 1 ]] || [[ "$MODE" == cached-final && "$cached_calls" == 2 ]]; then return 128; fi
  fi
  if [[ "$*" == 'diff --name-only -z' ]]; then
    if [[ "$MODE" == list-error ]]; then return 128; fi
    if [[ "$MODE" == list-partial ]]; then printf '%s\0' "$DRIFT"; return 128; fi
  fi
  command git "$@"
}
cached_calls=0
integrity_refresh=false
'''
        cases = (
            ('clean', 'normal', False, False, 0, b'base', 'changed=false'),
            ('staged', 'normal', False, True, 0, b'base', 'changed=true'),
            ('dirty-name', 'normal', True, False, 0, b'base', 'changed=false'),
            ('first-error', 'cached-first', True, False, 128, b'dirty', ''),
            ('final-error', 'cached-final', False, True, 128, b'base', ''),
            ('list-error', 'list-error', True, False, 128, b'dirty', ''),
            ('partial-error', 'list-partial', True, False, 128, b'dirty', ''),
        )
        for case, mode, dirty, staged, expected, expected_drift, marker in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                def git(*args):
                    return subprocess.run(['git', *args], cwd=root, check=True,
                                          capture_output=True).stdout
                git('init')
                git('config', 'user.name', 'Test')
                git('config', 'user.email', 'test@example.invalid')
                drift = root / 'runtime space\nfile'
                data = root / 'market_prices.json'
                drift.write_bytes(b'base')
                data.write_bytes(b'base')
                git('add', '--', drift.name, data.name)
                git('commit', '-m', 'base')
                if dirty:
                    drift.write_bytes(b'dirty')
                if staged:
                    data.write_bytes(b'new')
                    git('add', '--', data.name)
                index = git('ls-files', '--stage')
                output = root / 'output'
                output.touch()
                result = subprocess.run(
                    ['bash', '-euo', 'pipefail', '-c', wrapper + guard + final],
                    cwd=root, env={**os.environ, 'MODE': mode, 'DRIFT': drift.name,
                                   'GITHUB_OUTPUT': str(output), 'TMPDIR': tmp},
                    capture_output=True, timeout=10)
                self.assertEqual(expected, result.returncode, result.stderr)
                self.assertEqual(expected_drift, drift.read_bytes())
                self.assertEqual(index, git('ls-files', '--stage'))
                self.assertEqual([], list(root.glob('tmp.*')))
                if marker:
                    self.assertIn(marker, output.read_text())
                else:
                    self.assertEqual('', output.read_text())

    def test_publisher_rejects_noncurrent_or_empty_candidate(self):
        text = HELPER.read_text(encoding='utf-8')
        self.assertIn('run_base_sha', text)
        self.assertIn('current_main_sha', text)
        self.assertIn('NO_CANDIDATE_COMMIT', text)
        self.assertIn('git merge-base --is-ancestor', text)

    def test_safety_writer_has_no_pr_or_wildcard_write_trigger(self):
        text = SAFETY_WORKFLOW.read_text(encoding='utf-8')
        trigger = text.split('\npermissions:', 1)[0]
        self.assertNotIn('pull_request:', trigger)
        self.assertIn('fix/remove-direct-main-publishers-v363-final', trigger)
        self.assertNotIn("'fix/**'", trigger)
        self.assertNotIn('fix/**', trigger)
        self.assertIn("github.ref == 'refs/heads/fix/remove-direct-main-publishers-v363-final'", text)

    def test_manifest_reconciler_restores_timestamp_only_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            before = root / 'before.json'
            after = root / 'after.json'
            base = {
                'version': 2,
                'engine': 'test',
                'generated_at': '2026-09-30T00:00:00Z',
                'files': {'a.py': {'sha256': 'abc', 'bytes': 1}},
                'mutable_json': {},
                'policy': {'generated_code_auto_applied': False},
            }
            rebuilt = dict(base)
            rebuilt['generated_at'] = '2026-09-30T00:01:00Z'
            before.write_text(json.dumps(base), encoding='utf-8')
            after.write_text(json.dumps(rebuilt), encoding='utf-8')
            proc = subprocess.run(
                ['python', str(MANIFEST_RECONCILER), str(before), str(after)],
                check=True,
                text=True,
                capture_output=True,
            )
            self.assertIn('MANIFEST_SEMANTIC_NOOP_RESTORED', proc.stdout)
            self.assertEqual(base, json.loads(after.read_text(encoding='utf-8')))

            changed = dict(rebuilt)
            changed['files'] = {'a.py': {'sha256': 'def', 'bytes': 1}}
            after.write_text(json.dumps(changed), encoding='utf-8')
            proc = subprocess.run(
                ['python', str(MANIFEST_RECONCILER), str(before), str(after)],
                check=True,
                text=True,
                capture_output=True,
            )
            self.assertIn('MANIFEST_SEMANTIC_CHANGE_RETAINED', proc.stdout)
            self.assertEqual(changed, json.loads(after.read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
