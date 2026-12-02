"""Offline regression tests; do not use actual Meta or Google credentials."""
import os
import unittest

os.environ.setdefault("META_ACCESS_TOKEN", "test-token-not-valid")
os.environ.setdefault("GOOGLE_SHEET_ID", "test")
os.environ.setdefault("GOOGLE_CREDENTIALS_JSON", "{}")
from src.sync_meta import classify, first_action, merge_rows, summarise

class SyncTests(unittest.TestCase):
    def test_routing_order(self):
        self.assertEqual(classify("THINK | promo reels"), "THINK")
        self.assertEqual(classify("DO | LOOQME-REPORTS | META"), "Reports")
        self.assertEqual(classify("LOOQME - GETBUZZ | META"), "GetBuzz")
        self.assertEqual(classify("LOOQME | lead generation"), "LOOQME Hub")
        self.assertEqual(classify("MISC | promo"), "Unmapped")

    def test_aliases_are_not_added_twice(self):
        metrics = {"omni_purchase": 3, "purchase": 3}
        self.assertEqual(first_action(metrics, ["omni_purchase", "purchase"], 0), 3)

    def test_optional_trial_remains_missing(self):
        self.assertIsNone(first_action({}, ["start_trial"]))
        self.assertEqual(first_action({"start_trial": 0}, ["start_trial"]), 0)

    def test_day_ad_merge(self):
        old = [{"date": "2026-11-01", "ad_id": "123", "direction": "GetBuzz"},
               {"date": "2026-11-30", "ad_id": "444", "direction": "Reports"}]
        fresh = [{"date": "2026-11-30", "ad_id": "444", "direction": "GetBuzz"}]
        from datetime import date
        x = merge_rows(old, fresh, date(2026, 11, 29))
        self.assertEqual(len(x), 2)
        self.assertEqual(x[-1]["direction"], "GetBuzz")

    def test_ad_aggregation(self):
        base = {"direction": "GetBuzz", "campaign_id": "c1", "campaign_name": "GetBuzz",
                "ad_id": "987", "ad_name": "Trial", "adset_name": "Broad",
                "creative_url": "", "registrations": 2, "trial_starts": None,
                "spend": 10, "impressions": 100, "link_clicks": 10,
                "leads": 0, "lpv": 8, "purchases": 0, "instagram_follows": None}
        a = [{**base, "date": "2026-11-30"},
             {**base, "date": "2026-12-01", "spend": 7, "registrations": 1}]
        group = summarise(a, ("direction", "ad_id"), None)[0]
        self.assertEqual(group["spend"], 17)
        self.assertEqual(group["registrations"], 3)
        self.assertIsNone(group["trial_starts"])
        self.assertEqual(group["last_date"], "2026-12-01")

if __name__ == "__main__":
    unittest.main()
