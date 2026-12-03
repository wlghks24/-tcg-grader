from __future__ import annotations

import json
import multiprocessing as mp
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import card_identity_recognition as identity

ROOT = Path(__file__).resolve().parent


def _save_worker(path: str, payload: dict) -> None:
    import card_identity_recognition as worker_identity
    worker_identity.LEARNING = Path(path)
    result = worker_identity.save_confirmation(payload)
    if not result.get("ok"):
        raise SystemExit(2)


class CardIdentityMarketPrecisionV309Tests(unittest.TestCase):
    def payload(self, *, image_hash: str, name: str, region: str) -> dict:
        return {
            "confirmed": True, "image_hash": image_hash, "game": "pokemon",
            "card_name": name, "card_number": "", "market_key": "", "region": region,
        }

    def test_multilingual_ocr_order_remains_backward_compatible(self) -> None:
        from unittest import mock
        with mock.patch.object(identity, "_tesseract_languages", return_value=frozenset({"eng", "kor", "jpn"})):
            self.assertEqual("eng+kor", identity._ocr_language("KR"))
            self.assertEqual("eng+jpn", identity._ocr_language("JP"))
            self.assertEqual("eng+kor+jpn", identity._ocr_language("UNKNOWN", multilingual_fallback=True))

    def test_server_mixed_scripts_fail_closed(self) -> None:
        self.assertEqual("UNKNOWN", identity.infer_region_from_text("포켓몬 카드 ポケモン カード"))
        self.assertEqual("KR", identity.infer_region_from_text("포켓몬 카드 피카츄"))
        self.assertEqual("JP", identity.infer_region_from_text("ポケモンカード ピカチュウ"))

    def test_server_unknown_to_known_region_promotes_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "identity.json"
            with mock.patch.object(identity, "LEARNING", store):
                first = identity.save_confirmation(self.payload(image_hash="0000000000000001", name="Pikachu", region="UNKNOWN"))
                second = identity.save_confirmation(self.payload(image_hash="0000000000000001", name="Pikachu", region="KR"))
                self.assertTrue(first["ok"])
                self.assertTrue(second["ok"])
                self.assertTrue(second["promoted_region"])
                rows = json.loads(store.read_text(encoding="utf-8"))["confirmed"]
                self.assertEqual(1, len(rows))
                self.assertEqual("KR", rows[0]["region"])

    def test_known_region_learning_is_strictly_edition_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "identity.json"
            store.write_text(json.dumps({
                "version": 1, "conflicts": [], "confirmed": [
                    {"image_hash": "0000000000000001", "game": "pokemon", "card_name": "Pikachu", "card_number": "", "market_key": "", "region": "JP"},
                    {"image_hash": "0000000000000002", "game": "pokemon", "card_name": "Pikachu", "card_number": "", "market_key": "", "region": "JP"},
                    {"image_hash": "0000000000000004", "game": "pokemon", "card_name": "Pikachu", "card_number": "", "market_key": "", "region": "JP"},
                    {"image_hash": "0000000000000008", "game": "pokemon", "card_name": "Pikachu", "card_number": "", "market_key": "", "region": "UNKNOWN"},
                ],
            }), encoding="utf-8")
            with mock.patch.object(identity, "LEARNING", store):
                self.assertEqual([], identity.match_learning("0000000000000000", "pokemon", "KR"))
                self.assertTrue(identity.match_learning("0000000000000000", "pokemon", "JP"))

    def test_learning_support_requires_three_distinct_valid_hashes(self) -> None:
        base = {"game": "pokemon", "card_name": "Pikachu",
                "card_number": "", "market_key": "", "region": "KR"}
        def row(value, **fields):
            return dict(base, image_hash=value, **fields)
        a = row("0000000000000001")
        b = row("0000000000000002")
        c = row("0000000000000004")
        cases = [
            ("duplicate", [a, a, a], False),
            ("invalid", [a, b, row("bad")], False),
            ("numeric", [a, b, row(1111111111111111)], False),
            ("unhashable identity", [a, b, row("0000000000000004", card_name=[])], False),
            ("three valid", [a, b, c], True),
            ("wrong region", [a, b, row("0000000000000004", region="JP")], False),
            ("wrong game", [a, b, row("0000000000000004", game="onepiece")], False),
            ("wrong market key", [a, b, row("0000000000000004", market_key="other")], False),
            ("malformed container", None, False),
        ]
        for label, rows, expected in cases:
            with self.subTest(label=label), mock.patch.object(identity, "learning_payload", return_value={"confirmed": rows}):
                self.assertEqual(expected, bool(identity.match_learning("0000000000000000", "pokemon", "KR")))
        with mock.patch.object(identity, "learning_payload", return_value={"confirmed": [a]}):
            self.assertEqual([], identity.match_learning(123, "pokemon", "KR"))
            self.assertEqual("confirmed_exact_image", identity.match_learning(a["image_hash"], "pokemon", "KR")[0]["matched_by"])

    def test_corrupt_learning_file_is_never_overwritten(self) -> None:
        row = self.payload(image_hash="0000000000000001", name="Pikachu", region="KR")
        cases = [b"{broken", b"\xff", b"[]", b'{"confirmed":null}',
                 b'{"conflicts":{}}', b'{"confirmed":[1]}',
                 json.dumps({"confirmed": [dict(row, image_hash="bad")]}).encode(),
                 json.dumps({"confirmed": [dict(row, market_key=[])]}).encode()]
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "identity.json"
            with mock.patch.object(identity, "LEARNING", store):
                for raw in cases:
                    with self.subTest(raw=raw):
                        store.write_bytes(raw)
                        with self.assertRaises(ValueError):
                            identity.save_confirmation(row)
                        self.assertEqual(raw, store.read_bytes())
                store.write_bytes(b"{}")
                with mock.patch.object(identity, "safe_read_text", side_effect=FileNotFoundError):
                    with self.assertRaises(ValueError):
                        identity.save_confirmation(row)
                self.assertEqual(b"{}", store.read_bytes())

    def test_saved_support_counts_distinct_hashes_and_preserves_extensions(self) -> None:
        first = self.payload(image_hash="0000000000000001", name="Pikachu", region="KR")
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "identity.json"
            store.write_text(json.dumps({"confirmed": [first, first], "conflicts": [],
                                         "extension": {"keep": True}}), encoding="utf-8")
            with mock.patch.object(identity, "LEARNING", store):
                second = identity.save_confirmation(dict(first, image_hash="0000000000000002"))
                self.assertEqual(2, second["identity_confirmations"])
                self.assertFalse(second["similar_image_learning_enabled"])
                third = identity.save_confirmation(dict(first, image_hash="0000000000000004"))
                self.assertEqual(3, third["identity_confirmations"])
                self.assertTrue(third["similar_image_learning_enabled"])
            self.assertEqual({"keep": True}, json.loads(store.read_text(encoding="utf-8"))["extension"])

    def test_v1040_ocr_successor_preserves_historical_proof(self) -> None:
        import sync_v376_successor_test_support as support
        source = support.V1040_OCR_LINEAGE[0][0]
        path = support.V620_OCR_PATH
        self.assertTrue(support.validate_v1040_ocr_lineage(source))
        self.assertEqual(["unrelated.py"], support.preserve_reviewed_v620_ocr_scope([path, "unrelated.py"], source))
        self.assertFalse(support.validate_v1040_ocr_lineage("HEAD"))
        self.assertFalse(support.validate_v1040_ocr_lineage(support.V1040_OCR_LINEAGE[-1][0]))
        original = support._git_validation_run
        for ref in ("HEAD:" + path, "HEAD:integrity_manifest.json",
                    support.V1040_OCR_LINEAGE[1][0] + ":" + path):
            def tampered(args, **kwargs):
                if args[-1] == ref and "show" in args:
                    return subprocess.CompletedProcess(args, 0, b"tampered", b"")
                return original(args, **kwargs)
            with self.subTest(ref=ref), mock.patch.object(support, "_git_validation_run", side_effect=tampered):
                self.assertFalse(support.validate_v1040_ocr_lineage(source))
                self.assertEqual([path], support.preserve_reviewed_v620_ocr_scope([path], source))

    def test_learning_transaction_preserves_parallel_distinct_confirmations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "identity.json")
            ctx = mp.get_context("spawn")
            jobs = [
                ctx.Process(target=_save_worker, args=(store, self.payload(image_hash=f"{i:016x}", name=f"Card-{i}", region="KR")))
                for i in range(1, 9)
            ]
            for job in jobs:
                job.start()
            for job in jobs:
                job.join(20)
                self.assertEqual(0, job.exitcode)
            rows = json.loads(Path(store).read_text(encoding="utf-8"))["confirmed"]
            self.assertEqual(8, len(rows))
            self.assertEqual({f"Card-{i}" for i in range(1, 9)}, {row["card_name"] for row in rows})

    def test_market_number_contract_requires_exact_number(self) -> None:
        source = (ROOT / "grade_market_flow.js").read_text(encoding="utf-8")
        self.assertIn("if(!qcn||cn!==qcn)return -999", source)
        self.assertIn("function marketOptionMatches(option,name,number)", source)
        self.assertIn("tokens.every(token=>candidates.has(token))", source)
        self.assertNotIn("blob.includes(cn)", source)
        self.assertIn("marketOptionMatches(directOption,name,number)", source)
        self.assertIn("return ranked.length===1?ranked[0]:''", source)
        self.assertNotIn("directBlob.includes(cn)", source)

    def test_browser_generation_conflict_contract_executes(self) -> None:
        proc = subprocess.run(
            ["node", "verify_pokemon_generation_runtime.js"], cwd=ROOT, text=True,
            capture_output=True, timeout=30, check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        match = re.search(r"Pokémon generation runtime v(\d+): PASS", proc.stdout)
        self.assertIsNotNone(match, proc.stdout)
        self.assertGreaterEqual(int(match.group(1)), 309)


if __name__ == "__main__":
    unittest.main(verbosity=2)
