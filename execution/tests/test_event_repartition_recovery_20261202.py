"""Recovery after a previously valid event snapshot crosses a lifecycle boundary."""
import copy
from datetime import date, datetime, timedelta, timezone
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import update_promo_events as promo
from static_data_publish_gate import audit_event_lifecycle_snapshot

NOW = datetime(2026, 12, 2, 1, tzinfo=timezone.utc)
TODAY = date(2026, 12, 2)


class EventRepartitionRecoveryTests(unittest.TestCase):
    def row(self, age):
        end = (TODAY - timedelta(days=age)).isoformat()
        return dict(game="원피스 카드", region="KR", category="event",
                    name_ko=f"행사 {age}", name_native=f"Event {age}",
                    source=f"https://onepiece-cardgame.kr/events.do?id={age}",
                    source_grade="official", reward="공식 안내", condition="공식 확인",
                    start_date=end, end_date=end, claim_deadline=end, lifecycle="current")

    def sync(self, payload):
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(promo, "ROOT", Path(folder)), \
                patch.object(promo, "event_today", return_value=TODAY):
            return promo.refresh_auxiliary_coverage_metadata(copy.deepcopy(payload), write=False)

    def test_real_auxiliary_sync_recovers_archive_boundary_without_faking_freshness(self):
        original = {"updated_at": "2026-10-08T23:35:21+00:00",
                    "items": [self.row(i) for i in (0, 5, 6, 13, 14)], "archive_items": []}
        before = copy.deepcopy(original)
        self.assertIn("ACTIVE_EVENT_ARCHIVE_OVERDUE",
                      {r["code"] for r in audit_event_lifecycle_snapshot(original, now=NOW)})
        result = self.sync(original)
        self.assertEqual(before, original)
        self.assertEqual(["행사 0", "행사 5"], [r["name_ko"] for r in result["items"]])
        self.assertEqual(["행사 6", "행사 13"], [r["name_ko"] for r in result["archive_items"]])
        self.assertEqual(["current", "recently_ended"], [r["lifecycle"] for r in result["items"]])
        self.assertTrue(all(r["lifecycle"] == "archive" for r in result["archive_items"]))
        self.assertEqual(2, result["archive_event_count"])
        self.assertEqual(2, result["expired_event_count"])
        self.assertEqual(1, result["retention_removed_count"])
        self.assertEqual(before["updated_at"], result["updated_at"])
        self.assertEqual({"STALE_EVENT_SNAPSHOT"},
                         {r["code"] for r in audit_event_lifecycle_snapshot(result, now=NOW)})
        again = self.sync(result)
        self.assertEqual(result["items"], again["items"])
        self.assertEqual(result["archive_items"], again["archive_items"])

    def test_claim_deadline_and_unannounced_tracking_are_not_archived_early(self):
        claim = self.row(6)
        claim["claim_deadline"] = TODAY.isoformat()
        watch = dict(self.row(6), name_ko="일정 미정", tracking_only=True,
                     date_precision="unannounced", date_label="미정")
        result = self.sync({"items": [claim, watch], "archive_items": []})
        self.assertEqual(2, len(result["items"]))
        self.assertEqual([], result["archive_items"])
        self.assertNotIn("archive_on", result["items"][1])


if __name__ == "__main__":
    unittest.main()
