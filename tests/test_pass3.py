"""Pass 3 hardening: ISO, overflow, ASCII digits, dow ranges, verify-proof, fuzz."""

from __future__ import annotations

import io
import json
import os
import random
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from datetime import datetime, timezone

from proofcron.cli import main
from proofcron.errors import ProofCronError
from proofcron.iso import parse_iso
from proofcron.parse import parse_expression
from proofcron.proof import build_proof
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cli(*args, env=None):
    return subprocess.run(
        [sys.executable, "-m", "proofcron", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
    )


def run_main(argv: list[str]) -> int:
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    code = 0
    try:
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            main(argv)
    except SystemExit as e:
        code = int(e.code) if e.code is not None else 1
    return code, buf_out.getvalue(), buf_err.getvalue()


class TestIsoOffsetPass3(unittest.TestCase):
    def test_offset_hours_24_rejected(self):
        r = cli("next", "* * * * *", "--from", "2026-01-01T00:00:00+24:00")
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_ISO", r.stderr)
        self.assertEqual(r.stdout, "")
        self.assertNotIn("Traceback", r.stderr)

    def test_offset_minutes_60_rejected(self):
        with self.assertRaises(ProofCronError) as ctx:
            parse_iso("2026-01-01T00:00:00+00:60")
        self.assertEqual(ctx.exception.code, "E_ISO")
        self.assertIn("minutes", ctx.exception.message)

    def test_date_only_midnight_z(self):
        p = parse_iso("2026-01-01Z")
        self.assertEqual(p.instant_utc, datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc))

    def test_space_separator(self):
        p = parse_iso("2026-01-01 00:00:00Z")
        self.assertEqual(p.instant_utc.hour, 0)

    def test_unicode_digit_in_iso_rejected(self):
        r = cli("next", "* * * * *", "--from", "٢026-01-01T00:00:00Z")
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_ISO", r.stderr)


class TestOverflowPass3(unittest.TestCase):
    def test_next_near_9999_no_traceback(self):
        r = cli("next", "0 0 1 1 *", "--from", "9999-06-01T00:00:00Z")
        self.assertEqual(r.returncode, 65)
        self.assertIn("E_LIMIT", r.stderr)
        self.assertNotIn("Traceback", r.stderr)


class TestAsciiDigitsPass3(unittest.TestCase):
    def test_arabic_indic_minute_rejected(self):
        r = cli("validate", "١ * * * *")
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_PARSE", r.stderr)
        self.assertEqual(r.stdout, "")


class TestDowRangePass3(unittest.TestCase):
    def test_B_DOW_RANGE_5_7(self):
        c = parse_expression("0 0 * * 5-7")
        self.assertEqual(c.dow, frozenset({0, 5, 6}))

    def test_B_DOW_RANGE_0_7(self):
        c = parse_expression("0 0 * * 0-7")
        self.assertEqual(c.dow, frozenset(range(0, 7)))

    def test_B_DOW_RANGE_7_7(self):
        c = parse_expression("0 0 * * 7-7")
        self.assertEqual(c.dow, frozenset({0}))

    def test_B_DOW_RANGE_SUN_SAT(self):
        c = parse_expression("0 0 * * SUN-SAT")
        self.assertEqual(c.dow, frozenset(range(0, 7)))

    def test_B_DOW_RANGE_1_7(self):
        c = parse_expression("0 0 * * 1-7")
        self.assertEqual(c.dow, frozenset({0, 1, 2, 3, 4, 5, 6}))

    def test_fri_sun_still_rejected(self):
        with self.assertRaises(ProofCronError):
            parse_expression("0 0 * * FRI-SUN")


class TestDstAmbiguousEnvPass3(unittest.TestCase):
    def test_B_ENV_DST_AMBIGUOUS_INVALID(self):
        env = {**os.environ, "PROOFCRON_DST_AMBIGUOUS": "nope"}
        r = cli("match", "* * * * *", "--at", "2026-01-01T00:00:00Z", env=env)
        self.assertEqual(r.returncode, 66)
        self.assertIn("E_CONFLICT", r.stderr)


class TestVerifyProofPass3(unittest.TestCase):
    def test_pipe_next_verify(self):
        r = cli(
            "next",
            "0 9 * * *",
            "--format",
            "json",
            "--from",
            "2026-01-01T00:00:00Z",
            "--tz",
            "UTC",
            "--proof",
        )
        self.assertEqual(r.returncode, 0)
        v = subprocess.run(
            [sys.executable, "-m", "proofcron", "verify-proof", "-"],
            cwd=ROOT,
            input=r.stdout,
            capture_output=True,
            text=True,
        )
        self.assertEqual(v.returncode, 0, v.stderr)
        self.assertEqual(v.stdout.strip(), "OK")

    def test_tamper_instant_fails(self):
        tz = ZoneInfo("UTC")
        cron = parse_expression("0 12 * * *")
        anchor = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        inst = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        proof = build_proof(cron, inst, tz, anchor, nth=1)
        proof["instant_utc"] = "2026-01-01T12:01:00+00:00"
        raw = json.dumps({"proof": proof})
        r = subprocess.run(
            [sys.executable, "-m", "proofcron", "verify-proof", "-"],
            cwd=ROOT,
            input=raw,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 65)
        self.assertIn("verification failed", r.stderr)

    def test_malformed_json_exit_64(self):
        proc = subprocess.run(
            [sys.executable, "-m", "proofcron", "verify-proof", "-"],
            cwd=ROOT,
            input="{",
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 64)
        self.assertEqual(proc.stdout, "")


class TestIsoSantiagoGapPass3(unittest.TestCase):
    def test_date_only_on_chile_gap_day(self):
        """2016-09-11 date-only at midnight — first instant after gap (if skipped)."""
        r = cli(
            "next",
            "0 0 * * *",
            "--from",
            "2016-09-10T12:00:00Z",
            "--tz",
            "America/Santiago",
            "--format",
            "json",
        )
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertIn("2016-09-11", data["next"])


class TestNoTracebackFuzzPass3(unittest.TestCase):
    FUZZ_SEED = 0x50524F4F
    ALLOWED_EXITS = {0, 2, 64, 65, 66}

    def test_fuzz_hostile_cli_corpus(self):
        rng = random.Random(self.FUZZ_SEED)
        corpus_size = 300
        expr_pool = [
            "* * * * *",
            "60 * * * *",
            "0 0 * * FRI-SUN",
            "١ * * * *",
            "?" * 3,
            "",
            "x" * 600,
        ]
        iso_pool = [
            "2026-01-01T00:00:00Z",
            "2026-01-01T00:00:00+24:00",
            "not-iso",
            "٢026-01-01T00:00:00Z",
            "9999-06-01T00:00:00Z",
        ]
        for i in range(corpus_size):
            mode = i % 5
            if mode == 0:
                expr = rng.choice(expr_pool) + (rng.choice(["", " ", "\xff"]) if i % 7 == 0 else "")
                argv = ["validate", expr]
            elif mode == 1:
                argv = [
                    "next",
                    rng.choice(expr_pool) or "* * * * *",
                    "--from",
                    rng.choice(iso_pool),
                ]
            elif mode == 2:
                argv = ["match", "* * * * *", "--at", rng.choice(iso_pool)]
            elif mode == 3:
                argv = ["verify-proof", "-"]
            else:
                argv = ["explain", "0 * * * *", "--at", rng.choice(iso_pool)]
            if mode == 3:
                stdin = rng.choice(["", "{", '{"x":1}', "not json"])
                with mock.patch("sys.stdin", io.StringIO(stdin)):
                    code, out, err = run_main(argv)
            else:
                code, out, err = run_main(argv)
            self.assertIn(
                code,
                self.ALLOWED_EXITS,
                msg=f"argv={argv!r} exit={code} err={err[:200]!r}",
            )
            self.assertNotIn("Traceback", err)
            if code != 0:
                self.assertEqual(out, "")
            self.assertNotIn("E_INTERNAL", err)


class TestProofOffsetFormat(unittest.TestCase):
    def test_negative_offset_formatted_as_hh_mm(self):
        code, out, _ = run_main(
            [
                "next", "0 9 * * *", "--from", "2026-01-01T00:00:00Z",
                "--tz", "America/New_York", "--format", "json", "--proof",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["proof"]["dst"]["offset"], "-05:00")

    def test_fractional_hour_offset_formatted_as_hh_mm(self):
        code, out, _ = run_main(
            [
                "next", "0 0 * * *", "--from", "2026-01-01T00:00:00Z",
                "--tz", "Asia/Kathmandu", "--format", "json", "--proof",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["proof"]["dst"]["offset"], "+05:45")


if __name__ == "__main__":
    unittest.main()