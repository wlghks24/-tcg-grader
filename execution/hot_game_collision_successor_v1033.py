"""Exact reviewed descendant for ambiguous cross-game HOT identities (V1033)."""
import hashlib
import json
from pathlib import Path
import subprocess
from execution.git_validation_cache import head_validation_request
from execution.successor_git_reads_20261122 import read as read_git

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / ".github/tablet-autonomy/hot_game_collision_v1033.json"
EXPECTED = {"schema": "tcg-hot-game-collision/v1033","baseline_commit": "1f5740d9af9aec3b28e5a29f4738db5b52232594","candidate_commit": "e77a2477124ac89578c1a46da245685ca852fb17","file": "box_knowledge_stats.js","before_sha256": "34e54c784ea1b94b694ddc643424b744728cd0bdd2be27865cfacc6e8e682f47","sha256": "bb20e7e21329b3e5cdebca3ecbdaa96477ac030a38eda37d94219950f8911583","bytes": 32690,"physical_tablet_verified": False,"runtime_data_modified": False}

@head_validation_request()
def validate_hot_game_collision_v1033(name, prior_digest=None):
    assert name == EXPECTED["file"], "unreviewed HOT path"
    assert prior_digest in (None, EXPECTED["before_sha256"]), "wrong HOT prior digest"
    assert PROOF.is_file() and not PROOF.is_symlink(), "HOT proof missing or linked"
    assert json.loads(PROOF.read_bytes().decode("utf-8", "strict")) == EXPECTED, "HOT proof changed"

    def git(*args):
        return read_git(ROOT,*args)

    base, candidate = EXPECTED["baseline_commit"], EXPECTED["candidate_commit"]
    git("merge-base", "--is-ancestor", base, candidate)
    git("merge-base", "--is-ancestor", candidate, "HEAD")
    assert git("diff", "--no-renames", "--name-only", base, candidate).decode().splitlines() == [name]
    before = git("show", base + ":" + name)
    reviewed = git("show", candidate + ":" + name)
    assert hashlib.sha256(before).hexdigest() == EXPECTED["before_sha256"]
    assert hashlib.sha256(reviewed).hexdigest() == EXPECTED["sha256"]
    assert len(reviewed) == EXPECTED["bytes"]

    path = ROOT / name
    assert path.is_file() and not path.is_symlink(), "HOT live path missing or linked"
    current = path.read_bytes()  # Never cache live bytes: tampering must fail.
    if current != reviewed:
        # Preserve the exact collision fix above; only its separately attested
        # game-specific WATCH join descendant may replace the live bytes.
        from execution.tablet_feature_review_successor_20261203 import validate_feature_review
        assert validate_feature_review(name, prior_digest=EXPECTED["sha256"])
    else:
        assert len(current) == EXPECTED["bytes"] and hashlib.sha256(current).hexdigest() == EXPECTED["sha256"]
        assert current == reviewed == git("show", "HEAD:" + name), "unreviewed live HOT bytes"
    return True
