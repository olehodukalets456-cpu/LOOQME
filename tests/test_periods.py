"""Regression tests for the daily and monthly Meta ad-report slices."""
import os
import unittest
from datetime import date

os.environ.setdefault("META_ACCESS_TOKEN", "test-only")
os.environ.setdefault("GOOGLE_SHEET_ID", "test-only")
os.environ.setdefault("GOOGLE_CREDENTIALS_JSON", "{}")
from src.sync_meta import build_period_rows


class PeriodTests(unittest.TestCase):
    def test_aggregation(self):
        base = {"direction": "GetBuzz", "campaign_id": "c1", "campaign_name": "GetBuzz",
                "ad_id": "987", "spend": 9, "impressions": 100, "link_clicks": 10,
                "lpv": 7, "leads": 0, "registrations": 2, "trial_starts": 1,
                "purchases": 0, "instagram_follows": None, "purchase_value": None}
        facts = [{**base, "date": "2026-11-01"},
                 {**base, "date": "2026-11-02", "spend": 11,
                  "registrations": 3, "trial_starts": 2},
                 {**base, "date": "2026-12-01", "spend": 5,
                  "registrations": None, "trial_starts": None}]
        daily = build_period_rows(facts, "GetBuzz", "day", date(2026, 12, 1))
        self.assertEqual(len(daily), 31)
        self.assertEqual(daily[0][0], "2026-12-01")
        self.assertEqual(daily[0][6], "")
        self.assertEqual(daily[-1][0], "2026-11-01")
        self.assertEqual(daily[-1][6], 2)
        monthly = build_period_rows(facts, "GetBuzz", "month", date(2026, 12, 1))
        self.assertEqual(len(monthly), 2)
        self.assertEqual(monthly[0][0], "2026-12")
        self.assertEqual(monthly[0][6], "")
        self.assertEqual(monthly[1][0], "2026-11")
        self.assertEqual(monthly[1][1], 20)
        self.assertEqual(monthly[1][6], 5)
        self.assertEqual(monthly[1][7], 3)
        self.assertEqual(monthly[1][21], 0.6)
        self.assertTrue(all(len(x) == 23 for x in daily + monthly))

    def test_not_fabricating_absent_campaigns(self):
        self.assertEqual(build_period_rows([], "THINK", "day", date(2026, 12, 1)), [])


if __name__ == "__main__":
    unittest.main()
