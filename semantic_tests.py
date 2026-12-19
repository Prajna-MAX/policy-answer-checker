"""Run explicitly with python -m unittest semantic_tests -v after model setup."""
import unittest

from checker import check, SUPPORTED, CONTRADICTED, UNSUPPORTED


class SemanticTests(unittest.TestCase):
    def test_zero_overlap_paraphrase(self):
        report = check("Shipping is free.", "There is no charge for delivery.", semantic=True)
        self.assertEqual(report.claims[0].coverage, 0)
        self.assertEqual(report.overall, SUPPORTED)

    def test_policy(self):
        from test_checker import REFERENCE

        report = check(REFERENCE, "Gift cards are refundable. "
                       "Gift cards cannot be exchanged for cash. We sell candles.", semantic=True)
        self.assertEqual(report.claims[0].verdict, CONTRADICTED)
        self.assertNotEqual(report.claims[1].verdict, SUPPORTED)
        self.assertEqual(report.claims[2].verdict, UNSUPPORTED)

    def test_deadline_guard(self):
        report = check("Returns accepted within 30 days.", "Returns accepted within 60 days.",
                       semantic=True)
        self.assertEqual(report.overall, CONTRADICTED)
