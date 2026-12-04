"""CI fan-out preserves every isolated root test and the final required gate."""
import collections,json,subprocess,unittest
from pathlib import Path
import yaml

# Register the relocated regression suite in both existing full gates.
from execution.tests.test_git_batch_evidence_20261124 import TestBatch
from execution.tests.test_ci_capacity_successor_20261124 import CapacitySuccessorTests
from execution.tests.test_installer_lock_successor import InstallerSuccessorTests
from execution.tests.test_installer_lock_runtime_20261124 import InstallerLockRuntimeTests
from execution.tests.test_installer_ignore_successor import InstallerIgnoreSuccessorTests
from execution.tests.test_installer_ignore_runtime_20261124 import InstallerIgnoreRuntimeTests
from execution.tests.test_runtime_qa_successor import RuntimeQASuccessorTests
from execution.tests.test_installer_runtime_successor import RuntimeSuccessorTests
from execution.tests.test_installer_runtime_guard_20261125 import InstallerRuntimeGuardTests
from execution.tests.test_installer_test_successor import InstallerTestSuccessorTests
from execution.tests.test_retention_future_marker_20261125 import Tests as RetentionFutureMarkerTests
from execution.tests.test_retention_future_marker_successor_20261125 import RetentionFutureMarkerSuccessorTests
from execution.tests.test_tablet_sync_successor_v1035 import TabletSyncV1035Tests
from execution.tests.test_tablet_sync_successor_v1036 import TabletSyncV1036Tests
from execution.ci_capacity_successor import validate_capacity, ALIGN, EXHAUSTIVE, V1025

ROOT=Path(__file__).resolve().parents[1]

class ExhaustiveRegressionShardsTests(unittest.TestCase):
    def workflow(self):
        return yaml.safe_load(validate_capacity()[EXHAUSTIVE])

    def test_current_capacity_and_exact_partitions(self):
        validate_capacity()
        for path,job in ((EXHAUSTIVE,'root_regressions'),(ALIGN,'sync-generations')):
            worker=yaml.safe_load((ROOT/path).read_text())['jobs'][job]
            shards=worker['strategy']['matrix']['shard']
            self.assertEqual(list(range(16)),shards)
            self.assertEqual(120,worker['timeout-minutes'])
            self.assertIs(False,worker['strategy']['fail-fast'])
            pattern='test_tablet_gpt_tcg_grader_sync_v*.py' if path==ALIGN else 'test_*.py'
            names=sorted(ROOT.glob(pattern),key=lambda p:int(p.stem.rsplit('v',1)[1]) if path==ALIGN else p.name)
            groups=[names[i::16] for i in shards]
            self.assertTrue(all(groups))
            self.assertEqual(collections.Counter(names),collections.Counter(p for group in groups for p in group))

    def test_v1025_worker_margin_preserves_final_gate(self):
        jobs=yaml.safe_load((ROOT/V1025).read_text())['jobs']
        for name, shard_count in (('root_regressions',16),('sync_generations',17)):
            self.assertEqual(120,jobs[name]['timeout-minutes'])
            self.assertEqual(list(range(shard_count)),jobs[name]['strategy']['matrix']['shard'])
            self.assertIs(False,jobs[name]['strategy']['fail-fast'])
        gate=jobs['full_gate']
        self.assertEqual(45,gate['timeout-minutes'])
        self.assertEqual(['root_regressions','sync_generations'],gate['needs'])
        self.assertEqual('${{ always() }}',gate['if'])
        self.assertEqual('${{ needs.root_regressions.result }}',gate['steps'][0]['env']['ROOT_RESULT'])
        self.assertEqual('${{ needs.sync_generations.result }}',gate['steps'][0]['env']['SYNC_RESULT'])
        self.assertEqual(['test "$ROOT_RESULT" = success','test "$SYNC_RESULT" = success'],
                         gate['steps'][0]['run'].strip().splitlines())

    def test_v1023_timeout_successor_preserves_exact_historical_contract(self):
        import hashlib
        path = '.github/workflows/v1023-isolated-slow-sync.yml'
        base = '0315723906ee59555216eb5e6366f6c3be98bd55'
        successor = '543b99606d6cf143e61032ba9fdd9e3dd4d63077'
        def git(*args):
            return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT)
        self.assertEqual([successor, base], git('rev-list', '--parents', '-n', '1', successor).decode().split())
        git('merge-base', '--is-ancestor', successor, 'HEAD')
        original = git('show', base + ':' + path)
        self.assertEqual('13690d6a40f592ffc308cbf6ecafa8de07ad27a370f9533b47093566f9c056f7', hashlib.sha256(original).hexdigest())
        old_timeout = b'    timeout-minutes: 25\n'
        old_matrix = b'        version: [370, 374]\n'
        self.assertEqual(1, original.count(old_timeout))
        self.assertEqual(1, original.count(old_matrix))
        expected = original.replace(old_timeout, b'    timeout-minutes: ${{ matrix.timeout_minutes }}\n')
        expected = expected.replace(old_matrix, b'        include:\n          - version: 370\n            timeout_minutes: 40\n          - version: 374\n            timeout_minutes: 25\n')
        self.assertEqual('5057a4b092b0342270d5a8141236a7a3d2e29eddcf8ab1046373344a76be24d4', hashlib.sha256(expected).hexdigest())
        self.assertEqual(expected, git('show', successor + ':' + path))
        from execution.ci_worker_budget_successor_20261204 import reviewed_worker_budget_file
        expected_current = reviewed_worker_budget_file(path, expected, repo=ROOT)
        self.assertEqual(expected_current, git('show', 'HEAD:' + path))
        self.assertFalse((ROOT / path).is_symlink())
        self.assertEqual(expected_current, (ROOT / path).read_bytes())
        pin = json.loads((ROOT / 'integrity_manifest.json').read_text(encoding='utf-8'))['files'][path]
        self.assertEqual({'sha256': hashlib.sha256(expected_current).hexdigest(), 'bytes': len(expected_current)}, pin)

    def test_partition_covers_every_tracked_root_module_once(self):
        job=self.workflow()['jobs']['root_regressions']
        shards=job['strategy']['matrix']['shard']
        self.assertEqual([0,1,2,3],shards);self.assertIs(job['strategy']['fail-fast'],False)
        names=sorted(p for p in subprocess.check_output(['git','ls-files'],cwd=ROOT,text=True).splitlines() if '/' not in p and p.startswith('test_') and p.endswith('.py'))
        self.assertGreater(len(names),400)
        counts=collections.Counter(p for shard in shards for index,p in enumerate(names) if index%len(shards)==shard)
        self.assertEqual(set(names),set(counts));self.assertEqual({1},set(counts.values()))
        step=next(x for x in job['steps'] if x.get('name','').startswith('Run root production'))
        script=step['run']
        for token in ('for file in test_*.py; do','owner=$((index % shard_count))','index=$((index+1))','[ "$owner" -eq "$shard" ] || continue','python -m unittest discover -v -s . -p "$file"','python selfrefine_standalone_test_runner.py "$file"','if [ "$failed_count" -ne 0 ]; then exit 1; fi'):
            self.assertIn(token,script)
        self.assertLess(script.index('index=$((index+1))'),script.index('[ "$owner" -eq "$shard" ] || continue'))
        self.assertEqual(25,job['timeout-minutes'])

    def test_final_gate_requires_every_shard_and_preserves_nested_and_runtime_checks(self):
        job=self.workflow()['jobs']['exhaustive']
        self.assertEqual(['root_regressions'],job['needs']);self.assertEqual('${{ always() }}',job['if'])
        gate=job['steps'][0]
        self.assertEqual('${{ needs.root_regressions.result }}',gate['env']['ROOT_SHARDS_RESULT'])
        self.assertEqual('test "$ROOT_SHARDS_RESULT" = success',gate['run'])
        self.assertEqual('Exhaustive SELFREFINE Guard',job['name']);self.assertEqual(25,job['timeout-minutes'])
        scripts='\n'.join(s.get('run','') for s in job['steps'])
        for command in ('python -m unittest discover -v -s instagram_tcg_content', 'python verify_all.py','TCG_FINAL_SKIP_HEAD_MATCH=1 bash VERIFY_TABLET_FINAL.sh','python security_self_audit.py --fail-on medium','python main_selfrefine_gate.py'):
            self.assertIn(command,scripts)
        from verify_critical_feature_matrix_v25 import verify
        self.assertEqual([],verify()['failures'])
