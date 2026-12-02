"""Replay the actual 2026-11-29/30 invalid rows across a registry review."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import auto_update_all as updater
import static_data_publish_gate as publish_gate
import tcg_game_registry as registry
import update_promo_events as promo
import update_purchase_sources as purchase

BASE = "6c4a24cdfab94254aa26cd2d3c81847f978f1c74"
ROOT = Path(__file__).resolve().parents[2]
EVENT = json.loads(r'''{"game":"디지몬 카드게임","region":"GLOBAL","category":"release","name_ko":"글로벌 공식 행사 · STARTER DECK DIGIMON ALYSION Yukinamon [ST-26] Sep. 25, 2026","name_native":"STARTER DECK DIGIMON ALYSION Yukinamon [ST-26] Sep. 25, 2026","start_date":"2026-12-04","end_date":"2026-12-04","claim_deadline":"2026-12-04","reward":"공식 행사 안내에서 참가·입상 보상 확인","condition":"공식 안내의 참가 자격·접수 일정·현장 조건을 확인하세요.","location":"글로벌 공식 행사 · 개최지역 확인 필요","status":"예정","source":"https://world.digimoncard.com/products/deck/st-26/","source_grade":"official","discovered_at":"2026-10-08T23:34:51+00:00","lifecycle":"current","archive_on":"2026-12-10","link_checked_at":"2026-10-08T23:40:15+00:00","link_statuses":{"source":"정상"},"link_status":"정상"}''')
SHOP = json.loads(r'''{"name":"건담 JP 공식 제품·구매 안내","region":"JP","games":["GUNDAM CARD GAME"],"type":"official","channel":"online","retailer_category":"general","url":"https://www.gundam-gcg.com/en/products/","note":"게임 발행사 공식 글로벌 제품 정보 링크입니다. 해당 지역 언어판 상품·현지 판매처·재고는 미확인입니다.","data_basis":"V413 검증 TCG 레지스트리 공식 출처","registry_generated":true,"inventory_verified":false,"reference_scope":"GLOBAL_INFORMATION_ONLY","link_status":"정상","last_checked_at":"2026-10-08T23:37:14+00:00","link_checked_at":"2026-10-08T23:40:15+00:00","link_statuses":{"url":"정상"}}''')


class RegistryValidationScopeTests(unittest.TestCase):
    def test_real_review_rejects_stale_import_scope_without_mutating_globals(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tcg_game_registry.json").write_bytes(subprocess.check_output(
                ["git", "show", BASE + ":tcg_game_registry.json"], cwd=ROOT))
            (root / "promo_events.json").write_text('{"items": []}', encoding="utf-8")
            before = promo.current_validation_scope(root)
            old_purchase = purchase.current_validation_games(root)
            self.assertTrue(promo.valid(EVENT, scope=before))
            purchase.normalize_source(SHOP, allowed_games=old_purchase)
            with patch.object(promo, "GAMES", before[0]), \
                    patch.object(promo, "EVENT_REGIONS", before[1]), \
                    patch.object(promo, "FETCH_ALLOWED", before[2]), \
                    patch.object(purchase, "GAMES", old_purchase), \
                    patch.object(updater, "ROOT", root):
                updater.validate_json("promo_events.json", {"items": [EVENT], "archive_items": []})
                registry.review_registry(root, now=datetime(2026, 11, 28, tzinfo=timezone.utc), persist=True)
                self.assertTrue(promo.valid(EVENT))  # stale import, reproduced
                purchase.normalize_source(SHOP)  # stale import, reproduced
                self.assertFalse(promo.valid(EVENT, scope=promo.current_validation_scope(root)))
                with self.assertRaisesRegex(ValueError, "카드게임 분류 오류"):
                    purchase.normalize_source(SHOP, allowed_games=purchase.current_validation_games(root))
                with self.assertRaisesRegex(ValueError, "행사 #1"):
                    updater.validate_json("promo_events.json", {"items": [EVENT], "archive_items": []})
                # Put the known failing row first to exercise the actual parent
                # purchase boundary before the remaining complete-list checks.
                payload = {"sources": [SHOP, *[dict(SHOP, region=region, name=str(i))
                    for i, region in enumerate(["KR", "US"] * 10)]]}
                with self.assertRaisesRegex(ValueError, "카드게임 분류 오류"):
                    updater.validate_json("purchase_sources.json", payload)
                self.assertEqual(before[0], promo.GAMES)
                self.assertEqual(old_purchase, purchase.GAMES)

    def test_publish_diagnostics_follow_explicit_root_after_review(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tcg_game_registry.json").write_bytes(subprocess.check_output(
                ["git", "show", BASE + ":tcg_game_registry.json"], cwd=ROOT))
            (root / "promo_events.json").write_text('{"items": []}', encoding="utf-8")
            events = {"items": [EVENT], "archive_items": []}
            shops = {"sources": [SHOP]}
            before = promo.current_validation_scope(root)
            old_purchase = purchase.current_validation_games(root)
            with patch.object(promo, "GAMES", before[0]), \
                    patch.object(promo, "EVENT_REGIONS", before[1]), \
                    patch.object(promo, "FETCH_ALLOWED", before[2]), \
                    patch.object(purchase, "GAMES", old_purchase):
                self.assertEqual({}, publish_gate.first_invalid_public_row(
                    "promo_events.json", events, root=root))
                self.assertEqual({}, publish_gate.first_invalid_public_row(
                    "purchase_sources.json", shops, root=root))
                updater.validate_json("promo_events.json", events, root=root)
                registry.review_registry(root, now=datetime(2026, 11, 28, tzinfo=timezone.utc), persist=True)
                with self.assertRaisesRegex(ValueError, "행사 #1"):
                    updater.validate_json("promo_events.json", events, root=root)
                for name, payload in (("promo_events.json", events), ("purchase_sources.json", shops)):
                    diagnostic = publish_gate.first_invalid_public_row(name, payload, root=root)
                    self.assertEqual(1, diagnostic["invalid_record_index"])
                    self.assertNotIn("https://", str(diagnostic))
                self.assertTrue(promo.valid(EVENT))
                purchase.normalize_source(SHOP)

    def test_missing_registry_fails_closed_for_auxiliary_games(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertFalse(promo.valid(EVENT, scope=promo.current_validation_scope(root)))
            self.assertEqual(frozenset(purchase.CORE_GAMES), purchase.current_validation_games(root))
            with self.assertRaises(ValueError):
                purchase.normalize_source(SHOP, allowed_games=purchase.current_validation_games(root))


if __name__ == "__main__":
    unittest.main()
