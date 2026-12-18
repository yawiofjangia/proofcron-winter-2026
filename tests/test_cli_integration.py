"""Subprocess CLI integration tests."""

import subprocess
import sys
import unittest


ROOT = "/home/hatch/workspace/make-money/code-olympics/repo"


class TestCliIntegration(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "proofcron", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_validate_ok(self):
        r = self.run_cli("validate", "0 * * * *")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "OK")
        self.assertEqual(r.stderr, "")

    def test_validate_json(self):
        r = self.run_cli("--format", "json", "validate", "@daily")
        self.assertEqual(r.returncode, 0)
        self.assertIn('"status":"ok"', r.stdout.replace(" ", ""))

    def test_next_text(self):
        r = self.run_cli(
            "next",
            "0 * * * *",
            "--from",
            "2026-01-01T10:30:00Z",
            "--tz",
            "UTC",
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("2026-01-01T11:00:00", r.stdout)

    def test_next_proof_json(self):
        r = self.run_cli(
            "--format",
            "json",
            "next",
            "0 9 * * *",
            "--from",
            "2026-01-01T00:00:00Z",
            "--tz",
            "UTC",
            "--proof",
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("proof", r.stdout)

    def test_match_true(self):
        r = self.run_cli(
            "match",
            "0 0 1 1 *",
            "--at",
            "2026-01-01T00:00:00Z",
            "--tz",
            "UTC",
        )
        self.assertEqual(r.stdout.strip(), "true")

    def test_stderr_format_on_parse_error(self):
        r = self.run_cli("validate", "60 * * * *")
        self.assertEqual(r.returncode, 64)
        self.assertIn("proofcron: ERROR", r.stderr)
        self.assertEqual(r.stdout, "")

    def test_B_NTH_ZERO(self):
        r = self.run_cli("next", "0 * * * *", "--nth", "0")
        self.assertEqual(r.returncode, 66)

    def test_B_AMBIGUOUS_BOTH_WITH_NEXT(self):
        r = self.run_cli(
            "next",
            "0 * * * *",
            "--dst-ambiguous",
            "both",
        )
        self.assertEqual(r.returncode, 66)


if __name__ == "__main__":
    unittest.main()