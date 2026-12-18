"""Explain and proof JSON schema tests."""

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from proofcron.explain import explain_at
from proofcron.parse import parse_expression
from proofcron.proof import build_proof
from proofcron.search import next_fire


class TestExplainProof(unittest.TestCase):
    def test_proof_keys(self):
        tz = ZoneInfo("America/New_York")
        cron = parse_expression("0 30 9 * * MON-FRI")
        anchor = datetime(2026, 3, 9, 14, 0, 0, tzinfo=timezone.utc)
        inst = next_fire(cron, anchor, tz)
        proof = build_proof(cron, inst, tz, anchor)
        for key in (
            "expr_normalized",
            "tz",
            "anchor_utc",
            "instant_utc",
            "nth",
            "dst_ambiguous",
            "match",
            "dst",
        ):
            self.assertIn(key, proof)
        m = proof["match"]
        self.assertIn("dom_dow_or", m)
        self.assertIn("dow_matched", m)

    def test_fold_proof_dst(self):
        tz = ZoneInfo("America/New_York")
        cron = parse_expression("30 1 1 11 *")
        loc_inst = datetime(2020, 11, 1, 5, 30, 0, tzinfo=timezone.utc)
        proof = build_proof(cron, loc_inst, tz, loc_inst)
        self.assertEqual(proof["dst"]["kind"], "ambiguous_local_time")
        self.assertTrue(proof["dst"]["ambiguous"])

    def test_why_not_earlier(self):
        tz = ZoneInfo("UTC")
        cron = parse_expression("0 * * * *")
        at = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        data = explain_at(cron, at, tz, why_not_earlier_minutes=120)
        self.assertTrue(data["matched"])
        self.assertIsNotNone(data.get("why_not_earlier"))


if __name__ == "__main__":
    unittest.main()