"""Bind the final freshness gate to exact existing feature/promo source proofs."""
import hashlib
import json
from pathlib import Path

from execution.git_validation_cache import head_validation_request
from execution.successor_git_reads_20261122 import read

ROOT = Path(__file__).resolve().parents[1]
ALIGN = '.github/workflows/tablet-gpt-tcg-grader-main-alignment.yml'
EXPECTED = {
    'base': '4840095ce85f62e1c40fb1b059699d74c76fae1e',
    'candidate': 'd858e02214a18efc81a35f8fad274086ef465d90',
    'before': {
        ALIGN: {'sha256': '2615990f495e7da1e850db311f2f207cc1b405baf5ec7f6125cd63c268afad17', 'bytes': 25082},
        'integrity_manifest.json': {'sha256': '5831a25dc461a38d467a15b00f1043af5ddbdf9503b924ed90e3aecac21cef08', 'bytes': 328666},
    },
    'files': {
        ALIGN: {'sha256': '755a1f64ea87fcb188b984df22c647048b2e09934d680fc567c17b5f72e26047', 'bytes': 25092},
        'integrity_manifest.json': {'sha256': 'a0ea5f2c0ff1b78b3704d02625f21ee8950685a4c96648cceb6beec02bf5e2dc', 'bytes': 328666},
    },
}
EDITS = (
    (b'          # Reuse that proof rather than excluding a watched path or minting a\n',
     b'          # Reuse exact feature/promo proofs without excluding a watched path or minting a\n'),
    (b"                  and set(relevant) == expected_watched | {'update_promo_events.py'}):\n",
     b'                  and expected_watched.issubset(set(relevant))):\n'),
    (b"                  if post == ['update_promo_events.py']:\n",
     b'                  if post and set(relevant) == expected_watched | set(post):\n'),
)


def freshness_bytes(original):
    for old, new in EDITS:
        assert original.count(old) == 1, 'unexpected freshness branch boundary'
        original = original.replace(old, new, 1)
    return original


def _git(*args):
    return read(ROOT, '--no-replace-objects', *args)


def _pin(raw, pin):
    assert len(raw) == pin['bytes'] and hashlib.sha256(raw).hexdigest() == pin['sha256']
    return raw


def _regular(name):
    target = ROOT / name
    for part in (target, *target.parents):
        assert not part.is_symlink(), 'linked freshness proof path'
        if part == ROOT:
            break
    assert target.is_file(), 'missing freshness proof path'
    return target


@head_validation_request(share_objects=True)
def validate_freshness_gate():
    e = EXPECTED
    base, candidate = e['base'], e['candidate']
    paths = {ALIGN, 'integrity_manifest.json'}
    assert set(e['before']) == set(e['files']) == paths, 'unreviewed freshness inventory'
    assert _git('rev-list', '--parents', '-n', '1', candidate).decode().split() == [candidate, base]
    _git('merge-base', '--is-ancestor', candidate, 'HEAD')
    assert _git('diff', '--no-renames', '--name-only', '-z', base, candidate).decode().split('\0') == sorted(paths) + ['']
    before = {n: _pin(_git('show', base + ':' + n), p) for n, p in e['before'].items()}
    after = {n: _pin(_git('show', candidate + ':' + n), p) for n, p in e['files'].items()}
    assert after[ALIGN] == freshness_bytes(before[ALIGN]), 'non-freshness workflow edit'
    old, new = (json.loads(values['integrity_manifest.json']) for values in (before, after))
    old['files'][ALIGN] = e['files'][ALIGN]
    assert old == new, 'unexpected freshness manifest delta'
    manifest_raw = _regular('integrity_manifest.json').read_bytes()
    assert manifest_raw == _git('show', 'HEAD:integrity_manifest.json'), 'uncommitted freshness manifest'
    for ref in (base, candidate, 'HEAD'):
        for name in paths:
            assert _git('ls-tree', '-z', ref, '--', name).startswith(b'100644 blob '), 'non-regular freshness source'
    assert _regular(ALIGN).read_bytes() == after[ALIGN] == _git('show', 'HEAD:' + ALIGN)
    assert json.loads(manifest_raw)['files'][ALIGN] == e['files'][ALIGN]
    return after[ALIGN]


def reviewed_freshness_gate_file(name, prior, *, repo):
    assert Path(repo).resolve() == ROOT, 'cross-checkout freshness proof borrowing'
    assert name == ALIGN, 'unreviewed freshness path'
    _pin(prior, EXPECTED['before'][ALIGN])
    return validate_freshness_gate()
