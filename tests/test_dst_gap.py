"""DST spring gap (skip) tests."""

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.search import next_fire
from proofcron.tzutil import wall_to_instant


class TestDstGap(unittest.TestCase):
    def test_B_DST_GAP_SPRING_match_false(self):
        tz = ZoneInfo("America/New_York")
        loc = wall_to_instant(2020, 3, 8, 2, 30, 0, tz)
        self.assertIsNone(loc.instant)

    def test_gap_skipped_in_next(self):
        tz = ZoneInfo("America/New_York")
        anchor = datetime(2020, 3, 7, 12, 0, 0, tzinfo=timezone.utc)
        n = next_fire("30 2 * * *", anchor, tz)
        wall = n.astimezone(tz)
        self.assertEqual(wall.isoformat()[:16], "2020-03-09T02:30")

    def test_gap_regression_cli_class(self):
        tz = ZoneInfo("America/New_York")
        anchor = datetime(2020, 3, 7, 12, 0, 0, tzinfo=timezone.utc)
        n = next_fire("30 2 * * *", anchor, tz)
        self.assertEqual(n.astimezone(tz).hour, 2)
        self.assertEqual(n.astimezone(tz).day, 9)


if __name__ == "__main__":
    unittest.main()