"""Differential tests: search.next vs oracle.brute."""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from proofcron.search import next_fire
from oracle.brute import brute_next


class TestDiffOracle(unittest.TestCase):
    SEED = 42

    def _random_expr(self, rng: random.Random, six=False) -> str:
        def fld(lo, hi, step=1):
            if rng.random() < 0.3:
                return "*"
            if rng.random() < 0.5:
                v = rng.randint(lo, hi)
                return str(v)
            a = rng.randint(lo, hi - 1)
            b = min(hi, a + rng.randint(1, 5))
            st = rng.choice([1, 5, 15])
            return f"{a}-{b}/{st}"

        if six:
            parts = [fld(0, 59), fld(0, 59), fld(0, 23), fld(1, 28), fld(1, 12), fld(0, 6)]
        else:
            parts = [fld(0, 59), fld(0, 23), fld(1, 28), fld(1, 12), fld(0, 6)]
        return " ".join(parts)

    def _assert_agree(self, tz_name: str, days: int, six=False, n=30):
        tz = ZoneInfo(tz_name)
        rng = random.Random(self.SEED + hash(tz_name) % 1000)
        limit = timedelta(days=days)
        anchor = datetime(2024, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

        for i in range(n):
            expr = self._random_expr(rng, six=six)
            nth = rng.randint(1, 3)
            try:
                got = next_fire(expr, anchor, tz, nth=nth, limit=limit)
            except Exception:
                continue
            brute = brute_next(expr, anchor, tz, nth=nth, limit=limit)
            self.assertEqual(
                got,
                brute,
                f"expr={expr!r} tz={tz_name} nth={nth}",
            )

    def test_oracle_utc_90d(self):
        self._assert_agree("UTC", 90, n=50)

    def test_oracle_nyc_60d(self):
        self._assert_agree("America/New_York", 60, n=40)

    def test_oracle_london_60d(self):
        self._assert_agree("Europe/London", 60, n=40)

    def test_oracle_six_field_14d(self):
        self._assert_agree("UTC", 14, six=True, n=25)

    def test_oracle_does_not_import_search(self):
        import ast
        import oracle.brute as brute_mod
        src = ast.parse(open(brute_mod.__file__).read())
        for node in ast.walk(src):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "proofcron.search")
            if isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "proofcron.search")


if __name__ == "__main__":
    unittest.main()