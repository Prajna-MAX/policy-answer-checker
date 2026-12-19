# Grounding checker

[Try the live demo](https://prajna-max.github.io/policy-answer-checker/) in your browser. It runs the Python rules locally.

You give it a reference document (here, a made-up refund policy) and an AI answer. It tells you, claim by claim, which parts of the answer the document supports.

The default rules use only the Python standard library. Optional semantic mode runs a local MiniLM natural language inference (NLI) model. Neither mode needs an API key.

## Quick start

From the project folder, run the demo with Python 3.10 or later. No package installation is needed.

```bash
python run_cases.py
```

The demo prints each claim, its verdict, and the closest policy sentence when available. It should finish with `10/10 cases match expectations`.

For example, the checker flags a 60-day return window as `CONTRADICTED` because the policy allows 30 days. Try it yourself with the sample policy.

```
python checker.py --reference data/refund_policy.txt --answer "You have 60 days to return items." --require "30 days"
```

Add `--json` for machine-readable output. From Python: `checker.check(reference, answer, required=[...])`.

Run the rule-based tests with `python -m unittest -v`.

## What it returns

In rules mode the following thresholds apply after numeric and negation checks.

| Verdict | Meaning |
|---|---|
| `SUPPORTED` | at least 75% of the claim's content words appear in one reference sentence |
| `PARTIAL` | 40–75%. The output lists the words the reference doesn't have |
| `UNSUPPORTED` | under 40%, or it uses a number the reference never states |
| `CONTRADICTED` | it matches a reference sentence but gives a different number (60 vs 30 days), or one side says "not" and the other doesn't |

Each verdict comes with its coverage score, the closest reference sentence, and a one-line reason, so you can check the checker.

The overall result is `SUPPORTED`, `PARTIAL`, `UNSUPPORTED`, `CONTRADICTED` or `OFF_TOPIC` (every claim scores under 0.25). Repeat `--require` for each required fact. Its content words and numbers must occur together in one answer sentence with matching negation. Missing facts turn an otherwise supported answer into `PARTIAL`. A contradiction still takes priority.

## How it works

1. Split both texts on sentence boundaries, semicolons and some conjunctions introducing a new subject and verb.
2. For each claim, reduce it to stemmed content words (stopwords, negations and numbers removed) and find the reference sentence that shares the most.
3. Run hard checks before the overlap score decides. Numbers: words like "thirty" are read as 30. Negation: "can't" is read as "can not".

## Example cases (`data/cases.json`)

| Case | Answer (short) | Result |
|---|---|---|
| supported | 30-day return window, refund to original payment in 5 business days | SUPPORTED |
| not_supported | refunds paid in cash at a warehouse, restocking fee | UNSUPPORTED |
| in_between | free label for damaged items ✓, a 10% discount code ✗, store credit ~ | PARTIAL |
| contradicts_number | "60 days" | CONTRADICTED |
| contradicts_negation | "Gift cards are refundable" | CONTRADICTED |
| off_topic | weekend support hours, candles | OFF_TOPIC |
| missing_required_fact | true statement, but leaves out the 30-day window | PARTIAL + missing "30 days" |

Additional cases cover a reversed shipping exception, a return paraphrase and two claims in one sentence. The first three are the core. The rest cover the stretch goals.

## Optional semantic mode

Use Python 3.10+ and run these once with internet access to install dependencies and cache the pinned model.

```
python -m pip install -r requirements-ai.txt
python semantic.py
```

After setup, run offline with

```
python checker.py --semantic --reference data/refund_policy.txt --answer "Gift cards are refundable."
python -m unittest semantic_tests -v
```

In Python, try `check("Shipping is free.", "There is no charge for delivery.", semantic=True)`. The model can support this claim with zero shared content words. Coverage still measures word overlap. The reason shows the model score for decisive predictions.

The model evaluates each policy sentence against the claim. Support requires an entailment score of at least 0.96. Contradiction requires 0.90 and at least 40% word coverage for multi-sentence references. These are heuristic thresholds, not calibrated probabilities. Conflicting predictions trigger review. Inconclusive predictions use overlap to distinguish partial from unsupported. Numeric and explicit exception checks can override the model. Required facts still use rules.

The model can miss paraphrases or infer too much from related concepts. For example, a refund restriction alone may not settle cash redemption. Long pairs over 512 tokens must be split. Inference time grows with the number of sentence pairs.

## Where it gets it wrong

Rules can accept a clearance return by matching a general return policy and missing a separate final-sale restriction. They recognize a few common phrases such as 'send back' but miss unfamiliar synonyms. The exception check covers simple 'unless' rules. Both modes can miss shared subjects, complex conditions and evidence spread across sentences.

## One thing I'd change

I would evaluate both modes on a separate set of human-labelled answers, especially plausible but unsupported promises. I would use those results to tune the thresholds and track false approvals.

## Files

- `semantic.py`, `requirements-ai.txt` and `semantic_tests.py` provide optional local inference, dependencies and integration tests.

- `checker.py`: the checker and its CLI
- `test_checker.py`: unit tests
- `run_cases.py`: readable report of every case
- `data/refund_policy.txt`, `data/cases.json`: the reference and the example cases

## How I built it

I used Codex to improve the word-overlap checker, split compound answers into separate claims, and add regression tests for missing facts and reversed policy exceptions.

One test exposed a false approval. The checker read the 60 in "60 days from delivery" as a list marker and discarded it. With Codex, I fixed the parser to preserve the deadline and added tests for both plain text and numbered lists.

I also used Codex to integrate the optional MiniLM model and test it on paraphrases and contradictions. For example, it recognizes that "Shipping is free" supports "There is no charge for delivery" even though the two sentences share no content words. I kept the numerical checks because a single changed number can reverse a verdict.
