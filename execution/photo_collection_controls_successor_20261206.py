"""Exact V645 follow-up for local image collection controls, not a device receipt."""
import hashlib

from execution.event_category_copy_successor_20261206 import (
    checked_manifest, current_file, git, manifest_entry, regular,
)
from execution.event_validation_reads_20261123 import live_request
from execution.git_validation_cache import head_validation_request

BASE = "1dc7e7fa68119d959b450e868a04a27cc0b6d32a"
TREE = "f53f4e373a7d83df98e1cc9836b7bbfc4cf53957"
PATHS = frozenset(("tablet_image_auto_v2.js", "execution/tests/test_restored_private_images.py"))
MANIFEST = "integrity_manifest.json"


@head_validation_request(share_objects=True)
def evidence():
    git("merge-base", "--is-ancestor", BASE, "HEAD")
    changes = git("log", "--ancestry-path", "--max-count=128",
                  "--format=%H %T %P", BASE + "..HEAD").decode().splitlines()
    [candidate] = [row.split()[0] for row in changes if row.split()[1:] == [TREE, BASE]]
    inventory = set(git("diff", "--name-only", "-z", "--no-renames", BASE,
                        candidate).decode().split("\0"))
    assert inventory == PATHS | {MANIFEST, ""}, "unexpected image-control change"
    old_manifest = checked_manifest(regular(BASE, MANIFEST)[0])
    reviewed = {}
    for name in sorted(PATHS):
        _, before = regular(BASE, name)
        assert old_manifest["files"][name] == manifest_entry(before), name
        raw, after = regular(candidate, name)
        old_manifest["files"][name] = manifest_entry(after)
        reviewed[name] = before["sha256"], raw, after
    assert old_manifest == checked_manifest(regular(candidate, MANIFEST)[0])
    return reviewed


@head_validation_request(share_objects=True)
@live_request
def validate_image_collection_controls(name, historic_digest):
    assert name in PATHS
    reviewed = evidence()
    old, _, _ = reviewed[name]
    assert historic_digest == old, "wrong V645 image-control preimage"
    live_manifest = current_file(MANIFEST)
    assert live_manifest == regular("HEAD", MANIFEST)[0], "uncommitted manifest"
    entries = checked_manifest(live_manifest)["files"]
    for path, (_, raw, pin) in reviewed.items():
        assert current_file(path) == regular("HEAD", path)[0] == raw, path
        assert hashlib.sha256(raw).hexdigest() == pin["sha256"], path
        assert entries[path] == manifest_entry(pin), path
    return True
