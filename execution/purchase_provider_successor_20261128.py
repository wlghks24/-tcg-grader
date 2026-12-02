"""Exact reviewed purchase/provider descendant. Historical pins remain immutable.

Source review only, not CI, publish, device or learning approval.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess

from execution.git_validation_cache import head_validation_request
from execution.successor_git_reads_20261122 import read, immutable_source_evidence

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = json.loads(r'''{"baseline_commit":"e74ce63f9762109f9c0cd9b6d6e9cef3e0fc23c4","candidate_commit":"dde114c247f33921c703382a0a73e5304f1d435b","baseline":{"grading_company_watch.py":{"blob":"c47318b9ec5b39bc9f04688605c5fdfa580e04e5","sha256":"992eb6c302978308265f883f6d879e2f67c6364c0d5be2223c602640cfbcfcec","bytes":24628},"grading_company_watch_resilient.py":{"blob":"0352fbb6436f87e3d076596ea32a16e52a3ed2aa","sha256":"cb6df5de0b3301d7e59bc58b242ddcbc0c9a918ebd0c5849d46e8f579e5a0d10","bytes":18169},"update_purchase_sources.py":{"blob":"ed9cd0cd5f64d8bdeacbd163587da806a422d4a7","sha256":"1c0d9540f95d7c73315e46a99c1a22a04e7dbbf8574a3887dd9544b353a6c387","bytes":35428}},"files":{"grading_company_watch.py":{"blob":"c16d9baf56909af9030dca3cda83d85c7ec6d23e","sha256":"fa34030989e8a2a9815997f2ef235a350f5c4514f5b199497dbb9f3546def788","bytes":25114},"grading_company_watch_resilient.py":{"blob":"b84523c6d6a9b2924e5fc826ded862f38e0d8903","sha256":"8deea8d4fb3694b939369a711aa78199581ca061f6517d5ee5ec5d2d95d06a35","bytes":18632},"update_purchase_sources.py":{"blob":"a69731dce8dcc005a18c06ef52cca1d5bfb092f1","sha256":"9a526690f2116405b89f54e42983aaffbf718ec63435d0fa939e78a6df2ca142","bytes":36675},"execution/tests/test_purchase_provider_boundary_20261128.py":{"blob":"27cd50e32f0c3394dd4445b4d708007e07367260","sha256":"3d8a864f869a277d7ee654a303da278e3e149cd7dd9f19722ce66a3136969911","bytes":3892},"integrity_manifest.json":{"blob":"e931dc7377b9112280263dbf4442dbc636096184","sha256":"95ef42ea0574aeb72e68da5c9be22452ff6c78534851de3f1dffa815837fa284","bytes":324635}}}''')
# Separate immutable input-recovery transition; never replace the older pins.
FOLLOWUP = json.loads(r'''{"baseline_commit":"6b2ffadb4036285b8d1b18806f7a177eb686529a","candidate_commit":"03c08f3145a5094e539884e0ea4feb7662817275","baseline":{"update_purchase_sources.py":{"blob":"a69731dce8dcc005a18c06ef52cca1d5bfb092f1","sha256":"9a526690f2116405b89f54e42983aaffbf718ec63435d0fa939e78a6df2ca142","bytes":36675},"test_tablet_gpt_tcg_grader_sync_v562.py":{"blob":"3230fefe445bc28d47ca66c258ce037d4263323f","sha256":"846e67628ac37d9889b1c832f43323a84b15c764ded1630fbcc61e7f8c16d84b","bytes":3558}},"files":{"integrity_manifest.json":{"blob":"ba18232e7f4b2b48b45c04302cb28dfb1cc1dad4","sha256":"4908dfcaa2b0d093fe765a93eb79996807bd45bfb748ba2c82e0457bcdb33b4b","bytes":325163},"update_purchase_sources.py":{"blob":"d0735836abd00e55d31f1b2e2de804f1acf06f33","sha256":"0052e38b22da417811a1d5391c9ccf9449c58509528f264587b53813c831ce22","bytes":37289},"execution/tests/test_purchase_input_recovery_20261129.py":{"blob":"5e2d3894cbc72d96d84ef886edb0dfe623ad0f2d","sha256":"1b84cedd60d8e641d0cce561519fbe80a2feffe2ea25c91d469ccf9be2c78f8e","bytes":2412},"test_tablet_gpt_tcg_grader_sync_v562.py":{"blob":"f0572f4a555aeb8a0a2d4ee8ccf7f0ebfd2ea03c","sha256":"03a234bea9fca026737b310fe202e2d6d75318cac9f2f1f586f39cc5b98f8265","bytes":3926}}}''')
# Append-only exact TAG parser successor; preserve both previous proof inventories.
TAG_FOLLOWUP = json.loads(r'''{"baseline_commit":"f6a048a1f9e3eb3e17316f7d3ef01b2d12cd5630","candidate_commit":"bb700b16388f2b0193594acfa999a6677e6282e8","baseline":{"grading_company_watch.py":{"blob":"c16d9baf56909af9030dca3cda83d85c7ec6d23e","sha256":"fa34030989e8a2a9815997f2ef235a350f5c4514f5b199497dbb9f3546def788","bytes":25114},"test_grading_company_watch_v215.py":{"blob":"cf53d8c31bbcd67c7b76227cdd25b156104aea08","sha256":"d54c61847df9605d4f63a8388e4e83a20c8ddcd211c3d4405546e1636f8367fa","bytes":10723}},"files":{"grading_company_watch.py":{"blob":"d4fbc049a055eff0cd0de43735759c95bb7d7d8d","sha256":"80108c3bb52f05bdbfae9a61bb63d2aace069a2c9f3834c903372dfaa907c5b3","bytes":28162},"test_grading_company_watch_v215.py":{"blob":"2c65c66208c4dc47911814a2daa9d8042f69f34e","sha256":"a524a7840257510038b23543a0ef1ab319b1f4aaba6fe2b1dc63b32b17d4a66a","bytes":14870},"integrity_manifest.json":{"blob":"f61ae9c53b1d58bd0763edf04423cdbb8cbdb724","sha256":"357bada61aff2feb4767f47449a56db287afe5eff153dbc3999aa27524451b43","bytes":326584}}}''')
TAG_INTEGRATION = '1029aa267e7f88550e268d3357abcc00fbd35450'
TAG_INTEGRATION_BASE = 'aea22df21c434d384053060a9343d91819755c15'
# Preserve the exact TAG parser proof and append the observed navigation repair.
NAVIGATION_FOLLOWUP = json.loads(r'''{"baseline_commit":"ea0095db5211674d16860f8f3d2e1fbc5b5552e0","candidate_commit":"b6bb792f4c38aa1a557cf1a619005667f57e0d21","baseline":{"grading_company_watch.py":{"blob":"d4fbc049a055eff0cd0de43735759c95bb7d7d8d","sha256":"80108c3bb52f05bdbfae9a61bb63d2aace069a2c9f3834c903372dfaa907c5b3","bytes":28162},"test_grading_company_watch_v215.py":{"blob":"2c65c66208c4dc47911814a2daa9d8042f69f34e","sha256":"a524a7840257510038b23543a0ef1ab319b1f4aaba6fe2b1dc63b32b17d4a66a","bytes":14870},"integrity_manifest.json":{"blob":"62ed59ccf923c0970e29fabd5968b9371c0731c6","sha256":"f1ef5a6f97996c3c4ed540b12da1e0635727f641dcaf7b9ec7c654422da79f49","bytes":326946}},"files":{"grading_company_watch.py":{"blob":"06b5e83605a339eb0adcab16b90cc12dc2f39836","sha256":"e0518ba44af3eb8064cc41a18ba57ba45c47e2659004fac83263a259477f1098","bytes":29846},"test_grading_company_watch_v215.py":{"blob":"24d88a45e2c7d74eb930827a8d7a1beede69d99a","sha256":"d08ab2363bde4343a23d3467d98460b716f436ff1d93dd8af44a5ca774dea611","bytes":17283},"integrity_manifest.json":{"blob":"75c9c98c4280ffc6513766fffd7869ec4d76df75","sha256":"a314e00801fe6070e6568ad50cf8a40585616bc0c0baf6f34e6182e419670f33","bytes":326946}}}''')
# Only remove known navigation rows from the original approved V565 snapshot.
# Never treat this cleanup as fresh collection or approval of a later snapshot.
MENU_CLEANUP_FOLLOWUP = json.loads(r'''{"baseline_commit":"a16073fcce4e3cdc8fad4e9c941db2c7bb5be939","candidate_commit":"d3f45a9bb0034ea1be141da8cd119d4edfb7762e","baseline":{"grading_company_watch.py":{"blob":"06b5e83605a339eb0adcab16b90cc12dc2f39836","sha256":"e0518ba44af3eb8064cc41a18ba57ba45c47e2659004fac83263a259477f1098","bytes":29846},"test_grading_company_watch_v215.py":{"blob":"24d88a45e2c7d74eb930827a8d7a1beede69d99a","sha256":"d08ab2363bde4343a23d3467d98460b716f436ff1d93dd8af44a5ca774dea611","bytes":17283},"grading_company_updates.json":{"blob":"ded51b805ac5a248d4ed89fdb0dfd55f54c30251","sha256":"330ba080db4cc2fec44f93fadd3ac2e47228891407bc6eaaa3da7ccaaf7eebae","bytes":55250},"integrity_manifest.json":{"blob":"fa24cfb8159de237d550546b67caaa4ea4abf179","sha256":"86eae4c03b71d9df3a421bee9e350dc4c43ec08532db7e1dd646c6bcbf804a65","bytes":327098}},"files":{"grading_company_watch.py":{"blob":"b019cdfefad9157b22dcaf855e3c5cf6e30edcc4","sha256":"4b7f9ccf569a27029d5ad0a23a48ee065fde8260551ace039279460acc3aba2d","bytes":32856},"test_grading_company_watch_v215.py":{"blob":"0a1c08dd15f31d423154c1b8fec580be813dd187","sha256":"f43da016713b24d7b136068fdf40b67f0357d89d8c3a24a57c8eea47be6f3987","bytes":18222},"grading_company_updates.json":{"blob":"d9c61a36a95a7f4f9b7d8791e89eed0894c8c6c7","sha256":"8a31b4d3ee07886e7adf7a1362b400bbad0fbfe37a4f6c4cfc04157784ba8ee1","bytes":39554},"integrity_manifest.json":{"blob":"926e630bf71dacabdd6efa837a9e8a8e23f80809","sha256":"1f280c856c19722a98ed0ef222d836c8cdecd285c787ba21d931f2db93f09a6d","bytes":327098}}}''')
MENU_CLEANUP_ORIGINAL = 'ec7f551071c77484985e9c1af18b20ae20b36de6'
NAMES = frozenset(EXPECTED['baseline'])
SELF = 'execution/purchase_provider_successor_20261128.py'
TEST = 'execution/tests/test_purchase_provider_successor_20261128.py'


def _live(root, name):
    path = root / name
    assert not root.is_symlink(), name
    for part in (path, *path.parents):
        if part == root:
            break
        assert not part.is_symlink(), name
    assert path.is_file(), name
    return path.read_bytes()


def _git(root, *args):
    raw = read(root, *args)
    if not isinstance(raw, bytes):
        raise ValueError('Git proof requires bytes')
    return raw


def _pinned(root, ref, name, pin):
    entry = ('100644 blob ' + pin['blob'] + '\t' + name + '\0').encode()
    assert _git(root, 'ls-tree', '-z', ref, '--', name) == entry, ('tree', name)
    raw = _git(root, 'show', ref + ':' + name)
    assert len(raw) == pin['bytes'], ('bytes', name)
    assert hashlib.sha256(raw).hexdigest() == pin['sha256'], ('digest', name)
    return raw


def _menu_cleanup_evidence(root, reader, pinned):
    e = MENU_CLEANUP_FOLLOWUP
    name = 'grading_company_updates.json'
    base, candidate = e['baseline_commit'], e['candidate_commit']
    assert root == ROOT
    reader('merge-base', '--is-ancestor', NAVIGATION_FOLLOWUP['candidate_commit'], base)
    reader('merge-base', '--is-ancestor', MENU_CLEANUP_ORIGINAL, base)
    assert reader('rev-list', '--parents', '-n', '1', candidate).decode().split() == [candidate, base]
    assert not reader('diff', '--no-renames', '--name-only', '-z',
                      MENU_CLEANUP_ORIGINAL, base, '--', name)
    historical = pinned(MENU_CLEANUP_ORIGINAL, name, e['baseline'][name])
    assert historical == pinned(base, name, e['baseline'][name])
    for path in ('grading_company_watch.py', 'test_grading_company_watch_v215.py'):
        assert e['baseline'][path] == NAVIGATION_FOLLOWUP['files'][path], path
    rows = immutable_source_evidence(root, e, reader, pinned)
    reader('merge-base', '--is-ancestor', candidate, 'HEAD')
    before = json.loads(pinned(base, 'integrity_manifest.json', e['baseline']['integrity_manifest.json']))
    manifest = json.loads(_live(root, 'integrity_manifest.json'))
    assert _live(root, 'integrity_manifest.json') == reader('show', 'HEAD:integrity_manifest.json')
    for path, pin in e['files'].items():
        if path == 'integrity_manifest.json':
            continue
        entry = {'bytes': pin['bytes'], 'sha256': pin['sha256']}
        before['files'][path] = entry
        assert manifest['files'][path] == entry, path
        assert _live(root, path) == rows[path] == pinned('HEAD', path, pin), path
    assert before == json.loads(rows['integrity_manifest.json']), 'menu cleanup manifest widened'
    # Exact source bytes have now been checked. Recompute the only allowed
    # semantic change, including every source-local announcement list.
    from grading_company_watch import _without_navigation
    old = json.loads(historical)
    old['announcements'] = _without_navigation(old['announcements'])
    for source in old['sources'].values():
        source['announcements'] = _without_navigation(source['announcements'])
    assert old == json.loads(rows[name]), 'menu cleanup altered non-announcement evidence'
    return rows


@head_validation_request(share_objects=True)
def validate_grading_menu_cleanup(*, repo=ROOT):
    root = Path(repo)
    assert root == ROOT
    reader = lambda *args: _git(root, *args)
    pinned = lambda ref, path, pin: _pinned(root, ref, path, pin)
    _menu_cleanup_evidence(root, reader, pinned)
    return MENU_CLEANUP_FOLLOWUP['files']['grading_company_updates.json']['blob']


@head_validation_request(share_objects=True)
def validate_boundary_successor(name, prior_digest, *, repo=ROOT):
    root = Path(repo)
    assert root == ROOT and name in NAMES, 'unreviewed source/root'
    e = EXPECTED
    assert prior_digest == e['baseline'][name]['sha256'], 'incorrect historical digest'
    reader = lambda *args: _git(root, *args)
    pinned = lambda ref, path, pin: _pinned(root, ref, path, pin)
    rows = immutable_source_evidence(root, e, reader, pinned)
    reader('merge-base', '--is-ancestor', e['candidate_commit'], 'HEAD')
    follow = FOLLOWUP
    reader('merge-base', '--is-ancestor', e['candidate_commit'], follow['baseline_commit'])
    assert follow['baseline']['update_purchase_sources.py'] == e['files']['update_purchase_sources.py']
    newer_rows = immutable_source_evidence(root, follow, reader, pinned)
    reader('merge-base', '--is-ancestor', follow['candidate_commit'], 'HEAD')
    tag = TAG_FOLLOWUP
    reader('merge-base', '--is-ancestor', follow['candidate_commit'], tag['baseline_commit'])
    assert tag['baseline']['grading_company_watch.py'] == e['files']['grading_company_watch.py']
    tag_rows = immutable_source_evidence(root, tag, reader, pinned)
    assert reader('rev-list', '--parents', '-n', '1', TAG_INTEGRATION).decode().split() == [
        TAG_INTEGRATION, TAG_INTEGRATION_BASE, tag['candidate_commit']], 'TAG integration parents'
    reader('merge-base', '--is-ancestor', tag['candidate_commit'], 'HEAD')
    reader('merge-base', '--is-ancestor', TAG_INTEGRATION, 'HEAD')
    assert reader('diff', '--no-renames', '--name-only', '-z', TAG_INTEGRATION_BASE,
                  TAG_INTEGRATION).decode().split('\0') == sorted(tag['files']) + [''], 'TAG integration scope'
    for path in tag['baseline']:
        assert pinned(TAG_INTEGRATION_BASE, path, tag['baseline'][path])
        assert pinned(TAG_INTEGRATION, path, tag['files'][path]) == tag_rows[path]
    # The composite manifest must preserve every other entry from the review base.
    before_manifest = json.loads(reader('show', TAG_INTEGRATION_BASE + ':integrity_manifest.json'))
    after_manifest = json.loads(reader('show', TAG_INTEGRATION + ':integrity_manifest.json'))
    for path in tag['baseline']:
        pin = tag['files'][path]
        before_manifest['files'][path] = {'bytes': pin['bytes'], 'sha256': pin['sha256']}
    assert before_manifest == after_manifest, 'TAG integration manifest widened'
    raw_manifest = _live(root, 'integrity_manifest.json')
    assert raw_manifest == reader('show', 'HEAD:integrity_manifest.json'), 'uncommitted manifest'
    manifest = json.loads(raw_manifest)['files']
    current_pins = dict(e['files'])
    current_pins.update(follow['files'])
    current_rows = dict(rows)
    current_rows.update(newer_rows)
    current_pins.update(tag['files'])
    current_rows.update(tag_rows)
    navigation = NAVIGATION_FOLLOWUP
    reader('merge-base', '--is-ancestor', TAG_INTEGRATION, navigation['baseline_commit'])
    assert reader('rev-list', '--parents', '-n', '1', navigation['candidate_commit']).decode().split() == [
        navigation['candidate_commit'], navigation['baseline_commit']], 'navigation exact parent'
    for path in ('grading_company_watch.py', 'test_grading_company_watch_v215.py'):
        assert navigation['baseline'][path] == tag['files'][path], path
        assert pinned(navigation['baseline_commit'], path, navigation['baseline'][path]) == tag_rows[path]
    navigation_rows = immutable_source_evidence(root, navigation, reader, pinned)
    reader('merge-base', '--is-ancestor', navigation['candidate_commit'], 'HEAD')
    before = json.loads(pinned(navigation['baseline_commit'], 'integrity_manifest.json',
                              navigation['baseline']['integrity_manifest.json']))
    for path in ('grading_company_watch.py', 'test_grading_company_watch_v215.py'):
        pin = navigation['files'][path]
        before['files'][path] = {'bytes': pin['bytes'], 'sha256': pin['sha256']}
    assert before == json.loads(navigation_rows['integrity_manifest.json']), 'navigation manifest widened'
    current_pins.update(navigation['files'])
    current_rows.update(navigation_rows)
    cleanup_rows = _menu_cleanup_evidence(root, reader, pinned)
    current_pins.update(MENU_CLEANUP_FOLLOWUP['files'])
    current_rows.update(cleanup_rows)
    from execution.registry_cycle_successor_20261128 import scope_successor_evidence
    path = 'update_purchase_sources.py'
    current_rows[path], current_pins[path] = scope_successor_evidence(
        root, reader, pinned, path, follow['files'][path], follow['candidate_commit'])
    for path, pin in current_pins.items():
        if path == 'integrity_manifest.json':
            continue
        assert _live(root, path) == current_rows[path] == pinned('HEAD', path, pin), ('unreviewed live source', path)
        assert manifest[path] == {'bytes': pin['bytes'], 'sha256': pin['sha256']}, ('manifest', path)
    for path in (SELF, TEST):
        raw = _live(root, path)
        assert raw == reader('show', 'HEAD:' + path), ('uncommitted proof', path)
        assert manifest[path] == {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}, ('proof manifest', path)
    return True


def preserve_base_grading_scope(visible, source, head='HEAD', *, prior_head=None, repo=ROOT):
    """Only attribute a new base-watcher change when no earlier diff existed."""
    name = 'grading_company_watch.py'
    if head != 'HEAD' or name not in visible or not isinstance(source, str) or not re.fullmatch('[0-9a-f]{40}', source):
        return visible
    try:
        base = EXPECTED['baseline_commit']
        root = Path(repo)
        assert root == ROOT
        # An earlier edit or unrelated history can never be hidden by this
        # successor. Reject it before the expensive composite live proof.
        _git(root, 'merge-base', '--is-ancestor', source, base)
        if _git(root, 'diff', '--no-renames', '--name-only', '-z', source, base, '--', name):
            return visible
        if prior_head not in (None, 'HEAD'):
            assert re.fullmatch('[0-9a-f]{40}', prior_head)
            _git(root, 'merge-base', '--is-ancestor', source, prior_head)
            _git(root, 'merge-base', '--is-ancestor', prior_head, base)
            if _git(root, 'diff', '--no-renames', '--name-only', '-z', source, prior_head, '--', name):
                return visible
        # Every eligible path still needs a fresh, complete exact-byte proof.
        assert validate_boundary_successor(name, EXPECTED['baseline'][name]['sha256'], repo=root)
        return [path for path in visible if path != name]
    except (AssertionError, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return visible
