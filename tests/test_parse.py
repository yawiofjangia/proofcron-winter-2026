"""Unit tests for cron parsing."""

import unittest

from proofcron.errors import ProofCronError
from proofcron.parse import parse_expression


class TestParse(unittest.TestCase):
    def test_five_field_wildcard(self):
        c = parse_expression("* * * * *")
        self.assertFalse(c.has_seconds)
        self.assertEqual(c.minute, frozenset(range(60)))

    def test_six_field(self):
        c = parse_expression("15 30 9 * * MON")
        self.assertTrue(c.has_seconds)
        self.assertIn(15, c.second)

    def test_aliases(self):
        c = parse_expression("@daily")
        self.assertEqual(c.hour, frozenset({0}))
        self.assertEqual(c.minute, frozenset({0}))

    def test_month_names(self):
        c = parse_expression("0 0 1 JAN,JUL *")
        self.assertEqual(c.month, frozenset({1, 7}))

    def test_dow_names(self):
        c = parse_expression("0 0 * * MON-FRI")
        self.assertEqual(c.dow, frozenset({1, 2, 3, 4, 5}))

    def test_dow_zero_and_seven(self):
        c = parse_expression("0 0 * * 0")
        self.assertIn(0, c.dow)
        c7 = parse_expression("0 0 * * 7")
        self.assertIn(0, c7.dow)

    def test_step_star(self):
        c = parse_expression("*/15 * * * *")
        self.assertIn(0, c.minute)
        self.assertIn(15, c.minute)
        self.assertIn(45, c.minute)
        self.assertNotIn(14, c.minute)

    def test_vixie_single_with_step(self):
        c = parse_expression("2/5 * * * *")
        self.assertIn(2, c.minute)
        self.assertIn(7, c.minute)

    def test_list_dedup(self):
        c = parse_expression("0,0,5 * * * *")
        self.assertEqual(sorted(c.minute), [0, 5])

    def test_B_FEW_FIELDS(self):
        with self.assertRaises(ProofCronError) as ctx:
            parse_expression("* * *")
        self.assertEqual(ctx.exception.exit_code, 64)

    def test_B_BAD_RANGE(self):
        with self.assertRaises(ProofCronError) as ctx:
            parse_expression("0 0 * * FRI-SUN")
        self.assertIn("FRI-SUN", ctx.exception.message)

    def test_reject_question(self):
        with self.assertRaises(ProofCronError) as ctx:
            parse_expression("? * * * *")
        self.assertIn("?", ctx.exception.message)

    def test_reject_L(self):
        with self.assertRaises(ProofCronError):
            parse_expression("L * * * *")

    def test_B_EXPR_TOO_LONG(self):
        with self.assertRaises(ProofCronError):
            parse_expression("0," * 400 + " * * * *")

    def test_B_LIST_OVERFLOW(self):
        items = ",".join(str(i % 60) for i in range(65))
        with self.assertRaises(ProofCronError) as ctx:
            parse_expression(f"{items} * * * *")
        self.assertEqual(ctx.exception.code, "E_RANGE")

    def test_step_zero(self):
        with self.assertRaises(ProofCronError):
            parse_expression("*/0 * * * *")

    def test_invalid_alias(self):
        with self.assertRaises(ProofCronError):
            parse_expression("@nope")

    def test_out_of_range_minute(self):
        with self.assertRaises(ProofCronError) as ctx:
            parse_expression("60 * * * *")
        self.assertEqual(ctx.exception.code, "E_RANGE")


if __name__ == "__main__":
    unittest.main()