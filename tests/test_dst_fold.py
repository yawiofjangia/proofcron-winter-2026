"""DST fall fold (earlier/later) tests."""

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.schedule import match_instant
from proofcron.tzutil import wall_to_instant


class TestDstFold(unittest.TestCase):
    def setUp(self):
        self.tz = ZoneInfo("America/New_York")

    def test_B_DST_FOLD_FALL_EARLIER(self):
        loc_e = wall_to_instant(2020, 11, 1, 1, 30, 0, self.tz, "earlier")
        loc_l = wall_to_instant(2020, 11, 1, 1, 30, 0, self.tz, "later")
        self.assertIsNotNone(loc_e.instant)
        self.assertIsNotNone(loc_l.instant)
        diff = abs(
            (loc_e.instant - loc_l.instant).total_seconds()
        )
        self.assertEqual(diff, 3600)

    def test_B_DST_FOLD_FALL_LATER(self):
        loc_l = wall_to_instant(2020, 11, 1, 1, 30, 0, self.tz, "later")
        self.assertEqual(loc_l.fold, 1)

    def test_match_respects_policy(self):
        loc_e = wall_to_instant(2020, 11, 1, 1, 30, 0, self.tz, "earlier")
        self.assertTrue(
            match_instant(
                "30 1 * 11 0",
                loc_e.instant,
                self.tz,
                ambiguous="earlier",
            )
        )


if __name__ == "__main__":
    unittest.main()