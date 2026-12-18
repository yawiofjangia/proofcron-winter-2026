"""Pass 2 regressions, DST witnesses, hostile probes, and performance guards."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.errors import ProofCronError
from proofcron.explain import explain_at
from proofcron.parse import parse_expression
from proofcron.proof import build_match_witness, build_proof
from proofcron.search import next_fire
from proofcron.tzutil import DstKind, localize_naive_wall, wall_to_instant

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cli(*args, env=None):
    return subprocess.run(
        [sys.executable, "-m", "proofcron", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
    )


class TestPass2Regression(unittest.TestCase):
    def test_explain_rules_match_proof_five_field(self):
        tz = ZoneInfo("Asia/Tokyo")
        cron = parse_expression("30 9 * * MON-FRI")
        at = datetime(2026, 12, 21, 0, 30, 0, tzinfo=timezone.utc)
        exp = explain_at(cron, at, tz)
        proof = build_proof(cron, at, tz, at)
        for field in ("second", "minute", "hour", "dom", "month", "dow"):
            er = next(x for x in exp["fields"] if x["field"] == field)
            pr = proof["match"][field]
            self.assertEqual(er["requirement"], pr["rule"], field)
            self.assertEqual(er["actual"], pr["value"], field)

    def test_explain_rules_match_proof_six_field(self):
        tz = ZoneInfo("UTC")
        cron = parse_expression("15 30 9 * * MON")
        at = datetime(2026, 6, 1, 9, 30, 15, tzinfo=timezone.utc)
        exp = explain_at(cron, at, tz)
        proof = build_proof(cron, at, tz, at)
        for field in ("second", "minute", "hour", "dom", "month", "dow"):
            er = next(x for x in exp["fields"] if x["field"] == field)
            pr = proof["match"][field]
            self.assertEqual(er["requirement"], pr["rule"], field)

    def test_tokyo_proof_dst_standard(self):
        tz = ZoneInfo("Asia/Tokyo")
        cron = parse_expression("0 0 * * *")
        anchor = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
        inst = next_fire(cron, anchor, tz)
        proof = build_proof(cron, inst, tz, anchor)
        self.assertEqual(proof["dst"]["kind"], "standard")
        self.assertFalse(proof["dst"]["ambiguous"])

    def test_gap_from_raises_edst(self):
        r = cli(
            "next",
            "30 2 * * *",
            "--from",
            "2020-03-08T02:30:00",
            "--tz",
            "America/New_York",
        )
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_DST", r.stderr)
        self.assertEqual(r.stdout, "")

    def test_gap_explain_wall_preserved(self):
        r = cli(
            "explain",
            "30 2 * * *",
            "--at",
            "2020-03-08T02:30:00",
            "--tz",
            "America/New_York",
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("2020-03-08T02:30:00", r.stdout)
        self.assertIn("nonexistent_local_time", r.stdout)
        self.assertNotIn("03:30", r.stdout)


class TestDstWitness(unittest.TestCase):
    def test_ny_fold_earlier_later(self):
        tz = ZoneInfo("America/New_York")
        loc_e = wall_to_instant(2020, 11, 1, 1, 30, 0, tz, "earlier")
        loc_l = wall_to_instant(2020, 11, 1, 1, 30, 0, tz, "later")
        self.assertEqual(loc_e.kind, DstKind.FOLD)
        self.assertEqual(loc_l.kind, DstKind.FOLD)
        self.assertNotEqual(loc_e.instant, loc_l.instant)

    def test_ny_gap_nonexistent(self):
        tz = ZoneInfo("America/New_York")
        loc = wall_to_instant(2020, 3, 8, 2, 30, 0, tz)
        self.assertEqual(loc.kind, DstKind.GAP)

    def test_sydney_october_fold(self):
        tz = ZoneInfo("Australia/Sydney")
        # 2020-10-04 02:30 first pass after spring forward gap
        loc = wall_to_instant(2020, 10, 4, 2, 30, 0, tz)
        self.assertIsNone(loc.instant)


class TestHostilePass2(unittest.TestCase):
    def test_limit_garbage(self):
        for bad in ("0d", "9y", "1w", "abc"):
            r = cli("next", "* * * * *", "--limit", bad)
            self.assertEqual(r.returncode, 64, bad)
            self.assertIn("E_LIMIT", r.stderr)
        r = cli("next", "* * * * *", "--limit=-1d")
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_LIMIT", r.stderr)

    def test_nth_huge_rejected(self):
        r = cli("next", "@yearly", "--nth", "100000", "--from", "2020-01-01T00:00:00Z")
        self.assertEqual(r.returncode, 66)

    def test_nth_non_integer(self):
        r = cli("next", "* * * * *", "--nth", "x")
        self.assertEqual(r.returncode, 2)

    def test_env_invalid_tz(self):
        r = cli("next", "* * * * *", env={**os.environ, "PROOFCRON_TZ": "Not/A_Zone"})
        self.assertEqual(r.returncode, 64)
        self.assertIn("E_TZ", r.stderr)

    def test_env_invalid_dst_overridden_by_cli(self):
        env = {**os.environ, "PROOFCRON_DST_AMBIGUOUS": "nope"}
        r = cli("match", "* * * * *", "--at", "2026-01-01T00:00:00Z", "--dst-ambiguous", "earlier", env=env)
        self.assertEqual(r.returncode, 0)

    def test_env_invalid_dst_ambiguous(self):
        env = {**os.environ, "PROOFCRON_DST_AMBIGUOUS": "nope"}
        r = cli("match", "* * * * *", "--at", "2026-01-01T00:00:00Z", env=env)
        self.assertEqual(r.returncode, 66)
        self.assertIn("E_CONFLICT", r.stderr)
        self.assertIn("invalid", r.stderr.lower())

    def test_json_error_stdout_empty(self):
        r = cli("validate", "60 * * * *", "--format", "json")
        self.assertEqual(r.returncode, 64)
        self.assertEqual(r.stdout.strip(), "")

    def test_quiet_suppresses_proof_suffix(self):
        r = cli(
            "next",
            "@daily",
            "--from",
            "2026-01-01T00:00:00Z",
            "--proof",
            "-q",
        )
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("[proof:", r.stdout)

    def test_why_not_earlier_blocking_minute(self):
        r = cli(
            "explain",
            "0 12 * * *",
            "--at",
            "2026-01-01T12:00:00Z",
            "--tz",
            "UTC",
            "--why-not-earlier",
            "180",
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("why-not-earlier", r.stdout)
        self.assertIn("blocked by hour", r.stdout)
        self.assertIn("-180min", r.stdout)

    def test_why_not_earlier_negative(self):
        r = cli("explain", "* * * * *", "--at", "2026-01-01T00:00:00Z", "--why-not-earlier", "-1")
        self.assertEqual(r.returncode, 66)

    def test_match_fold_both(self):
        tz = ZoneInfo("America/New_York")
        loc = wall_to_instant(2020, 11, 1, 1, 30, 0, tz, "both")
        self.assertTrue(loc.both_instants)
        r = cli(
            "match",
            "30 1 * * *",
            "--at",
            loc.both_instants[0].isoformat(),
            "--tz",
            "America/New_York",
            "--dst-ambiguous",
            "both",
        )
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "true")

    def test_next_nth_fold_policies_differ(self):
        args = (
            "next",
            "30 1 * 11 *",
            "--from",
            "2020-10-31T12:00:00Z",
            "--tz",
            "America/New_York",
            "--nth",
            "1",
        )
        e = cli(*args, "--dst-ambiguous", "earlier")
        l = cli(*args, "--dst-ambiguous", "later")
        self.assertEqual(e.returncode, 0)
        self.assertEqual(l.returncode, 0)
        self.assertNotEqual(e.stdout.strip(), l.stdout.strip())

    def test_parse_step_zero(self):
        with self.assertRaises(ProofCronError):
            parse_expression("*/0 * * * *")

    def test_parse_slash_zero(self):
        with self.assertRaises(ProofCronError):
            parse_expression("0/0 * * * *")

    def test_parse_empty_list_item(self):
        r = cli("validate", "1,,2 * * * *")
        self.assertEqual(r.returncode, 64)

    def test_parse_dow_seven_alone(self):
        c = parse_expression("0 0 * * 7")
        self.assertIn(0, c.dow)

    def test_parse_at_daily_case_insensitive(self):
        r = cli("validate", "@DAILY")
        self.assertEqual(r.returncode, 0)


class TestPerformanceGuards(unittest.TestCase):
    def test_leap_feb_29_finish_fast(self):
        t0 = time.perf_counter()
        next_fire("0 0 29 2 *", datetime(2025, 1, 1, tzinfo=timezone.utc), ZoneInfo("UTC"))
        self.assertLess(time.perf_counter() - t0, 1.0)

    def test_unsatisfiable_feb_31_fast_fail(self):
        t0 = time.perf_counter()
        with self.assertRaises(ProofCronError):
            next_fire(
                "0 0 31 2 *",
                datetime(2025, 1, 1, tzinfo=timezone.utc),
                ZoneInfo("UTC"),
            )
        self.assertLess(time.perf_counter() - t0, 1.0)

    def test_nth_10000_completes_quickly(self):
        t0 = time.perf_counter()
        next_fire(
            "* * * * *",
            datetime(2020, 1, 1, tzinfo=timezone.utc),
            ZoneInfo("UTC"),
            nth=10_000,
        )
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.0)

    def test_nth_100000_guard(self):
        t0 = time.perf_counter()
        r = cli("next", "@yearly", "--nth", "100000", "--from", "2020-01-01T00:00:00Z")
        elapsed = time.perf_counter() - t0
        self.assertEqual(r.returncode, 66)
        self.assertLess(elapsed, 1.0)


if __name__ == "__main__":
    unittest.main()