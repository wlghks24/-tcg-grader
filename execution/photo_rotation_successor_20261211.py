"""Prove the exact photo rotation source for the exact historical sync callers, not a release."""
import subprocess

from execution.event_validation_reads_20261123 import live_request
from execution.git_validation_cache import head_validation_request
from execution.photo_link_outcomes_successor_20261206 import (
    MANIFEST, git, live, manifest, pin, regular,
)

BASE = "020998d702cff460785c811aede3894fc39e4c03"
CANDIDATE = "bdca7337cf39dc1acfc7241dc1a597234aa8a618"
TREE = "8a27d9623f92a17b41c8275b360abebc42730072"
SOURCES = frozenset((
    "e5e898f8dd6e93fea5c4042e9ca2c763ab5d0421",  # V654
    "ebe077c18aee08b8466f4cd7f2b41216f3b3d813",  # V1034
    "cbf53671310d0181e2aa35667fe9d51ff2d33781",  # V1035
    "d31254c5ee1f82dcd14727bb94a6b1b53074ac00",  # V1036
    "f52be0e193c161f6e9d8fa44da27a23b85eff8b0",  # V1037
    "0389a135840e8ecb168716e11d81554f03a12d66",  # V1039
    "9b9d89e3e6fc108d8cdbb7dde8b8d52c19fa0f1d",  # V884
    "742751dce03c711f7a4ca7a882d2fec69fb3ac55",  # V883
    "6bdfd15d5f71ad3dfe7c13f77936c7d78f866312",  # V995
    "411e410a35786a565501515886b32c66401af902",  # V997
    "2d8039a46a92784ea1286ff22711836b0121746e",  # V999
    "e5875ab638db531dbc805fa2967c236840afdfe9",  # V1001
    "ba88782137041467190f252412c1a19858cadc66",  # V1003
    "3aacfbeef3436837ac47b80f9785cd3898e3d67d",  # V1021
))
PATHS = frozenset((
    "execution/tablet_image_collection_policy.py",
    "execution/tests/test_image_metadata_enrichment.py",
    "tablet_image_auto_v2.py",
))
COHORT = PATHS | {
    "execution/tablet_feature_inventory_v894.py",
    "execution/tests/test_tablet_feature_inventory_v894.py",
}


@head_validation_request(share_objects=True)
@live_request
def reviewed_rotation_paths(paths, *, source):
    """Return only the requested three paths at exact reviewed bytes."""
    wanted = set(paths) & PATHS
    if source not in SOURCES or not wanted:
        return set()
    try:
        git("merge-base", "--is-ancestor", source, BASE)
        git("merge-base", "--is-ancestor", CANDIDATE, "HEAD")
    except subprocess.CalledProcessError as exc:
        raise AssertionError("missing reviewed photo rotation lineage") from exc
    assert git("rev-list", "--parents", "-n1", CANDIDATE).decode().split() == [CANDIDATE, BASE]
    assert git("rev-parse", CANDIDATE + "^{tree}").decode().strip() == TREE
    changed = set(git("diff", "--no-renames", "--name-only", "-z", BASE, CANDIDATE)
                  .decode().rstrip("\0").split("\0"))
    assert changed == COHORT | {MANIFEST}, "unreviewed photo rotation inventory"
    expected = manifest(regular(BASE, MANIFEST))
    current_manifest = live(MANIFEST)
    assert current_manifest == regular("HEAD", MANIFEST), "uncommitted rotation manifest"
    current = manifest(current_manifest)["files"]
    for path in sorted(COHORT):
        before = regular(BASE, path)
        if path in PATHS:
            assert regular(source, path) == before, f"unreviewed rotation preimage: {path}"
        assert expected["files"][path] == pin(before)
        after = regular(CANDIDATE, path)
        expected["files"][path] = pin(after)
        assert regular("HEAD", path) == live(path) == after, f"unreviewed rotation bytes: {path}"
        assert current[path] == pin(after), f"unreviewed rotation manifest: {path}"
    assert manifest(regular(CANDIDATE, MANIFEST)) == expected, "unreviewed rotation manifest delta"
    return wanted
