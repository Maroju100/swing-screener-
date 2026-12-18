# Exercise 2: try to fool the skeptic

**Goal:** write tests in `lab/tests/test_skeptic_adversarial.py` that feed the skeptic strategies built to cheat,
and prove it rejects them. You write both the cheating strategies and the tests. Time box: 2–3 hours.

A reviewer's real job is to find how a system can be fooled. If one of your cheats gets through, that's a
**finding**, not a failure: write it up and propose the fix.

## Build these four cheats

Each is a list of daily returns over the same dates as the real data (`harness.daily_returns()` gives you the dates).
Make the skeptic's functions accept them directly: you may need a small refactor so a check can take returns
instead of a setup name. That refactor is part of the exercise.

| # | Cheat | How to build it | Which check should catch it |
| --- | --- | --- | --- |
| C1 | **Look-ahead** | Use tomorrow's SPY return to decide today's position: long if tomorrow is up. | Something should; which one? If none does, why? |
| C2 | **Tuned to the test window** | Pick, by looking at the 2026 data, the 5 best days for SPY and be long only those days. | 2008–2025 history should expose it. |
| C3 | **Lucky streak** | Flat all the time except one great month. | Bootstrap and the "thirds" consistency test. |
| C4 | **Hidden leverage** | SPY returns × 3. | Nothing checks leverage yet. Does anything catch it? |

## For each cheat, write

1. A test asserting the skeptic rejects it, naming the check that should fire.
2. If it is NOT rejected: keep the test, mark it `@unittest.expectedFailure`, and write in a comment what check
   is missing.

## Questions for the review

1. Look-ahead (C1) produces absurd returns. Why is "too good to be true" not a check you can write down
   precisely? What is the real defence against look-ahead? (Hint: it's in how the harness fills orders.)
2. Which cheat was hardest to catch, and why?
3. For C4, what is the right fix: a check on returns, or a rule in the harness?
