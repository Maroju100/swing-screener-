# Exercise 1: a survivorship check for the skeptic

**Goal:** write `check_survivorship()` in `lab/survivorship.py` by hand, make the tests pass, then wire it into the skeptic.
Time box: 2–3 hours. No AI for the code (reading docs is fine). Ask for a review when done.

## The problem

The first lab tick showed semis momentum at **+6,283% over 2008–2025**. Part of that is real, but part is hindsight:
the 7 semis in the universe were chosen in 2026, knowing they survived and grew. Any strategy that holds them
looks brilliant over 2008–2025, even a dumb one. That is **survivorship bias**.

We can't get point-in-time index membership with the data on hand, so the check uses two practical tests:

1. **Fixed universe.** Every symbol the setup trades must already have data on the window's first day.
   A symbol listed later (SNDK, spun off in 2025) could only be in the universe through hindsight.
2. **Edge over the universe itself.** The setup must beat simply holding its own universe (equal weight),
   risk-adjusted. Holding the universe captures all the hindsight in the choice of stocks, so what's left
   over is the setup's own skill. It must do so **consistently**: in at least 2 of the window's 3 equal thirds,
   not once thanks to one lucky stretch.

## The function

```python
def check_survivorship(dates, strat_rets, hold_rets, universe_first_dates, lo, hi, min_thirds=2):
    """
    dates                list of 'YYYY-MM-DD' strings, ascending
    strat_rets           list of daily strategy returns, same length as dates
    hold_rets            list of daily returns of holding the universe (equal weight), same length
    universe_first_dates {symbol: 'YYYY-MM-DD' of its first day of data}
    lo, hi               window bounds, inclusive, 'YYYY-MM-DD'
    min_thirds           how many of the 3 thirds the setup must win

    returns {'pass': bool, 'detail': str, 'excess_sharpe': float, 'thirds': [float, float, float]}
    """
```

## Rules (the tests check each one)

| # | Rule |
| --- | --- |
| R1 | Use only days with `lo <= date <= hi`. Fewer than 60 such days → raise `ValueError`. |
| R2 | Any symbol whose first date is after `lo` → `pass` is False, and `detail` names each such symbol. |
| R3 | Sharpe = mean(daily) / population stdev(daily) × √252. Zero stdev → Sharpe 0 (no crash). |
| R4 | `excess_sharpe` = strategy Sharpe − hold Sharpe over the whole window, rounded to 2 places. |
| R5 | Split the window's days into 3 consecutive parts: `k = n // 3`; parts `[:k]`, `[k:2k]`, `[2k:]`. `thirds` = the excess Sharpe in each, rounded to 2. |
| R6 | `pass` is True only if R2 found no late symbols, `excess_sharpe > 0`, and at least `min_thirds` of `thirds` are `> 0`. |
| R7 | `detail` contains both Sharpes and the count, e.g. `Sharpe 0.81 vs hold 0.62; beat hold in 2/3 thirds`. |

## Run the tests

```
python3 -m unittest lab.tests.test_survivorship -v
```

They all fail now (the stub raises `NotImplementedError`). You're done when all 8 pass.

## Part 2: wire it into the skeptic

1. In `lab/skeptic.py`, add `check_survivorship_2008_2025` to `review()`, over the `history` window.
   You need the universe's hold returns: `twenty_setups.build()` returns `(ON, ID, universe)` per setup;
   equal-weight hold = `simulate()` with weight `1/len(universe)` on every symbol every day.
   First dates: the first date each symbol has data in `twenty_setups.load()`.
2. This changes the skeptic, so it's a **new version**. Do NOT just re-run the old trials and replace their
   results. Add `"skeptic_version": 2` to new ledger entries and explain in the commit message why.
3. Re-run on fresh pre-registrations (copy the 18 with new ids ending `-v2`).

## Questions to answer in writing (for the review)

1. Before you run Part 2, predict: which setups will pass this check? Write it down, then compare.
2. Why compare Sharpe and not total return? Which setups would that be unfair to?
3. This check doesn't fully remove survivorship bias. What's left, and what data would fix it?
4. Why must a skeptic change be a new version instead of a re-run of old trials?
