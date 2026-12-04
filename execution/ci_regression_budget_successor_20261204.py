"""Exact timeout-only successor; no test or history-pin relaxation."""
import hashlib
import json
from pathlib import Path

from execution.successor_git_reads_20261122 import read

ROOT = Path(__file__).resolve().parents[1]
BASE = "5b480583721f7d15b8d56e0affc308e92c65094e"
CANDIDATE = "8277244e1a228d65030b85811256c10fc12f2783"
WORKFLOW = ".github/workflows/tablet-v995-v996-successor-regressions.yml"
OLD_SHA = "6e62cd98d6c8dfe90973729efebe6b58c1abf91939499a0098d522437d6990b5"
NEW_SHA = "05bbf28a55b3120f0c3ee40fd7445e9b47d05cbc1c2fa9fc4202890dffdd9923"


def git(*args):
    return read(ROOT, "--no-replace-objects", *args)


def validate_regression_budget(name, prior_digest):
    assert name == WORKFLOW and prior_digest == OLD_SHA
    headers = git("cat-file", "-p", CANDIDATE).split(b"\n\n", 1)[0].splitlines()
    assert [x[7:].decode() for x in headers if x.startswith(b"parent ")] == [BASE]
    git("merge-base", "--is-ancestor", CANDIDATE, "HEAD")
    assert git("diff", "--no-renames", "--name-only", "-z", BASE, CANDIDATE).decode().split("\0") == [WORKFLOW, "integrity_manifest.json", ""]
    old = git("show", BASE + ":" + name)
    new = git("show", CANDIDATE + ":" + name)
    assert hashlib.sha256(old).hexdigest() == OLD_SHA
    assert hashlib.sha256(new).hexdigest() == NEW_SHA
    assert old.count(b"timeout-minutes: 15") == 1
    assert new == old.replace(b"timeout-minutes: 15", b"timeout-minutes: 45")
    old_manifest = json.loads(git("show", BASE + ":integrity_manifest.json"))
    new_manifest = json.loads(git("show", CANDIDATE + ":integrity_manifest.json"))
    pin = {"sha256": NEW_SHA, "bytes": len(new)}
    old_manifest["files"][name] = pin
    assert old_manifest == new_manifest
    target = ROOT / name
    for part in (target, *target.parents):
        assert not part.is_symlink()
        if part == ROOT:
            break
    assert target.read_bytes() == new == git("show", "HEAD:" + name)
    manifest = ROOT / "integrity_manifest.json"
    assert not manifest.is_symlink()
    raw = manifest.read_bytes()
    assert raw == git("show", "HEAD:integrity_manifest.json")
    assert json.loads(raw)["files"][name] == pin
    return True
