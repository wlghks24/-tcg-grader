"""Real-Git negative proofs for the video repair successor; no device assertions."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from execution import tablet_feature_review_successor_20261203 as proof
from csp_hash_hardening import harden_html


class FeatureReviewProofTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.write("index.html", self.page("0"))
        self.write("auto_validation_flow.js", "const value = 'legacy';\n")
        self.manifest()
        self.earlier = self.commit("earlier source")
        self.write("auto_validation_flow.js", "const value = 'baseline';\n")
        self.manifest()
        self.base = self.commit("review baseline")
        self.write("index.html", self.page("1"))
        self.write("auto_validation_flow.js", "const value = 'reviewed';\n")
        self.manifest()
        self.candidate = self.commit("functional repairs")
        names = ["auto_validation_flow.js", "index.html", "integrity_manifest.json"]
        self.expected = dict(schema="tcg-tablet-feature-review/20261203",
                             baseline_commit=self.base, candidate_commit=self.candidate,
                             baseline={name: self.pin(self.base, name) for name in names},
                             files={name: self.pin(self.candidate, name) for name in names},
                             physical_tablet_verified=False, deployment_allowed=False,
                             runtime_data_modified=False, model_training_authorized=False)
        self.save_proof()
        self.root_patch = patch.object(proof, "ROOT", self.root)
        self.expected_patch = patch.object(proof, "EXPECTED", self.expected)
        self.root_patch.start()
        self.expected_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.addCleanup(self.expected_patch.stop)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, stderr=subprocess.PIPE, timeout=15)

    def write(self, name, text):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def page(self, value):
        return harden_html('<meta http-equiv="Content-Security-Policy" content="script-src \'self\'; object-src \'none\'"><script>const value=' + value + ';</script>\n')

    def manifest(self):
        entries = {}
        for name in ("index.html", "auto_validation_flow.js"):
            raw = (self.root / name).read_bytes()
            entries[name] = dict(sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))
        self.write("integrity_manifest.json", json.dumps(dict(version=2, files=entries, policy={"automatic": False})))

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD").decode().strip()

    def pin(self, ref, name):
        raw = self.git("show", ref + ":" + name)
        return dict(blob=self.git("rev-parse", ref + ":" + name).decode().strip(),
                    sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw))

    def save_proof(self):
        self.write(proof.PROOF_PATH, json.dumps(self.expected, indent=2) + "\n")
        self.commit("exact successor proof")

    def validate(self):
        return proof.validate_feature_review("index.html", self.expected["baseline"]["index.html"]["sha256"])

    def test_exact_candidate_and_unrelated_later_commit(self):
        self.assertTrue(self.validate())
        self.write("unrelated.txt", "ordinary later source\n")
        self.commit("unrelated later change")
        self.assertTrue(self.validate())

    def test_wrong_path_or_prior_digest_is_rejected(self):
        for name, digest in (("unknown.js", None), ("index.html", "0" * 64), ("integrity_manifest.json", None)):
            with self.subTest(name=name), self.assertRaises(AssertionError):
                proof.validate_feature_review(name, digest)

    def test_live_siblings_proof_and_manifest_are_never_cached(self):
        for name in ("index.html", "auto_validation_flow.js", proof.PROOF_PATH, "integrity_manifest.json"):
            self.assertTrue(self.validate())
            target = self.root / name
            original = target.read_bytes()
            target.write_bytes(original + b"tampered")
            try:
                with self.subTest(name=name), self.assertRaises((AssertionError, ValueError)):
                    self.validate()
                self.assertEqual(original + b"tampered", target.read_bytes())
            finally:
                target.write_bytes(original)

    def test_live_symlink_is_rejected(self):
        target = self.root / "auto_validation_flow.js"
        backup = self.root / "linked-source.js"
        target.rename(backup)
        target.symlink_to(backup)
        with self.assertRaises(AssertionError):
            self.validate()

    def test_parent_directory_symlink_cannot_redirect_review_proof(self):
        directory = self.root / ".github/tablet-autonomy"
        redirected = self.root / "redirected-proof-dir"
        directory.rename(redirected)
        directory.symlink_to(redirected, target_is_directory=True)
        self.assertFalse((directory / Path(proof.PROOF_PATH).name).is_symlink())
        with self.assertRaisesRegex(AssertionError, "linked component"):
            self.validate()

    def test_unreviewed_committed_runtime_is_rejected(self):
        self.write("auto_validation_flow.js", "const value = 'unreviewed';\n")
        self.manifest()
        self.commit("unreviewed runtime")
        with self.assertRaises(AssertionError):
            self.validate()

    def test_duplicate_proof_keys_are_rejected(self):
        target = self.root / proof.PROOF_PATH
        target.write_text(target.read_text().replace('"schema":', '"schema": "forged", "schema":', 1))
        self.commit("duplicate proof key")
        with self.assertRaises(ValueError):
            self.validate()

    def test_wrong_exact_parent_is_rejected(self):
        self.expected["baseline_commit"] = self.earlier
        self.save_proof()
        with self.assertRaisesRegex(AssertionError, "parent"):
            self.validate()

    def test_forged_immutable_digest_is_rejected(self):
        self.expected["files"]["index.html"]["sha256"] = "0" * 64
        self.save_proof()
        with self.assertRaisesRegex(AssertionError, "bytes"):
            self.validate()

    def test_extra_candidate_scope_is_rejected(self):
        self.write("unknown-source.js", "unexpected\n")
        self.candidate = self.commit("unlisted candidate path")
        self.expected["baseline_commit"] = self.git("rev-parse", self.candidate + "^").decode().strip()
        self.expected["candidate_commit"] = self.candidate
        self.save_proof()
        with self.assertRaisesRegex(AssertionError, "scope"):
            self.validate()

    def test_manifest_entry_cannot_be_forged_after_review(self):
        target = self.root / "integrity_manifest.json"
        data = json.loads(target.read_text())
        data["files"]["index.html"]["bytes"] += 1
        target.write_text(json.dumps(data))
        self.commit("forged current manifest")
        with self.assertRaisesRegex(AssertionError, "manifest pin"):
            self.validate()

    def test_scope_preserves_earlier_changes_duplicates_and_unknown_paths(self):
        paths = ["index.html", "auto_validation_flow.js", "unknown.js"]
        self.assertEqual({"index.html", "auto_validation_flow.js"}, proof.reviewed_feature_paths(paths, self.base))
        self.assertEqual({"index.html"}, proof.reviewed_feature_paths(paths, self.earlier))
        self.assertEqual(set(), proof.reviewed_feature_paths(paths + ["index.html"], self.base))
        self.assertEqual(set(), proof.reviewed_feature_paths(paths, self.candidate))
        self.assertEqual(set(), proof.reviewed_feature_paths(paths, self.base, head=self.base))
        self.assertEqual(set(), proof.reviewed_feature_paths(paths, "0" * 40))

    def test_git_replacement_cannot_forge_source_or_parent_evidence(self):
        original = self.git("show", self.candidate + ":index.html")
        self.git("replace", self.candidate, self.base)
        self.assertNotEqual(original, self.git("show", self.candidate + ":index.html"))
        self.assertTrue(self.validate())

    def test_exact_followup_retains_original_candidate_and_all_siblings(self):
        original = copy.deepcopy(self.expected)
        base = self.git("rev-parse", "HEAD").decode().strip()
        self.write("auto_validation_flow.js", "const value = 'reviewed followup';\n")
        self.manifest()
        candidate = self.commit("reviewed followup")
        names = ["auto_validation_flow.js", "integrity_manifest.json"]
        self.expected["followups"] = [dict(baseline_commit=base, candidate_commit=candidate,
            baseline={name: self.pin(base, name) for name in names},
            files={name: self.pin(candidate, name) for name in names})]
        self.save_proof()
        self.assertTrue(self.validate())
        self.assertEqual(original["files"], self.expected["files"])
        self.write("index.html", self.page("3"))
        self.commit("unreviewed sibling")
        with self.assertRaises(AssertionError):
            self.validate()


class CurrentFeatureReviewTests(unittest.TestCase):
    def test_full_history_ci_successor_keeps_old_pin_and_rejects_live_tampering(self):
        from execution.ci_history_checkout_successor_20261204 import EXPECTED,validate_history_checkout,ROOT
        name='.github/workflows/repository-integrity-guard.yml'
        old=EXPECTED['before'][name]['sha256']
        self.assertTrue(validate_history_checkout(name,old))
        with self.assertRaises(AssertionError):validate_history_checkout(name,'0'*64)
        original=Path.read_bytes
        for filename in EXPECTED['files']:
            def changed(path,filename=filename):
                raw=original(path)
                return raw+b'tampered' if path==ROOT/filename else raw
            with self.subTest(filename=filename),patch.object(Path,'read_bytes',changed),self.assertRaises((AssertionError,ValueError)):
                validate_history_checkout(name,old)

    def test_current_exact_review_and_all_runtime_siblings(self):
        self.assertTrue(proof.validate_feature_review("index.html"))
        original = Path.read_bytes
        for name in proof.EXPECTED["files"]:
            if name == "integrity_manifest.json":
                continue
            def changed(path, name=name):
                raw = original(path)
                return raw + b"unreviewed" if path == proof.ROOT / name else raw
            with self.subTest(name=name), patch.object(Path, "read_bytes", changed), self.assertRaises(AssertionError):
                proof.validate_feature_review("index.html")


def load_tests(loader, tests, pattern):
    # Existing root test registration reaches the repaired parser as well as
    # the proof; all other HOT and learning suites retain their own CI owners.
    tests.addTests(loader.loadTestsFromName("execution.tests.test_video_economics_v997.VideoEconomicsTests"))
    return tests
