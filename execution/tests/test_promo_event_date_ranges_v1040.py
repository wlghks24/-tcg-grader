"""Offline regression for existing promo date parsers and discovery bounds."""
import datetime as dt
import unittest
from unittest.mock import patch

import update_promo_events as promo


class PromoEventDateRangeTests(unittest.TestCase):
    def test_local_range_complete_and_abbreviated(self):
        cases = {
            "2026.12.04 ~ 2026.12.08": ("2026-12-04", "2026-12-08"),
            "2026-12-04 - 2026-12-08": ("2026-12-04", "2026-12-08"),
            "2026년 12월 4일 ~ 2026년 12월 8일": ("2026-12-04", "2026-12-08"),
            "2026年12月4日(金)～2026年12月8日(火)": ("2026-12-04", "2026-12-08"),
            "2026.12.4 ~ 8": ("2026-12-04", "2026-12-08"),
            "2026.12.4 ~ 8일 30명": ("2026-12-04", "2026-12-08"),
            "2026.12.4 ~ 8日 30人": ("2026-12-04", "2026-12-08"),
            "2026.12.4 ~ 12월 8일": ("2026-12-04", "2026-12-08"),
            "2026년 12월 28일 ~ 1월 4일": ("2026-12-28", "2027-01-04"),
            "2026.12.28 ~ 2027.1.4": ("2026-12-28", "2027-01-04"),
            "2027.12.28 ~ 2.29": ("2027-12-28", "2028-02-29"),
        }
        with patch.object(promo, "event_today", return_value=dt.date(2026, 12, 1)):
            for label, expected in cases.items():
                with self.subTest(label=label):
                    self.assertEqual(promo.explicit_local_date_range(label), expected)
                    self.assertEqual(promo.detail_date_range(label), expected)
                    self.assertEqual(promo.date_range(label), expected)

    def test_invalid_end_is_not_a_partial_day(self):
        for label in ("2026.12.04 ~ 2026.12.03", "2026.12.04 ~ 2025.12.08",
                      "2026.12.04 ~ 2026.12.32", "2026.12.04 ~ 2026.12",
                      "2026.12.04 ~ 2026", "2026.12.04 ~ 3", "2026.12.04 ~ 12:00",
                      "2026.12.04 ~ 2026년 8일", "2026年12月4日～2026年12月32日",
                      "2026.12.28 ~ 2.29", "2026.12.04 ~ 2026.13.01",
                      "2026.12.04 ~ 12 : 30", "2026.12.04 ~ 12일 : 30",
                      "2026.12.04 ~ 8일 9일", "2026.12.04 ~ 12일~13일"):
            with self.subTest(label=label):
                self.assertIsNone(promo.explicit_local_date_range(label))
                self.assertIsNone(promo.date_range(label))
                self.assertIsNone(promo.detail_date_range(label))

    def test_event_window(self):
        with patch.object(promo, "event_today", return_value=dt.date(2026, 12, 1)):
            self.assertTrue(promo._within_event_window(("2026-12-04", "2026-12-08")))
            for dates in (("2026-11-01", "2026-11-30"), ("2028-12-01", "2028-12-02"),
                          ("2026-12-01", "2027-12-08"), ("2026-12-08", "2026-12-04")):
                with self.subTest(dates=dates):
                    self.assertFalse(promo._within_event_window(dates))

    def test_discovery_rejects_stale_or_out_of_window_detail(self):
        root = "https://onepiece-cardgame.kr/events.do"
        target = "https://onepiece-cardgame.kr/test"
        markup = '<a href="/test">원피스 카드 공식 행사 안내</a>'
        for detail in ("2026.11.01 ~ 2026.11.30", "2028.12.01 ~ 2028.12.02",
                       "2026.12.01 ~ 2027.12.08"):
            with self.subTest(detail=detail), patch.object(
                    promo, "event_today", return_value=dt.date(2026, 12, 1)), patch.object(
                    promo, "safe_read_text", return_value='{}'), patch.object(
                    promo, "fetch", side_effect={root: markup, target: detail}.__getitem__) as fetch:
                rows, errors = promo.discover(("KR", "원피스 카드", root))
                self.assertEqual([], rows)
                self.assertTrue(any("event date evidence missing" in error for error in errors))
                self.assertEqual(2, fetch.call_count)


if __name__ == "__main__":
    unittest.main()
