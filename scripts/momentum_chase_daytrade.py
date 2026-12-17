#!/usr/bin/env python3
"""Momentum-chase day trade: buy when a stock is rising sharply, sell when it falls.

Asked 2026-12-17: "test a day trading setup that is just based on the fact that if
stocks are going up sharply we buy and if they are falling we sell, what is the pl
over last 3 months".

PRE-REGISTERED RULES (fixed and committed before the first run; nothing tuned after):
- Universe: AMD, MU, WDC, SNDK, TSM, INTC, LRCX, STX. 5-minute regular-session bars,
  split-adjusted (data/semis_5min_2026-09-10_2026-12-16.json).
- Window: 2026-09-16 .. 2026-12-16 (last 3 months, 64 sessions).
- Capital: $10,000 paper, $1,250 per symbol, each symbol traded independently.
- Signal at each bar close: m = close / close 3 bars earlier - 1 (the last 15 minutes).
- LONG-ONLY (primary): flat and m >= +T -> buy. Long and m <= -T -> sell.
- LONG/SHORT (variant): as above, plus flat and m <= -T -> short; short and m >= +T -> cover.
- Fills at the NEXT bar's open (no look-ahead). No new entries in the last 30 minutes.
  Everything still open is closed at the last bar's close each day (no overnight).
- Thresholds T = 0.3%, 0.5% (primary), 1.0%; all three are reported, none chosen.
- Costs: 5 bps per side (primary) and 0 bps for reference.
- Checks reported: full window, each half, each month.
- Benchmark: holding the same $1,250 slices from the window's first open to last close.

Run: python3 scripts/momentum_chase_daytrade.py -> data/research/momentum_chase_daytrade.json
"""
import json, os, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data', 'semis_5min_2026-09-10_2026-12-16.json')
OUT = os.path.join(ROOT, 'data', 'research', 'momentum_chase_daytrade.json')
SYMS = ['AMD', 'MU', 'WDC', 'SNDK', 'TSM', 'INTC', 'LRCX', 'STX']
START, END = '2026-09-16', '2026-12-16'
SLICE = 1250.0
LOOKBACK = 3
NO_ENTRY_LAST_BARS = 6


def load():
    d = json.load(open(DATA))['bars']
    days = {}
    for s in SYMS:
        by = collections.defaultdict(list)
        for t, o, h, l, c, v in d[s]:
            day = t[:10]
            if START <= day <= END:
                by[day].append((t, o, c))
        days[s] = by
    return days


def run_day(bars, T, cost, allow_short):
    """Returns list of trade P&L fractions (net of cost) for one symbol-day."""
    trades = []
    pos = 0      # +1 long, -1 short
    entry = None
    pending = None  # action to execute at next bar open
    n = len(bars)
    for i in range(n):
        t, o, c = bars[i]
        if pending is not None:
            act = pending
            pending = None
            if act == 'exit':
                r = (o / entry - 1) * pos
                trades.append(r - 2 * cost)
                pos, entry = 0, None
            elif act in ('long', 'short'):
                pos = 1 if act == 'long' else -1
                entry = o
        if i >= LOOKBACK and i < n - 1:
            m = c / bars[i - LOOKBACK][2] - 1
            can_enter = i < n - 1 - NO_ENTRY_LAST_BARS
            if pos == 1 and m <= -T:
                pending = 'exit'
            elif pos == -1 and m >= T:
                pending = 'exit'
            elif pos == 0 and can_enter:
                if m >= T:
                    pending = 'long'
                elif allow_short and m <= -T:
                    pending = 'short'
    if pos != 0:
        r = (bars[-1][2] / entry - 1) * pos
        trades.append(r - 2 * cost)
    return trades


def simulate(days, T, cost, allow_short):
    daily = collections.defaultdict(float)
    per_sym = collections.defaultdict(float)
    ntr = wins = 0
    for s in SYMS:
        for day, bars in days[s].items():
            for r in run_day(bars, T, cost, allow_short):
                pnl = SLICE * r
                daily[day] += pnl
                per_sym[s] += pnl
                ntr += 1
                wins += r > 0
    return daily, per_sym, ntr, wins


def summarize(daily, sessions):
    def tot(ds):
        return round(sum(daily.get(d, 0.0) for d in ds), 2)
    half = len(sessions) // 2
    months = collections.OrderedDict()
    for d in sessions:
        months.setdefault(d[:7], []).append(d)
    vals = [daily.get(d, 0.0) for d in sessions]
    eq = peak = mdd = 0.0
    for v in vals:
        eq += v
        peak = max(peak, eq)
        mdd = min(mdd, eq - peak)
    return {
        'total': tot(sessions),
        'return_pct': round(tot(sessions) / (SLICE * len(SYMS)) * 100, 2),
        'first_half': tot(sessions[:half]),
        'second_half': tot(sessions[half:]),
        'months': {m: tot(ds) for m, ds in months.items()},
        'winning_days': sum(v > 0 for v in vals),
        'losing_days': sum(v < 0 for v in vals),
        'worst_day': round(min(vals), 2),
        'best_day': round(max(vals), 2),
        'max_drawdown': round(mdd, 2),
    }


def main():
    days = load()
    sessions = sorted({d for s in SYMS for d in days[s]})
    for s in SYMS:
        assert len(days[s]) == len(sessions), (s, len(days[s]), len(sessions))
    bh = {}
    for s in SYMS:
        first = days[s][sessions[0]][0][1]
        last = days[s][sessions[-1]][-1][2]
        bh[s] = round(SLICE * (last / first - 1), 2)
    out = {'window': [sessions[0], sessions[-1]], 'sessions': len(sessions),
           'capital': SLICE * len(SYMS), 'buy_and_hold': {'total': round(sum(bh.values()), 2), 'per_symbol': bh},
           'results': []}
    for allow_short in (False, True):
        for T in (0.003, 0.005, 0.010):
            for cost in (0.0005, 0.0):
                daily, per_sym, ntr, wins = simulate(days, T, cost, allow_short)
                row = {'mode': 'long_short' if allow_short else 'long_only', 'threshold_pct': T * 100,
                       'cost_bps_per_side': cost * 1e4, 'trades': ntr,
                       'win_rate_pct': round(wins / ntr * 100, 1) if ntr else None,
                       'per_symbol': {s: round(v, 2) for s, v in per_sym.items()}}
                row.update(summarize(daily, sessions))
                out['results'].append(row)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, 'w'), indent=1)
    print(f"window {out['window']} sessions {out['sessions']} capital ${out['capital']:,.0f}")
    print(f"buy & hold same slices: ${out['buy_and_hold']['total']:,.2f}")
    print(f"{'mode':10} {'T%':>4} {'bps':>3} {'trades':>6} {'win%':>5} {'total':>10} {'ret%':>7} {'H1':>9} {'H2':>9} {'maxDD':>9}  months")
    for r in out['results']:
        print(f"{r['mode']:10} {r['threshold_pct']:4.1f} {r['cost_bps_per_side']:3.0f} {r['trades']:6d} {r['win_rate_pct']:5.1f} "
              f"{r['total']:10,.2f} {r['return_pct']:7.2f} {r['first_half']:9,.2f} {r['second_half']:9,.2f} {r['max_drawdown']:9,.2f}  "
              + ' '.join(f"{m[5:]}:{v:,.0f}" for m, v in r['months'].items()))


if __name__ == '__main__':
    main()
