"""ISO parsing tests."""

import unittest
from datetime import timezone
from zoneinfo import ZoneInfo

from proofcron.errors import ProofCronError
from proofcron.iso import parse_iso
from proofcron.tzutil import localize_naive_wall


class TestISO(unittest.TestCase):
    def test_z_suffix(self):
        p = parse_iso("2026-06-01T12:00:00Z")
        self.assertEqual(p.instant_utc.year, 2026)

    def test_offset(self):
        p = parse_iso("2026-06-01T12:00:00+09:00")
        self.assertEqual(p.instant_utc.hour, 3)

    def test_fractional_seconds(self):
        p = parse_iso("2026-06-01T12:00:00.5Z")
        self.assertEqual(p.instant_utc.microsecond, 500000)

    def test_naive_with_tz(self):
        tz = ZoneInfo("Asia/Tokyo")
        p = parse_iso("2026-06-01T09:00:00", default_tz=tz)
        self.assertTrue(p.is_naive_wall)
        loc = localize_naive_wall(p.naive_wall, tz)
        self.assertEqual(loc.instant.astimezone(timezone.utc).hour, 0)

    def test_B_ISO_INVALID(self):
        with self.assertRaises(ProofCronError) as ctx:
            parse_iso("2026-13-40T25:99:00")
        self.assertEqual(ctx.exception.code, "E_ISO")


if __name__ == "__main__":
    unittest.main()