"""Exact source review for the existing registry/collection ordering repair."""
import hashlib,json
from pathlib import Path
from execution.git_validation_cache import head_validation_request
from execution.successor_git_reads_20261122 import read, immutable_source_evidence
ROOT=Path(__file__).resolve().parents[1]
EXPECTED=json.loads(r'''{"baseline_commit": "0f37a466e6b57aa68c600159eb733aea081c7471", "candidate_commit": "9887b8387c002e33cfe87b93d341d55213c8d8c0", "baseline": {"auto_update_all.py": {"blob": "97c710bc13987f55a179954f596c39b3972f075a", "sha256": "0c294e1bb1d41c51448f6e0b94fb2f33f6dff1866ae7eea4ed440d165abe8ba7", "bytes": 79767}}, "files": {"auto_update_all.py": {"blob": "8fcf51686dde7ec05fe23329fdb4ebdccdbe5a62", "sha256": "d99eb90a5b617d6eb0e8eca0c144c0d53be320c525cf22d363faddb4b3148da1", "bytes": 80176}, "execution/tests/test_registry_cycle_boundary_20261128.py": {"blob": "0d58961619d401b8e3c0c62e51072265cec02ff3", "sha256": "4f410a4f187e8f65b78d779b5cc6839e43c556ae7c64a219688b9e14eac189ee", "bytes": 2889}, "integrity_manifest.json": {"blob": "e95bd141bf569f4f2aa64585925607d7a7c32d7f", "sha256": "8d5fa35a43fb8f121b252c4971928b682cdee9107ba4a0b8f685e7d83ff602ba", "bytes": 324110}, "test_grading_self_learning.py": {"blob": "b1700ba66756fbd4dc5e4f281122a2f6fb50e8b7", "sha256": "ac3c9cd257b72fe15cf8d2bb18b55ddf93efae624d6c6caae08a336e18cac6a5", "bytes": 10262}}}''')
# Separate exact descendant; the original registry-cycle pins above stay immutable.
AUX_EXPECTED=json.loads(r'''{"baseline_commit":"f3050d991eb3d358200dac7473f344ae9ae9b242","candidate_commit":"ce600810b95371118a1b0b011ea8b86f86434a66","baseline":{".github/workflows/tcg-static-data-refresh.yml":{"blob":"814b33535f9a7996f30d19849753c4405e302f54","sha256":"1c7fe216c22376b58ab5528b83e8ca7b196f9b15ad810a87830cf78b8c48a1d1","bytes":24778},"auto_update_all.py":{"blob":"8fcf51686dde7ec05fe23329fdb4ebdccdbe5a62","sha256":"d99eb90a5b617d6eb0e8eca0c144c0d53be320c525cf22d363faddb4b3148da1","bytes":80176},"integrity_manifest.json":{"blob":"c45de2385dff78ef5eac227db2ef4d0759478a01","sha256":"31b53166c0a113d100de511165c07bb3d6cad9f37b208e40dddc3c27c540eb5f","bytes":326408},"test_auxiliary_freshness_coordination_v367.py":{"blob":"dc1105427694ab0301872fceca933ba1844ff9a5","sha256":"15f3c0968bae03264c667a708dbe11517455f13797a4a05db50b7a4a27fe8796","bytes":5010}},"files":{".github/workflows/tcg-static-data-refresh.yml":{"blob":"7301732d618f736f0ccdb59434d9b82f5864ab21","sha256":"cc405d93e55e1343f951e8fd208d0afd4301b307c20cc87a389416e077a6551f","bytes":24867},"auto_update_all.py":{"blob":"a266f6549d3ca0934fca39a44203d025c6c14bbc","sha256":"5683b6da1a59213a1aba83ab8a3f426ea32caed783264d0c97aaa8a87449be9b","bytes":80263},"integrity_manifest.json":{"blob":"ef8214c6feed0ffdfc532d20ea685bb636bbbde7","sha256":"f82ef5fba1f1ac958006d95097ba1fdae0f4ab049dacf7e9dffb7d64d30e29bd","bytes":326408},"test_auxiliary_freshness_coordination_v367.py":{"blob":"980e90c5be086980e7aa83b34b4aef2b26b69bde","sha256":"c181d36418601a71efc1662d5c365d5cfc5547f2d13bcfe8ca4de8ebb5a4cb28","bytes":6321}}}''')

def git(*args): return read(ROOT,*args)
def pinned(ref,name,pin):
    assert git('ls-tree','-z',ref,'--',name)==('100644 blob '+pin['blob']+'\t'+name+'\0').encode(),name
    raw=git('show',ref+':'+name)
    assert len(raw)==pin['bytes'] and hashlib.sha256(raw).hexdigest()==pin['sha256'],name
    return raw
@head_validation_request(share_objects=True)
def validate_registry_cycle_successor(prior_digest):
    e=EXPECTED
    assert prior_digest==e['baseline']['auto_update_all.py']['sha256'],'wrong historical source'
    rows=immutable_source_evidence(ROOT,e,git,pinned)
    git('merge-base','--is-ancestor',e['candidate_commit'],'HEAD')
    aux=AUX_EXPECTED
    git('merge-base','--is-ancestor',e['candidate_commit'],aux['baseline_commit'])
    assert aux['baseline']['auto_update_all.py']==e['files']['auto_update_all.py']
    aux_rows=immutable_source_evidence(ROOT,aux,git,pinned)
    git('merge-base','--is-ancestor',aux['candidate_commit'],'HEAD')
    manifest_path=ROOT/'integrity_manifest.json'
    assert not manifest_path.is_symlink()
    raw=manifest_path.read_bytes()
    assert git('show','HEAD:integrity_manifest.json')==raw,'uncommitted manifest'
    manifest=json.loads(raw)['files']
    # Only the separately pinned auxiliary transition can replace the old source.
    live_rows={**rows,**aux_rows}
    live_pins={**e['files'],**aux['files']}
    for name,pin in live_pins.items():
        if name=='integrity_manifest.json': continue
        p=ROOT/name
        assert p.is_file(),name
        for part in (p,*p.parents):
            assert not part.is_symlink(),name
            if part==ROOT: break
        assert p.read_bytes()==live_rows[name],name
        assert pinned('HEAD',name,pin)==live_rows[name],name
        assert manifest[name]=={'bytes':pin['bytes'],'sha256':pin['sha256']},name
    name='execution/registry_cycle_successor_20261128.py'
    assert (ROOT/name).is_file() and not (ROOT/name).is_symlink()
    raw=(ROOT/name).read_bytes()
    assert git('show','HEAD:'+name)==raw,'uncommitted review source'
    assert manifest[name]=={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
    return True
