"""Grounding checker: which claims in an AI answer does a reference document support?

Deterministic, stdlib only. The approach, per claim:

1. Find the reference sentence with the highest content-word overlap.
2. Coverage = share of the claim's content words found in that sentence.
3. Hard checks that override coverage:
   - numbers: a number in the claim that the matched sentence states differently
     -> CONTRADICTED; a number the reference never mentions -> UNSUPPORTED.
   - negation: claim and matched sentence disagree on "not/never/no" while
     overlapping heavily -> CONTRADICTED.
4. Otherwise coverage decides: SUPPORTED / PARTIAL / UNSUPPORTED.

Usage:
    python checker.py --reference policy.txt --answer "Text of the answer."
    python checker.py --reference policy.txt --answer-file answer.txt --require "30 days"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field

SUPPORTED = "SUPPORTED"
PARTIAL = "PARTIAL"
UNSUPPORTED = "UNSUPPORTED"
CONTRADICTED = "CONTRADICTED"

SUPPORT_THRESHOLD = 0.75
PARTIAL_THRESHOLD = 0.40
OFF_TOPIC_THRESHOLD = 0.25  # every claim below this -> the answer is about something else

STOPWORDS = set("""
a an the and or but if then so of to in on at by for from with within into
is are was were be been being am do does did have has had will would can could
shall should may might must it its this that these those there here we you your
our us they them their he she his her i me my all any each every some such as
than too very just also only about up out over after before per via what which
who whom when where how please thank thanks happy help glad sure yes
""".split())

NEGATIONS = {"not", "no", "never", "none", "cannot", "without", "nor", "non"}

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "fourteen": 14, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100,
}


@dataclass
class ClaimVerdict:
    claim: str
    verdict: str
    coverage: float
    evidence: str | None
    reason: str


@dataclass
class Report:
    claims: list[ClaimVerdict]
    missing_required: list[str] = field(default_factory=list)

    @property
    def overall(self) -> str:
        verdicts = {c.verdict for c in self.claims}
        if not self.claims:
            return UNSUPPORTED
        if CONTRADICTED in verdicts:
            return CONTRADICTED
        if verdicts == {SUPPORTED} and not self.missing_required:
            return SUPPORTED
        if verdicts == {UNSUPPORTED}:
            if all(c.coverage < OFF_TOPIC_THRESHOLD for c in self.claims):
                return "OFF_TOPIC"
            return UNSUPPORTED
        return PARTIAL

    def to_dict(self) -> dict:
        return {
            "overall": self.overall,
            "claims": [asdict(c) for c in self.claims],
            "missing_required": self.missing_required,
        }


# ---------- text helpers ----------

def split_sentences(text: str) -> list[str]:
    # Split on sentence-ending punctuation and on line breaks / bullets.
    parts = re.split(r"(?<=[.!?])\s+|[;\n]+", text)
    out = []
    for p in parts:
        # A bare leading number can be the deadline or price being checked.
        p = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", p).strip()
        # Split only when the next clause looks like a subject plus a verb.
        # Keep noun lists and shared predicates such as "and cannot be returned".
        clauses = re.split(
            r",?\s+(?:and|but|yet)\s+(?!(?:can|cannot|must|will|are|is|be|not)\b)"
            r"(?=(?:[a-z'-]+\s+){1,4}(?:is|are|can|cannot|must|will|may|have|has|"
            r"pay|pays|receive|receives|offer|offers|include|includes|cost|costs)\b)",
            p, flags=re.I,
        )
        out.extend(c for c in clauses if tokenize(c))
    return out


def stem(word: str) -> str:
    # Crude suffix stripping; enough to match refund/refunds/refunded.
    for suffix in ("ing", "ed", "es", "s", "ly"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def words(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("can't", "can not").replace("n't", " not")
    text = re.sub(r"\bsend back\b", "return", text)
    text = re.sub(r"\b(?:get (?:your )?)?money back\b", "refund", text)
    text = re.sub(r"\bpurchases?\b", "item", text)
    text = re.sub(r"\bdays\b", "day", text)
    return re.findall(r"[a-z]+(?:-[a-z]+)?|\d+(?:\.\d+)?", text)


def tokenize(text: str) -> set[str]:
    """Content words, stemmed, excluding stopwords, negations and numbers."""
    return {
        stem(w) for w in words(text)
        if w not in STOPWORDS and w not in NEGATIONS
        and w not in NUMBER_WORDS and not w[0].isdigit()
    }


def numbers(text: str) -> set[float]:
    found = set()
    for w in words(text):
        if w[0].isdigit():
            found.add(float(w))
        elif w in NUMBER_WORDS:
            found.add(float(NUMBER_WORDS[w]))
    return found


def is_negated(text: str) -> bool:
    return any(w in NEGATIONS for w in words(text))


def numeric_conflict(claim: str, evidence: str) -> bool:
    # A price cannot contradict a deadline just because both have numbers.
    def units(text):
        return set(re.findall(r"[$€£%]|\b(?:day|week|month|hour|year)s?\b",
                              text.lower().replace("days", "day")))

    left, right = numbers(claim), numbers(evidence)
    return bool(left and right and left.isdisjoint(right) and units(claim) == units(evidence))


# ---------- core ----------

def exception_conflict(claim: str, evidence: str) -> bool:
    """Compare the action and condition separately for explicit 'unless' rules."""
    rule = re.split(r"\bunless\b", evidence, maxsplit=1, flags=re.I)
    parts = re.split(r"\b(?:even\s+)?(?:if|when)\b", claim, maxsplit=1, flags=re.I)
    if len(rule) != 2 or len(parts) != 2:
        return False
    action, condition = parts
    # A matching condition reverses "unless" only if the action stays affirmative
    # (or both actions are negative). Ignore unmatched or negated conditions.
    terms = tokenize(condition)
    return (
        tokenize(rule[0]) <= tokenize(action)
        and bool(terms)
        and terms <= tokenize(rule[1])
        and is_negated(condition) == is_negated(rule[1])
        and is_negated(action) == is_negated(rule[0])
    )


def check_claim(claim: str, ref_sentences: list[str], ref_numbers: set[float]) -> ClaimVerdict:
    claim_tokens = tokenize(claim)
    best, best_cov = None, 0.0
    for sent in ref_sentences:
        cov = len(claim_tokens & tokenize(sent)) / len(claim_tokens)
        if cov > best_cov:
            best, best_cov = sent, cov
    cov = round(best_cov, 2)

    if best and exception_conflict(claim, best):
        return ClaimVerdict(claim, CONTRADICTED, cov, best,
                            "the claim applies the rule where the reference makes an exception")

    claim_nums = numbers(claim)
    if claim_nums and best and best_cov >= PARTIAL_THRESHOLD:
        best_nums = numbers(best)
        if numeric_conflict(claim, best):
            return ClaimVerdict(claim, CONTRADICTED, cov, best,
                                f"numbers differ: answer says {fmt(claim_nums)}, reference says {fmt(best_nums)}")
    unknown = claim_nums - ref_numbers
    if unknown:
        return ClaimVerdict(claim, UNSUPPORTED, cov, best,
                            f"number(s) {fmt(unknown)} never appear in the reference")

    if best and best_cov >= SUPPORT_THRESHOLD and is_negated(claim) != is_negated(best):
        if re.search(r"\bunless\b", best, re.I) and re.search(r"\b(if|when)\b", claim, re.I):
            return ClaimVerdict(claim, PARTIAL, cov, best, "conditional wording needs review")
        return ClaimVerdict(claim, CONTRADICTED, cov, best,
                            "same topic, but one side is negated and the other is not")

    if best_cov >= SUPPORT_THRESHOLD:
        return ClaimVerdict(claim, SUPPORTED, cov, best, "claim's key terms appear in the reference")
    if best_cov >= PARTIAL_THRESHOLD:
        missing = claim_tokens - tokenize(best)
        return ClaimVerdict(claim, PARTIAL, cov, best,
                            f"partly matches; not in reference: {', '.join(sorted(missing))}")
    return ClaimVerdict(claim, UNSUPPORTED, cov, best if best_cov > 0 else None,
                        "no reference sentence covers this claim")


def fmt(nums: set[float]) -> str:
    return ", ".join(str(int(n)) if n.is_integer() else str(n) for n in sorted(nums))


def semantic_claim(claim: str, sentences: list[str], ref_numbers: set[float]) -> ClaimVerdict:
    from semantic import predict

    baseline = check_claim(claim, sentences, ref_numbers)
    if not sentences or numbers(claim) - ref_numbers:
        return baseline
    if baseline.evidence and baseline.coverage >= PARTIAL_THRESHOLD and numeric_conflict(claim, baseline.evidence):
        return baseline
    if baseline.evidence and exception_conflict(claim, baseline.evidence):
        return baseline

    scores = predict(sentences, claim)
    tokens = tokenize(claim)
    # Contradictions against unrelated policy sentences are common. Only use
    # them when the subjects overlap, or the policy contains a single rule.
    candidates = []
    for sent, score in zip(sentences, scores):
        overlap = len(tokens & tokenize(sent)) / len(tokens)
        if score["entailment"] >= 0.96 and numbers(claim) <= numbers(sent):
            candidates.append((score["entailment"], SUPPORTED, sent, overlap))
        if score["contradiction"] >= 0.90 and (overlap >= 0.4 or len(sentences) == 1):
            candidates.append((score["contradiction"], CONTRADICTED, sent, overlap))

    if candidates:
        confidence, verdict, evidence, overlap = max(candidates)
        if len({c[1] for c in candidates}) > 1:
            return ClaimVerdict(claim, PARTIAL, round(overlap, 2), evidence,
                                "model found conflicting evidence, needs review")
        label = "entailment" if verdict == SUPPORTED else "contradiction"
        return ClaimVerdict(claim, verdict, round(overlap, 2), evidence,
                            f"local NLI model: {label} score {confidence:.3f}")
    return ClaimVerdict(claim, PARTIAL if baseline.coverage >= PARTIAL_THRESHOLD else UNSUPPORTED,
                        baseline.coverage, baseline.evidence, "no decisive semantic evidence")


def check(reference: str, answer: str, required: list[str] | None = None, *,
          semantic: bool = False) -> Report:
    ref_sentences = split_sentences(reference)
    ref_numbers = numbers(reference)
    evaluate = semantic_claim if semantic else check_claim
    claims = [evaluate(c, ref_sentences, ref_numbers) for c in split_sentences(answer)]

    missing = []
    for fact in required or []:
        fact_tokens, fact_nums = tokenize(fact), numbers(fact)
        if not any(
            fact_tokens <= tokenize(c.claim)
            and fact_nums <= numbers(c.claim)
            and is_negated(fact) == is_negated(c.claim)
            for c in claims
        ):
            missing.append(fact)
    return Report(claims, missing)


# ---------- CLI ----------

def format_report(report: Report) -> str:
    lines = [f"Overall: {report.overall}", ""]
    for c in report.claims:
        lines.append(f"[{c.verdict}] (coverage {c.coverage:.2f}) {c.claim}")
        lines.append(f"    why: {c.reason}")
        if c.evidence:
            lines.append(f"    closest reference: {c.evidence}")
    if report.missing_required:
        lines.append("")
        lines.append("Required facts missing from the answer:")
        lines += [f"  - {f}" for f in report.missing_required]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Check an AI answer against a reference document.")
    p.add_argument("--reference", required=True, help="path to the reference text file")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--answer", help="the answer text")
    g.add_argument("--answer-file", help="path to a file holding the answer")
    p.add_argument("--require", action="append", default=[],
                   help="a fact the answer must state (repeatable)")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    p.add_argument("--semantic", action="store_true", help="use the local MiniLM inference model")
    args = p.parse_args(argv)

    with open(args.reference, encoding="utf-8") as f:
        reference = f.read()
    if args.answer_file:
        with open(args.answer_file, encoding="utf-8") as f:
            answer = f.read()
    else:
        answer = args.answer

    try:
        report = check(reference, answer, args.require, semantic=args.semantic)
    except (ImportError, OSError) as exc:
        p.error(f"{exc}. For semantic mode run python -m pip install -r requirements-ai.txt "
                "and then python semantic.py")
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(report.to_dict(), indent=2) if args.json else format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
