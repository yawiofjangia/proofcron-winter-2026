"""DST spring gap (skip) tests."""

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.schedule import match_instant
from proofcron.search import next_fire


class TestDstGap(unittest.TestCase):
    def test_B_DST_GAP_SPRING_match_false(self):
        tz = ZoneInfo("America/New_York")
        # 2020-03-08 02:30 does not exist
        inst = datetime(2020, 3, 8, 6, 30, 0, tzinfo=timezone.utc)
        self.assertFalse(match_instant("0 30 2 8 3 *", inst, tz))

    def test_gap_skipped_in_next(self):
        tz = ZoneInfo("America/New_York")
        anchor = datetime(2020, 3, 8, 6, 0, 0, tzinfo=timezone.utc)
        # Every minute at :00 during 2am gap
        n = next_fire("0 2 * 8 0", anchor, tz)
        wall = n.astimezone(tz)
        # Should be 3:00 AM EDT or after, not 2:00 in gap
        self.assertTrue(wall.hour >= 3 or wall.month > 3)


if __name__ == "__main__":
    unittest.main()