#!/usr/bin/env python3
"""November 2026 if the CURRENT LIVE rules (origin/main engine, v2 + peak reset, no rule params) had run every
trading day with no skipped runs and every plan executed: $15,000 flat start Nov 2 -> Nov 27, 5 bps/side,
check price = 17:00 UTC hourly bar close. Equal-weight buy-and-hold of the same 8 names alongside.
Gate: on the extended data, plain v2 Oct 1 -> Nov 5 must still reproduce 13,370.47.
MEASURED by full engine replay. Reproduce: python3 scripts/margin_style_nov_live_full.py
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import margin_style_research as R
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, 'data', 'margin_live_daily_to_2026-11-27.json'); HR = os.path.join(ROOT, 'data', 'margin_live_hourly_to_2026-11-27.json')
CAP = 15000.0
run = lambda a, b, tag: R.replay(start=a, end=b, engine='origin/main', capital=CAP, cost_bps=5.0, daily=D, hourly=HR, tag=tag)
g = run('2026-10-01', '2026-11-05', 'novfull_gate'); ge = g['day_equity'][max(g['day_equity'])]
assert abs(ge - 13370.47) < 0.01, f'GATE FAILED {ge}'
print(f'gate PASS {ge:,.2f}')
r = run('2026-11-02', '2026-11-27', 'novfull')
eq = r['day_equity']; days = sorted(eq)
hr = {x['symbol']: {b['begins_at'][:10]: float(b['close_price']) for b in x['bars'] if b['begins_at'][11:13] == '17'} for x in json.load(open(HR))['data']['results']}
d0 = days[0]; sh = {s: CAP / 8 / hr[s][d0] for s in hr}
hold = {d: sum(sh[s] * hr[s][d] for s in hr) for d in days}
out = {'start': d0, 'end': days[-1], 'capital': CAP, 'cost_bps': 5.0, 'trades': r['trade_count'], 'gate': ge,
       'live_daily_equity': {d: round(eq[d], 2) for d in days}, 'hold_daily_equity': {d: round(hold[d], 2) for d in days},
       'trade_log': r.get('trades') or r.get('trade_log')}
json.dump(out, open(os.path.join(ROOT, 'data', 'research', 'nov_live_full.json'), 'w'), indent=1, default=str)
for d in days: print(d, f'live {eq[d]:>10,.2f}   hold {hold[d]:>10,.2f}')
print('trades', r['trade_count'], 'keys', list(r))
