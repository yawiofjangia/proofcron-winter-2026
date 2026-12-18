"""Field matching and dom/dow OR tests."""

import unittest
from datetime import datetime

from proofcron.fields import match_day, match_wall_components
from proofcron.parse import parse_expression


class TestFields(unittest.TestCase):
    def test_B_DOM_DOW_OR_dom_hit(self):
        cron = parse_expression("0 0 15 * 1")  # 15th OR Monday
        dt = datetime(2026, 3, 15, 0, 0)  # Sunday 15th — dom only
        d = match_day(cron, dt)
        self.assertTrue(d.day_ok)
        self.assertTrue(d.dom_matched)

    def test_B_DOM_DOW_OR_dow_hit(self):
        cron = parse_expression("0 0 15 * 1")
        dt = datetime(2026, 3, 16, 0, 0)  # Monday not 15th
        d = match_day(cron, dt)
        self.assertTrue(d.day_ok)
        self.assertTrue(d.dow_matched)

    def test_dom_only_star_dow(self):
        cron = parse_expression("0 0 15 * *")
        dt = datetime(2026, 3, 16, 0, 0)
        self.assertFalse(match_day(cron, dt).day_ok)

    def test_B_LEAP_FEB_29(self):
        cron = parse_expression("0 0 29 2 *")
        self.assertTrue(
            match_wall_components(cron, 2024, 2, 29, 0, 0, 0)
        )
        self.assertFalse(
            match_wall_components(cron, 2023, 2, 29, 0, 0, 0)
        )


if __name__ == "__main__":
    unittest.main()