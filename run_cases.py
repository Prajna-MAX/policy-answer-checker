"""Run every example case and print the checker's verdicts next to the expected ones."""

import json
from pathlib import Path

from checker import check, format_report

HERE = Path(__file__).parent


def main() -> int:
    reference = (HERE / "data" / "refund_policy.txt").read_text(encoding="utf-8")
    cases = json.loads((HERE / "data" / "cases.json").read_text(encoding="utf-8"))
    failures = 0
    for case in cases:
        report = check(reference, case["answer"], case.get("required"))
        got = [c.verdict for c in report.claims]
        ok = report.overall == case["expected_overall"] and got == case["expected_claims"]
        if "expected_missing" in case:
            ok = ok and report.missing_required == case["expected_missing"]
        failures += not ok
        print(f"=== {case['name']}  [{'PASS' if ok else 'FAIL'}]  expected {case['expected_overall']}")
        print(f"Answer: {case['answer']}")
        print(format_report(report))
        print()
    print(f"{len(cases) - failures}/{len(cases)} cases match expectations")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
