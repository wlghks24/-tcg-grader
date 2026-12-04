"""Exact full-history checkout successor; preserves the V646 immutable pin."""
import hashlib,json,subprocess
from pathlib import Path
from execution.git_validation_cache import head_validation_request
from execution.event_validation_reads_20261123 import live_request,read_live
from execution.successor_git_reads_20261122 import read
ROOT=Path(__file__).resolve().parents[1]
EXPECTED={'base': '1e3213f4d6ded740b032d724318f9a445f275af9',
 'candidate': 'd5a5d44ea150cc833795830da7e769ef47e8157f',
 'before': {'.github/workflows/repository-integrity-guard.yml': {'sha256': 'a48de0532132d8c381b79dceb23e133e84045d496e5118906973463843d7921e',
                                                                 'bytes': 10848},
            'execution/tablet_feature_review_successor_20261203.py': {'sha256': '42da33da31635547ea86e453dd73b8991885a2656bed338ee00d66a7e6ffc155',
                                                                      'bytes': 17110},
            'execution/workspace_review_successor_v1018.py': {'sha256': '0a477706ffa9db64792e8c5a90633b9bdbc78e24788d02c92f2ef686624b479e',
                                                              'bytes': 4940},
            'integrity_manifest.json': {'sha256': 'd5c19b4ffd68d04fb83cb52b4eeb96563733bf0eb9b7cee2f05ca6825210913a',
                                        'bytes': 327467}},
 'files': {'.github/workflows/repository-integrity-guard.yml': {'sha256': 'd040b3af788f1abe83f3917ae583c26b2822aafeb5d03a060a8a9a88facdb6af',
                                                                'bytes': 10873},
           'execution/tablet_feature_review_successor_20261203.py': {'sha256': '839c3550abcd6ddaf763953abb9ae7ed3e47e648af7804ff84dfcdd3465c7d15',
                                                                     'bytes': 17194},
           'execution/workspace_review_successor_v1018.py': {'sha256': 'd8a32c34db0db836e3732666edf41a4a62568947111cee42f95007788e323db5',
                                                             'bytes': 5020},
           'integrity_manifest.json': {'sha256': '45ff47c4b5e0c9db0431375cfc5a0ea5b467aebf41adf529d9acdfe472451b8a',
                                       'bytes': 327467}}}

def git(*args):return read(ROOT,'--no-replace-objects',*args)
def checked(raw,pin):
    assert len(raw)==pin['bytes'] and hashlib.sha256(raw).hexdigest()==pin['sha256']
    return raw
@head_validation_request()
@live_request
def validate_history_checkout(name,prior_digest):
    e=EXPECTED
    assert name=='.github/workflows/repository-integrity-guard.yml'
    assert prior_digest==e['before'][name]['sha256']
    base,candidate=e['base'],e['candidate']
    headers=git('cat-file','-p',candidate).split(b'\n\n',1)[0].splitlines()
    assert [x[7:].decode() for x in headers if x.startswith(b'parent ')]==[base]
    git('merge-base','--is-ancestor',candidate,'HEAD')
    assert git('diff','--no-renames','--name-only','-z',base,candidate).decode().split('\0')==sorted(e['files'])+['']
    old={n:checked(git('show',base+':'+n),p) for n,p in e['before'].items()}
    new={n:checked(git('show',candidate+':'+n),p) for n,p in e['files'].items()}
    old_manifest=json.loads(old['integrity_manifest.json']);new_manifest=json.loads(new['integrity_manifest.json'])
    for n,p in e['files'].items():
        if n!='integrity_manifest.json':old_manifest['files'][n]=p
    assert old_manifest==new_manifest
    manifest=ROOT/'integrity_manifest.json'
    assert not manifest.is_symlink()
    manifest_raw=read_live(manifest);assert manifest_raw==git('show','HEAD:integrity_manifest.json')
    current=json.loads(manifest_raw)['files']
    for n,p in e['files'].items():
        if n=='integrity_manifest.json':continue
        target=ROOT/n
        for part in (target,*target.parents):
            assert not part.is_symlink()
            if part==ROOT:break
        raw=read_live(target);checked(raw,p)
        assert raw==new[n]==git('show','HEAD:'+n)
        assert current[n]==p
    return True
