"""Tests for lab/survivorship.py (Exercise 1). Run: python3 -m unittest lab.tests.test_survivorship -v"""
import datetime as dt
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from survivorship import check_survivorship  # noqa: E402

LO, HI = '2010-01-04', '2011-03-01'


def business_days(start, n):
    d, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


DATES = business_days(LO, 300)            # 300 days, all inside the window
HI = DATES[-1]
_rng = random.Random(42)
HOLD = [_rng.gauss(0.0004, 0.012) for _ in DATES]
UNIVERSE_OK = {'AAA': '2005-01-03', 'BBB': '2009-06-01'}


def run(strat, hold=HOLD, universe=UNIVERSE_OK, dates=DATES, lo=LO, hi=None, **kw):
    return check_survivorship(dates, strat, hold, universe, lo, hi or HI, **kw)


class TestSurvivorship(unittest.TestCase):

    def test_result_shape(self):
        r = run([h + 0.001 for h in HOLD])
        self.assertEqual(set(r), {'pass', 'detail', 'excess_sharpe', 'thirds'})
        self.assertIsInstance(r['pass'], bool)
        self.assertEqual(len(r['thirds']), 3)

    def test_consistent_edge_passes(self):            # R4, R5, R6
        r = run([h + 0.001 for h in HOLD])
        self.assertTrue(r['pass'], r['detail'])
        self.assertGreater(r['excess_sharpe'], 0)
        self.assertTrue(all(t > 0 for t in r['thirds']), r['thirds'])
        self.assertIn('3/3', r['detail'])           # R7

    def test_identical_to_hold_fails(self):           # R6: no edge means excess 0, not > 0
        r = run(list(HOLD))
        self.assertFalse(r['pass'])
        self.assertEqual(r['excess_sharpe'], 0)

    def test_one_lucky_third_fails(self):             # R5, R6: overall edge from one stretch only
        k = len(HOLD) // 3
        strat = [h + (0.004 if i < k else -0.0005) for i, h in enumerate(HOLD)]
        r = run(strat)
        self.assertGreater(r['excess_sharpe'], 0, 'overall edge should look positive')
        self.assertFalse(r['pass'], r['detail'])
        self.assertIn('1/3', r['detail'])

    def test_late_symbol_fails_and_is_named(self):    # R2
        universe = dict(UNIVERSE_OK, SNDK='2025-02-13')
        r = run([h + 0.001 for h in HOLD], universe=universe)
        self.assertFalse(r['pass'])
        self.assertIn('SNDK', r['detail'])
        self.assertNotIn('AAA', r['detail'])

    def test_days_outside_window_are_ignored(self):   # R1
        before = business_days('2009-01-01', 200)
        dates = before + DATES
        strat = [0.02] * len(before) + list(HOLD)      # huge fake gains before the window
        hold = [0.0] * len(before) + list(HOLD)
        r = run(strat, hold=hold, dates=dates)
        self.assertEqual(r['excess_sharpe'], 0)
        self.assertFalse(r['pass'])

    def test_too_few_days_raises(self):               # R1
        with self.assertRaises(ValueError):
            run(list(HOLD[:59]), hold=list(HOLD[:59]), dates=DATES[:59], hi=DATES[58])

    def test_cash_hold_does_not_crash(self):          # R3: zero stdev means Sharpe 0
        r = run([h + 0.001 for h in HOLD], hold=[0.0] * len(HOLD))
        self.assertTrue(r['pass'], r['detail'])
        self.assertIn('vs hold 0.00', r['detail'])


if __name__ == '__main__':
    unittest.main()
