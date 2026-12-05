"""Exact capacity-only successor. Historical commits and live bytes are checked separately."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIGN = '.github/workflows/tablet-gpt-tcg-grader-main-alignment.yml'
EXHAUSTIVE = '.github/workflows/exhaustive-selfrefine-guard.yml'
BASE = '0434b7aa550db80a6ae297f120b7d2b851ccedd8'
CANDIDATE = '215c39b5878cdcb34a1994789ae9f58bf769114d'
V1025 = '.github/workflows/v1025-full-coverage-successor.yml'
MARGIN_BASE = '67e196483e1bae756231e52812f324278ebd2436'
MARGIN_CANDIDATE = '873849fa07fb4a8977998b578f1b3ac94d0b85e6'
V1025_BASE_HASH = 'f3b4940ea35d87b00b1cb5695168618a02b1410a58973a4f3e1052883803dfef'
BASE_HASHES = {
    ALIGN: '00000c8f9c1495fd1d1f2e316658ab2e082e30889d8249c1b290d57ea6079701',
    EXHAUSTIVE: 'a629a6d455591be263fbe3b97a4a00f8e44f2fcd61b42f78df428aaaaa921aa6',
}
# Append-only V1040 final freshness proof; historical capacity/margin pins stay fixed.
FRESHNESS_BASE = 'f6a048a1f9e3eb3e17316f7d3ef01b2d12cd5630'
FRESHNESS_CANDIDATE = '6f220ce07adb01134d96f68a537b65c3b121dea1'
FRESHNESS_OLD = '7b43d7e4f26e88b4fa87f5de623b8edb999096679a16ef257f52d65e69ac9429'
FRESHNESS_NEW = '79a13b9976c57e1bbf062e05329769237bbcbb968aef8a5ef9c4e1abd3a55bee'
FRESHNESS_BLOB = '517933c75d6c95d3a6e889f5f0e02562de3ec32f'
# Append-only V1040 workload partition successor; historical pins remain immutable.
PARTITION_BASE = '45a0833ee59b91f4bf45304ced32cad08b08ca8d'
PARTITION_CANDIDATE = '563212002c58110d305b0031b9c815e499dfccc4'
PARTITION_HELPER = 'execution/ci_capacity_successor.py'
PARTITION_TEST = 'tests/test_v1031_successor_main_push.py'
PARTITION_MARKER = (b'# V1040 exact sync capacity partition: '
                    b'preserve all original assignments except V372.\n')
PARTITION_PINS = {
    V1025: (
        'e94c0f6373e2f070d6af8da3e10f5a18126624834f7066cec918dafcc631e4f5',
        '713d2cc09898066577759e1201fe27e0adeeb37948992642a3d89aba146fc788',
        '59ea5a71668366149f72e4340f7968f7f92033c2'),
    PARTITION_HELPER: (
        'c16af00b33fcaafcd267663934c3e4dbce13e3435680fee3c504d7d4230536bb',
        'e7f6c8aca4cd9b8655de71cc868978494645143ebe7d9dfc8d5cd0e763637ec0',
        'd8291072e2d8b7c579c132079519c80e1a93cc4f'),
    PARTITION_TEST: (
        '338355829826a77b17ed23c8e5400bb18f783b05efc2aa38ad2d240ddbb7a416',
        '568eae7a4b934cb6ca619d91cd01a0fd5ff99ad4888aa935a7abb49af2c436b5',
        '13ab50e534750e2ca8f53333dfc45e28f0a00be5'),
}
MATRIX = b'        shard: [' + b', '.join(str(i).encode() for i in range(16)) + b']\n'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


# V1040 exact sync capacity partition: preserve all original assignments except V372.
def partition_sync_generations(names):
    from collections import Counter
    names = [str(name) for name in names]
    pattern = re.compile(r'test_tablet_gpt_tcg_grader_sync_v([0-9]+)\.py')
    matches = [pattern.fullmatch(name) for name in names]
    if not all(matches):
        raise ValueError('invalid sync generation filename')
    versions = [int(m.group(1)) for m in matches]
    if len(set(versions)) != len(versions):
        raise ValueError('duplicate sync generation')
    tests = [name for _, name in sorted(zip(versions, names))]
    groups = [tests[i::16] for i in range(16)]
    heavy = 'test_tablet_gpt_tcg_grader_sync_v372.py'
    if tests.count(heavy) != 1:
        raise ValueError('missing exact V372 test module')
    groups = [[name for name in group if name != heavy] for group in groups] + [[heavy]]
    if not all(groups) or Counter(name for group in groups for name in group) != Counter(tests):
        raise ValueError('incomplete sync partition')
    return groups


def sync_inventory(root):
    root = Path(root)
    raw = subprocess.check_output(['git', '--no-replace-objects', 'ls-files', '-z', '--',
                                   'test_tablet_gpt_tcg_grader_sync_v*.py'], cwd=root, timeout=30)
    tracked = [name for name in raw.decode('utf-8').split('\0') if name and '/' not in name]
    found = list(root.glob('test_tablet_gpt_tcg_grader_sync_v*.py'))
    if set(tracked) != {p.name for p in found} or any(not p.is_file() or p.is_symlink() for p in found):
        raise ValueError('sync inventory differs from tracked regular files')
    return tracked


def capacity_bytes(path, original):
    require(path in BASE_HASHES, 'unknown capacity path')
    boundary = b'  alignment:\n' if path == ALIGN else b'  exhaustive:\n'
    require(original.count(boundary) == 1, 'unexpected final job boundary')
    before, final = original.split(boundary)
    edits = [(b'        shard: [0, 1, 2, 3]\n', MATRIX)]
    if path == ALIGN:
        edits += [(b'    timeout-minutes: 10\n', b'    timeout-minutes: 45\n'),
                  (b'across four shards\n', b'across sixteen shards\n'),
                  (b'groups = [tests[i::4] for i in range(4)]\n', b'groups = [tests[i::16] for i in range(16)]\n')]
    else:
        edits += [(b'    timeout-minutes: 25\n', b'    timeout-minutes: 45\n'),
                  (b'          shard_count=4\n', b'          shard_count=16\n')]
    for old, new in edits:
        require(before.count(old) == 1, 'unexpected historical capacity token')
        before = before.replace(old, new, 1)
    return before + boundary + final


def margin_bytes(path, original):
    require(path in (*BASE_HASHES, V1025), 'unknown margin path')
    boundary = (b'  alignment:\n' if path == ALIGN else
                b'  exhaustive:\n' if path == EXHAUSTIVE else b'  full_gate:\n')
    require(original.count(boundary) == 1, 'unexpected final job boundary')
    before, final = original.split(boundary)
    old, count = (b'    timeout-minutes: 35\n', 2) if path == V1025 else (b'    timeout-minutes: 45\n', 1)
    require(before.count(old) == count, 'unexpected margin timeout token')
    return before.replace(old, b'    timeout-minutes: 75\n') + boundary + final


def _freshness_bytes(original, updated, old_pin, new_pin):
    """Permit only the pinned insertion before the original stale rejection."""
    require(hashlib.sha256(original).hexdigest() == old_pin, 'freshness baseline pin')
    require(hashlib.sha256(updated).hexdigest() == new_pin, 'freshness candidate pin')
    start = b'          # V1039 already has an immutable, exact V1040 promo-date successor proof.\n'
    end = b"          if relevant:\n              print('TABLET_GPT_SYNC_STALE', flush=True)"
    require(updated.count(start) == updated.count(end) == original.count(end) == 1,
            'freshness boundary')
    a, z = updated.index(start), updated.index(end)
    require(a < z and updated[:a] + updated[z:] == original, 'non-insertion freshness edit')
    return updated


def _partition_successor(root, git, expected_current, freshness_candidate, partition):
    parent, successor, pins = partition
    manifest = 'integrity_manifest.json'
    require(set(pins) == {V1025, PARTITION_HELPER, PARTITION_TEST}, 'wrong partition pin inventory')
    require(all(re.fullmatch(r'[0-9a-f]{40}', x) for x in (parent, successor, freshness_candidate)),
            'unbound partition commits')
    git('merge-base', '--is-ancestor', freshness_candidate, parent)
    require(git('rev-list', '--parents', '-n', '1', successor).decode().split() == [successor, parent],
            'partition parent mismatch')
    git('merge-base', '--is-ancestor', successor, 'HEAD')
    changed = git('diff', '--no-renames', '--name-only', '-z', parent, successor).decode('utf-8').split('\0')
    require(changed[-1:] == [''] and set(changed[:-1]) == {*pins, manifest}
            and len(changed) == len(pins) + 2, 'unexpected partition paths')
    for name, expected in expected_current.items():
        require(git('show', parent + ':' + name) == expected, 'unreviewed partition baseline')
        if name != V1025:
            require(git('show', successor + ':' + name) == expected, 'unreviewed other workflow')
    old_manifest = json.loads(git('show', parent + ':' + manifest))
    new_manifest = json.loads(git('show', successor + ':' + manifest))
    wanted = dict(old_manifest, files=dict(old_manifest['files']))
    for name, (old_pin, new_pin, blob) in pins.items():
        for ref in (parent, successor, 'HEAD'):
            require(git('ls-tree', ref, '--', name).startswith(b'100644 blob '), 'unexpected partition file mode')
        original = git('show', parent + ':' + name)
        updated = git('show', successor + ':' + name)
        require(hashlib.sha256(original).hexdigest() == old_pin, 'partition baseline pin')
        require(hashlib.sha256(updated).hexdigest() == new_pin, 'partition candidate pin')
        require(git('rev-parse', successor + ':' + name).decode().strip() == blob, 'partition blob mismatch')
        require(wanted['files'].get(name) == {'sha256': old_pin, 'bytes': len(original)}, 'partition old manifest pin')
        wanted['files'][name] = {'sha256': new_pin, 'bytes': len(updated)}
        target = root / name
        require(all(not (root / Path(*Path(name).parts[:i])).is_symlink()
                    for i in range(1, len(Path(name).parts) + 1)), 'symlink partition path')
        committed = git('show', 'HEAD:' + name)
        require(target.is_file() and target.read_bytes() == committed, 'partition live/HEAD mismatch')
        if name == PARTITION_HELPER:
            # The verifier itself is extended in the next commit. Pin the exact
            # partition implementation block without a self-referential file hash.
            boundary = b'def capacity_' + b'bytes(path, original):'
            def implementation(data):
                require(data.count(PARTITION_MARKER) == data.count(boundary) == 1,
                        'partition implementation boundary')
                a, z = data.index(PARTITION_MARKER), data.index(boundary)
                require(a < z, 'partition implementation order')
                return data[a:z]
            require(implementation(committed) == implementation(updated), 'unreviewed partition implementation')
        elif name == V1025 and committed != updated:
            from execution.ci_worker_budget_successor_20261204 import reviewed_worker_budget_file
            require(committed == reviewed_worker_budget_file(name, updated, repo=root),
                    'unreviewed worker-budget partition bytes')
        else:
            require(committed == updated, 'unreviewed committed partition bytes')
    require(new_manifest == wanted, 'unexpected partition manifest delta')
    return git('show', successor + ':' + V1025)


def _verify(root, base, candidate, pins, *, margin=None, freshness=None, partition=None):
    root = Path(root).resolve()
    require(set(pins) == set(BASE_HASHES), 'wrong pin inventory')
    require(all(re.fullmatch(r'[0-9a-f]{40}', x) for x in (base, candidate)), 'unbound commit')
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=root, timeout=30)
    require(git('rev-list', '--parents', '-n', '1', candidate).decode().split() == [candidate, base], 'candidate parent mismatch')
    git('merge-base', '--is-ancestor', candidate, 'HEAD')
    changed = git('diff', '--no-renames', '--name-only', '-z', base, candidate).decode('utf-8').split('\0')
    require(changed[-1:] == [''] and set(changed[:-1]) == set(pins) and len(changed) == len(pins)+1, 'unexpected candidate paths')
    originals = {}
    expected_current = {}
    for name, digest in pins.items():
        for ref in (base, candidate, 'HEAD'):
            require(git('ls-tree', ref, '--', name).startswith(b'100644 blob '), 'unexpected workflow mode')
        original = git('show', base + ':' + name)
        require(hashlib.sha256(original).hexdigest() == digest, 'historical workflow pin mismatch')
        expected = capacity_bytes(name, original)
        require(git('show', candidate + ':' + name) == expected, 'non-capacity candidate edit')
        expected_current[name] = expected
        originals[name] = original
    if margin is not None:
        parent, successor, v1025_pin = margin
        require(all(re.fullmatch(r'[0-9a-f]{40}', x) for x in (parent, successor)), 'unbound margin commit')
        git('merge-base', '--is-ancestor', candidate, parent)
        require(git('rev-list', '--parents', '-n', '1', successor).decode().split() == [successor, parent], 'margin parent mismatch')
        git('merge-base', '--is-ancestor', successor, 'HEAD')
        changed = git('diff', '--no-renames', '--name-only', '-z', parent, successor).decode('utf-8').split('\0')
        require(changed[-1:] == [''] and set(changed[:-1]) == {*pins, V1025} and len(changed) == 4, 'unexpected margin paths')
        original_v1025 = git('show', parent + ':' + V1025)
        require(hashlib.sha256(original_v1025).hexdigest() == v1025_pin, 'historical V1025 workflow pin mismatch')
        expected_current[V1025] = original_v1025
        for name, expected in expected_current.items():
            for ref in (parent, successor, 'HEAD'):
                require(git('ls-tree', ref, '--', name).startswith(b'100644 blob '), 'unexpected margin workflow mode')
            require(git('show', parent + ':' + name) == expected, 'unreviewed intermediate workflow bytes')
            updated = margin_bytes(name, expected)
            require(git('show', successor + ':' + name) == updated, 'non-margin candidate edit')
            expected_current[name] = updated
    if freshness is not None:
        parent, successor, old_pin, new_pin, blob = freshness
        require(margin is not None, 'freshness requires margin lineage')
        require(all(re.fullmatch(r'[0-9a-f]{40}', x) for x in (parent, successor, blob)),
                'unbound freshness commit')
        git('merge-base', '--is-ancestor', margin[1], parent)
        require(git('rev-list', '--parents', '-n', '1', successor).decode().split() ==
                [successor, parent], 'freshness parent mismatch')
        git('merge-base', '--is-ancestor', successor, 'HEAD')
        changed = git('diff', '--no-renames', '--name-only', '-z', parent, successor).decode().split('\0')
        require(changed[-1:] == [''] and set(changed[:-1]) == {ALIGN, 'integrity_manifest.json'}
                and len(changed) == 3, 'unexpected freshness paths')
        for name, expected in expected_current.items():
            require(git('show', parent + ':' + name) == expected, 'unreviewed freshness baseline')
            for revision in (parent, successor, 'HEAD'):
                require(git('ls-tree', revision, '--', name).startswith(b'100644 blob '),
                        'unexpected freshness workflow mode')
        updated = git('show', successor + ':' + ALIGN)
        require(git('rev-parse', successor + ':' + ALIGN).decode().strip() == blob,
                'freshness blob mismatch')
        expected_current[ALIGN] = _freshness_bytes(expected_current[ALIGN], updated, old_pin, new_pin)
        require(git('show', successor + ':' + EXHAUSTIVE) == expected_current[EXHAUSTIVE]
                and git('show', successor + ':' + V1025) == expected_current[V1025],
                'unreviewed other workflow')
    if partition is not None:
        require(freshness is not None, 'partition requires freshness lineage')
        expected_current[V1025] = _partition_successor(root, git, expected_current, freshness[1], partition)
    for name, expected in expected_current.items():
        target = root / name
        require(all(not (root / Path(*Path(name).parts[:i])).is_symlink() for i in range(1,len(Path(name).parts)+1)), 'symlink workflow path')
        if target.is_file() and target.read_bytes() != expected:
            from execution.ci_worker_budget_successor_20261204 import reviewed_worker_budget_file
            expected = reviewed_worker_budget_file(name, expected, repo=root)
        require(target.is_file() and target.read_bytes() == expected, 'unreviewed live workflow bytes')
        require(git('show', 'HEAD:' + name) == expected, 'unreviewed committed workflow bytes')
    return originals


def validate_capacity():
    """Return historical bytes only after proving exact successor and current live files."""
    return _verify(ROOT, BASE, CANDIDATE, BASE_HASHES,
                   margin=(MARGIN_BASE, MARGIN_CANDIDATE, V1025_BASE_HASH),
                   freshness=(FRESHNESS_BASE, FRESHNESS_CANDIDATE, FRESHNESS_OLD,
                              FRESHNESS_NEW, FRESHNESS_BLOB),
                   partition=(PARTITION_BASE, PARTITION_CANDIDATE, PARTITION_PINS))
