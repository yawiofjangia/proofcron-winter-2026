"""Golden next-fire cases (UTC, Tokyo, NYC, Sydney)."""

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.search import next_fire


class TestNextGolden(unittest.TestCase):
    def test_hourly_utc(self):
        tz = ZoneInfo("UTC")
        anchor = datetime(2026, 1, 1, 10, 30, 0, tzinfo=timezone.utc)
        n = next_fire("0 * * * *", anchor, tz)
        self.assertEqual(
            n, datetime(2026, 1, 1, 11, 0, 0, tzinfo=timezone.utc)
        )

    def test_strictly_after_anchor_on_fire(self):
        tz = ZoneInfo("UTC")
        anchor = datetime(2026, 1, 1, 11, 0, 0, tzinfo=timezone.utc)
        n = next_fire("0 * * * *", anchor, tz)
        self.assertEqual(
            n, datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        )

    def test_asia_tokyo(self):
        tz = ZoneInfo("Asia/Tokyo")
        anchor = datetime(2026, 3, 1, 0, 0, 0, tzinfo=timezone.utc)
        n = next_fire("30 9 * * *", anchor, tz)
        wall = n.astimezone(tz)
        self.assertEqual((wall.hour, wall.minute), (9, 30))

    def test_mon_fri_workday(self):
        tz = ZoneInfo("UTC")
        # Saturday 2026-01-03
        anchor = datetime(2026, 1, 3, 8, 0, 0, tzinfo=timezone.utc)
        n = next_fire("0 9 * * MON-FRI", anchor, tz)
        wall = n.astimezone(tz)
        self.assertEqual(wall.weekday(), 0)  # Monday
        self.assertEqual(wall.hour, 9)

    def test_six_field_seconds(self):
        tz = ZoneInfo("UTC")
        anchor = datetime(2026, 1, 1, 0, 0, 30, tzinfo=timezone.utc)
        n = next_fire("0 0 12 * * *", anchor, tz)
        self.assertEqual(
            n, datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        )

    def test_australia_sydney_summer(self):
        tz = ZoneInfo("Australia/Sydney")
        anchor = datetime(2026, 1, 15, 0, 0, 0, tzinfo=timezone.utc)
        n = next_fire("0 10 * * *", anchor, tz)
        wall = n.astimezone(tz)
        self.assertEqual(wall.hour, 10)

    def test_nz_auckland(self):
        tz = ZoneInfo("Pacific/Auckland")
        anchor = datetime(2026, 4, 5, 0, 0, 0, tzinfo=timezone.utc)
        n = next_fire("0 8 * * *", anchor, tz)
        self.assertIsNotNone(n)


if __name__ == "__main__":
    unittest.main()