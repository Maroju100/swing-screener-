"""Deterministic backtest harness for the research lab. No model ever produces a number here.

A pre-registration names one setup from scripts/twenty_setups.py (the registry) and the lab
replays it with that module's own rules, data and 5 bps/side cost model. Every result is
MEASURED by replay; nothing is scaled or estimated.
"""
import json, math, os, statistics, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import twenty_setups as M  # noqa: E402

WINDOWS = {                       # fixed before any lab run (commit history shows it)
    'rising':  ('2026-03-13', '2026-06-30'),   # the 8 semis +155%
    'choppy':  ('2026-06-01', '2026-09-30'),   # the 8 semis +1.6%, -34% July drop
    'falling': ('2026-09-01', '2026-12-04'),   # the 8 semis about -28%
    'history': ('2008-01-02', '2025-12-31'),   # 18 years nobody tuned on in this project
}
CAP = 15000.0
_cache = {}


def _data():
    if 'd' not in _cache:
        dates, A = M.load()
        _cache['d'] = (dates, A, M.build(dates, A))
    return _cache['d']


def registry():
    return sorted(_data()[2], key=lambda n: int(n.split()[0]))


def daily_returns(setup, cost_bps=5.0):
    """Daily strategy returns over the whole data set, at the given cost per side."""
    dates, A, S = _data()
    if setup not in S:
        raise KeyError(f'unknown setup {setup!r}; registry: {registry()}')
    old = M.COST
    M.COST = cost_bps / 10000
    try:
        ON, ID, _ = S[setup]
        return dates, M.simulate(dates, A, ON, ID)
    finally:
        M.COST = old


def window_stats(dates, rets, lo, hi):
    r = [x for d, x in zip(dates, rets) if lo <= d <= hi]
    eq, pk, mdd = 1.0, 1.0, 0.0
    for x in r:
        eq *= 1 + x; pk = max(pk, eq); mdd = min(mdd, eq / pk - 1)
    sd = statistics.pstdev(r) if len(r) > 1 else 0.0
    return {'days': len(r), 'return_pct': round((eq - 1) * 100, 2), 'pnl_15k': round(CAP * (eq - 1), 2),
            'max_dd_pct': round(mdd * 100, 2),
            'sharpe': round(statistics.mean(r) / sd * math.sqrt(252), 2) if sd else 0.0}


def run(prereg, window, cost_bps=None):
    """The tester's one tool: replay a pre-registered setup over a named window."""
    lo, hi = WINDOWS[window]
    dates, rets = daily_returns(prereg['setup'], cost_bps if cost_bps is not None else prereg.get('cost_bps', 5.0))
    return {'window': window, 'from': lo, 'to': hi, **window_stats(dates, rets, lo, hi)}


if __name__ == '__main__':
    print(json.dumps(registry(), indent=1))
