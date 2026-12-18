"""Hostile inputs per DESIGN §3.5 and boundary IDs §6.1."""

import subprocess
import sys
import unittest

from proofcron.errors import ProofCronError
from proofcron.parse import parse_expression
from proofcron.tzutil import load_timezone

ROOT = "/home/hatch/workspace/make-money/code-olympics/repo"


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "proofcron", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


class TestHostileInputs(unittest.TestCase):
    def test_B_EMPTY_EXPR(self):
        with self.assertRaises(ProofCronError):
            parse_expression("")
        r = cli("next")
        self.assertIn(r.returncode, (2, 64))

    def test_malformed_few_fields(self):
        r = cli("validate", "* * *")
        self.assertEqual(r.returncode, 64)

    def test_malformed_minute_60(self):
        r = cli("validate", "60 * * * *")
        self.assertEqual(r.returncode, 64)

    def test_malformed_hyphen_range(self):
        r = cli("validate", "1-5-3 * * * *")
        self.assertEqual(r.returncode, 64)

    def test_malformed_alias(self):
        r = cli("validate", "@nope")
        self.assertEqual(r.returncode, 64)

    def test_malformed_question(self):
        r = cli("validate", "? * * * *")
        self.assertEqual(r.returncode, 64)

    def test_B_TZ_INVALID(self):
        with self.assertRaises(ProofCronError) as ctx:
            load_timezone("Not/A_Zone")
        self.assertEqual(ctx.exception.code, "E_TZ")

    def test_tz_fixed_offset(self):
        with self.assertRaises(ProofCronError) as ctx:
            load_timezone("UTC+5")
        self.assertEqual(ctx.exception.code, "E_TZ")

    def test_B_ISO_INVALID_cli(self):
        r = cli(
            "match",
            "* * * * *",
            "--at",
            "2026-13-40T25:99:00",
        )
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_ISO", r.stderr)

    def test_B_LIMIT_NO_MATCH(self):
        r = cli(
            "next",
            "0 0 31 2 *",
            "--limit",
            "4y",
            "--from",
            "2020-01-01T00:00:00Z",
        )
        self.assertEqual(r.returncode, 65)
        self.assertIn("proofcron: ERROR", r.stderr)

    def test_B_FEB_31(self):
        r = cli("next", "0 0 31 2 *", "--limit", "1y")
        self.assertEqual(r.returncode, 65)


if __name__ == "__main__":
    unittest.main()