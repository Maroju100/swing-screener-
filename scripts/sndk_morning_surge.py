#!/usr/bin/env python3
"""SNDK morning-surge ride: buy a sharp up-move on a broad up morning, sell when the climb slows.

Asked 2026-12-17 (user's own description of how they day-trade): every morning look
whether the whole semis group is up; when SNDK makes a sharp move up that looks like it
will keep going, put money in; take it out as soon as the rate of rise slows / it starts
going down. "Test it over 3 months of 1-min SNDK data."

DATA LIMIT (Evidence Rule 6): Robinhood serves real 1-minute bars only from 2026-11-03/04;
earlier minute bars come back as interpolated filler (flat 11.495). So:
  - 1-MINUTE test: 2026-11-04 .. 2026-12-16 (30 sessions), the real 1-minute window.
  - 5-MINUTE test: 2026-09-16 .. 2026-12-16 (65 sessions), same rules on 5-minute bars,
    as the closest available stand-in for "3 months".

PRE-REGISTERED RULES (committed before the first run; nothing tuned afterwards):
- Capital: $10,000 paper, all in SNDK when in a trade; one trade at a time.
- Gate ("everything is up"): at the signal bar, >= 7 of the 8 semis (AMD MU WDC SNDK TSM
  INTC LRCX STX) trade above their previous session close, AND SNDK is above its
  session VWAP. Uses only bars up to and including the signal bar.
- Entry ("sharp move up"): SNDK's 10-minute return >= T, T in {0.5%, 0.8%, 1.2%}.
  Entries only 14:30-17:00 UTC (8:30-11:00 AM CST, the morning).
- Exit A, primary ("the climb slows"): SNDK's last-5-minute return <= 0.
- Exit B, variant ("it starts going down"): price 0.5% below the highest close since entry.
- Both exits also: protective stop at -1.0% from entry; flat at the session's last bar.
- Fills at the NEXT bar's open (no look-ahead); the end-of-day exit uses the last close.
- Costs: 5 bps per side (primary) and 0 bps for reference.
- Also run: all-day entries (not just mornings), and the trade with NO "everything is
  up" gate, to show what each part contributes. All rows reported, none picked.
- Benchmarks: hold SNDK open->close every session; hold SNDK over the whole window.

Run: python3 scripts/sndk_morning_surge.py -> data/research/sndk_morning_surge.json
"""
import json, os, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F1 = os.path.join(ROOT, 'data', 'semis_1min_2026-11_2026-12-16.json')
F5 = os.path.join(ROOT, 'data', 'semis_5min_2026-09-10_2026-12-16.json')
OUT = os.path.join(ROOT, 'data', 'research', 'sndk_morning_surge.json')
SYMS = ['AMD', 'MU', 'WDC', 'SNDK', 'TSM', 'INTC', 'LRCX', 'STX']
CAP = 10000.0
STOP = 0.01
TRAIL = 0.005
BREADTH_MIN = 7
MORNING = ('14:30', '17:00')


def by_day(rows):
    d = collections.OrderedDict()
    for r in rows:
        d.setdefault(r[0][:10], []).append(r)
    return d


def prev_closes():
    """Previous-session close per symbol per day, from the 5-minute series (covers both windows)."""
    b5 = json.load(open(F5))['bars']
    pc = {}
    for s in SYMS:
        days = by_day(b5[s])
        keys = list(days)
        pc[s] = {keys[i]: days[keys[i - 1]][-1][4] for i in range(1, len(keys))}
    return pc


def run(bars_all, start, end, minutes_per_bar, T, exit_mode, cost, morning_only, gate, pc):
    k10 = max(1, 10 // minutes_per_bar)
    k5 = max(1, 5 // minutes_per_bar)
    sd = by_day([r for r in bars_all['SNDK'] if start <= r[0][:10] <= end])
    others = {s: {r[0]: r[4] for r in bars_all[s] if start <= r[0][:10] <= end} for s in SYMS}
    trades, daily = [], collections.OrderedDict()
    for day, bars in sd.items():
        daily[day] = 0.0
        if day not in pc['SNDK']:
            continue
        last = {s: None for s in SYMS}
        cum_pv = cum_v = 0.0
        pos = False
        entry = hi = None
        pending = None
        n = len(bars)
        for i, (t, o, h, l, c, v) in enumerate(bars):
            if pending:
                act, pending = pending, None
                if act == 'buy':
                    pos, entry, hi = True, o, o
                    etime = t
                else:
                    r = o / entry - 1 - 2 * cost
                    trades.append({'day': day, 'in': etime, 'out': t, 'ret': r, 'why': act})
                    daily[day] += CAP * r
                    pos = False
            tp = (h + l + c) / 3
            cum_pv += tp * v
            cum_v += v
            vwap = cum_pv / cum_v if cum_v else c
            for s in SYMS:
                px = others[s].get(t)
                if px is not None:
                    last[s] = px
            if i == n - 1:
                if pos:
                    r = c / entry - 1 - 2 * cost
                    trades.append({'day': day, 'in': etime, 'out': t, 'ret': r, 'why': 'eod'})
                    daily[day] += CAP * r
                    pos = False
                break
            if pos:
                hi = max(hi, c)
                if c <= entry * (1 - STOP):
                    pending = 'stop'
                elif exit_mode == 'A' and i >= k5 and c / bars[i - k5][4] - 1 <= 0:
                    pending = 'slowing'
                elif exit_mode == 'B' and c <= hi * (1 - TRAIL):
                    pending = 'trail'
                continue
            if i < k10:
                continue
            hhmm = t[11:16]
            if morning_only and not (MORNING[0] <= hhmm < MORNING[1]):
                continue
            if c / bars[i - k10][4] - 1 < T:
                continue
            if gate:
                up = sum(1 for s in SYMS if last[s] is not None and day in pc[s] and last[s] > pc[s][day])
                if up < BREADTH_MIN or c <= vwap:
                    continue
            pending = 'buy'
    return trades, daily


def summarize(trades, daily):
    days = list(daily)
    vals = [daily[d] for d in days]
    half = len(days) // 2
    eq = pk = mdd = 0.0
    for v in vals:
        eq += v; pk = max(pk, eq); mdd = min(mdd, eq - pk)
    months = collections.OrderedDict()
    for d in days:
        months[d[:7]] = months.get(d[:7], 0.0) + daily[d]
    rets = [t['ret'] for t in trades]
    traded_days = sum(1 for d in days if any(t['day'] == d for t in trades))
    return {
        'total': round(sum(vals), 2), 'return_pct': round(sum(vals) / CAP * 100, 2),
        'trades': len(trades), 'days_traded': traded_days, 'sessions': len(days),
        'win_rate_pct': round(sum(r > 0 for r in rets) / len(rets) * 100, 1) if rets else None,
        'avg_trade_pct': round(sum(rets) / len(rets) * 100, 3) if rets else None,
        'avg_hold_bars': None,
        'first_half': round(sum(vals[:half]), 2), 'second_half': round(sum(vals[half:]), 2),
        'months': {m: round(v, 2) for m, v in months.items()},
        'best_day': round(max(vals), 2), 'worst_day': round(min(vals), 2), 'max_drawdown': round(mdd, 2),
        'exits': dict(collections.Counter(t['why'] for t in trades)),
    }


def benchmarks(bars_all, start, end):
    sd = by_day([r for r in bars_all['SNDK'] if start <= r[0][:10] <= end])
    oc = sum(CAP * (b[-1][4] / b[0][1] - 1) for b in sd.values())
    ks = list(sd)
    hold = CAP * (sd[ks[-1]][-1][4] / sd[ks[0]][0][1] - 1)
    return {'sndk_open_to_close_every_day': round(oc, 2), 'sndk_hold_whole_window': round(hold, 2)}


def main():
    pc = prev_closes()
    b1 = json.load(open(F1))['bars']
    b5 = json.load(open(F5))['bars']
    setups = [('1min', b1, '2026-11-04', '2026-12-16', 1), ('5min', b5, '2026-09-16', '2026-12-16', 5)]
    out = {'benchmarks': {}, 'results': []}
    for name, bars, s, e, mpb in setups:
        out['benchmarks'][name] = benchmarks(bars, s, e)
        for T in (0.005, 0.008, 0.012):
            for exit_mode in ('A', 'B'):
                for morning_only, gate, label in ((True, True, 'your setup'), (False, True, 'all-day entries'), (True, False, 'no group-up gate')):
                    for cost in (0.0005, 0.0):
                        tr, daily = run(bars, s, e, mpb, T, exit_mode, cost, morning_only, gate, pc)
                        row = {'data': name, 'window': [s, e], 'T_pct': T * 100,
                               'exit': 'A: climb slows (5-min <= 0)' if exit_mode == 'A' else 'B: 0.5% off high',
                               'variant': label, 'cost_bps': cost * 1e4}
                        row.update(summarize(tr, daily))
                        if name == '1min' and T == 0.008 and exit_mode == 'A' and label == 'your setup' and cost == 0.0005:
                            row['trade_list'] = [{**t, 'ret': round(t['ret'] * 100, 3)} for t in tr]
                        out['results'].append(row)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, 'w'), indent=1)
    print('benchmarks', out['benchmarks'])
    print(f"{'data':4} {'T%':>3} {'exit':5} {'variant':17} {'bps':>3} {'trd':>4} {'days':>4} {'win%':>5} {'avg%':>7} {'total':>9} {'H1':>8} {'H2':>8} {'maxDD':>8}  months")
    for r in out['results']:
        print(f"{r['data']:4} {r['T_pct']:3.1f} {r['exit'][:1]:5} {r['variant']:17} {r['cost_bps']:3.0f} {r['trades']:4d} {r['days_traded']:4d} "
              f"{(r['win_rate_pct'] or 0):5.1f} {(r['avg_trade_pct'] or 0):7.3f} {r['total']:9,.0f} {r['first_half']:8,.0f} {r['second_half']:8,.0f} {r['max_drawdown']:8,.0f}  "
              + ' '.join(f"{m[5:]}:{v:,.0f}" for m, v in r['months'].items()))


if __name__ == '__main__':
    main()
