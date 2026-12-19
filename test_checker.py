import json
import unittest
from pathlib import Path

from checker import CONTRADICTED, SUPPORTED, UNSUPPORTED, check, main

HERE = Path(__file__).parent
REFERENCE = (HERE / "data" / "refund_policy.txt").read_text(encoding="utf-8")
CASES = json.loads((HERE / "data" / "cases.json").read_text(encoding="utf-8"))


class ExampleCases(unittest.TestCase):
    def test_each_case_matches_expected_verdicts(self):
        for case in CASES:
            with self.subTest(case=case["name"]):
                report = check(REFERENCE, case["answer"], case.get("required"))
                self.assertEqual([c.verdict for c in report.claims], case["expected_claims"])
                self.assertEqual(report.overall, case["expected_overall"])
                if "expected_missing" in case:
                    self.assertEqual(report.missing_required, case["expected_missing"])


class Behaviour(unittest.TestCase):
    def test_unless_rule_is_preserved(self):
        rule = "Customers pay return shipping unless the item arrived damaged or defective."
        self.assertEqual(check(REFERENCE, rule).overall, SUPPORTED)
        claim = "Customers do not pay return shipping if the item arrived damaged."
        self.assertNotEqual(check(REFERENCE, claim).overall, CONTRADICTED)

    def test_semicolon_separates_claims(self):
        report = check(REFERENCE, "Gift cards are not refundable; delivery costs $99.")
        self.assertEqual([c.verdict for c in report.claims], [SUPPORTED, UNSUPPORTED])

    def test_shared_predicate_stays_together(self):
        claim = "Clearance items are final sale and cannot be returned."
        self.assertEqual([c.claim for c in check(REFERENCE, claim).claims], [claim])

    def test_leading_deadline_survives_list_cleanup(self):
        for prefix in ("", "1. ", "2) ", "- "):
            with self.subTest(prefix=prefix):
                report = check(REFERENCE, prefix + "60 days from delivery.")
                self.assertEqual(report.overall, CONTRADICTED)
                self.assertEqual(report.claims[0].claim, "60 days from delivery.")

    def test_curly_apostrophe(self):
        self.assertEqual(check(REFERENCE, "Gift cards aren’t refundable.").overall, SUPPORTED)

    def test_required_fact_must_be_stated_together_with_matching_negation(self):
        for answer in ("You have 30 items. Delivery takes 5 days.", "You do not have 30 days."):
            with self.subTest(answer=answer):
                self.assertEqual(check(REFERENCE, answer, ["30 days"]).missing_required, ["30 days"])

    def test_number_word_matches_digit(self):
        report = check(REFERENCE, "Returns are accepted within thirty days of delivery.")
        self.assertEqual(report.claims[0].verdict, SUPPORTED)

    def test_invented_number_is_unsupported(self):
        report = check(REFERENCE, "Refunds include a 15% bonus.")
        self.assertEqual(report.claims[0].verdict, UNSUPPORTED)

    def test_contraction_counts_as_negation(self):
        report = check(REFERENCE, "Clearance items are final sale and can be returned.")
        self.assertEqual(report.claims[0].verdict, CONTRADICTED)

    def test_empty_answer(self):
        self.assertEqual(check(REFERENCE, "").overall, UNSUPPORTED)

    def test_cli_runs(self):
        ref = str(HERE / "data" / "refund_policy.txt")
        self.assertEqual(main(["--reference", ref, "--answer", "Gift cards are not refundable."]), 0)


if __name__ == "__main__":
    unittest.main()
