#!/usr/bin/env python3
"""Month-by-month P&L of the 20 setups (scripts/twenty_setups.py) for 2026-06-01 .. 2026-12-04.
Same rules, costs (5 bps/side) and data; $15,000 starting on 2026-06-01 (compounded).
Reproduce: python3 scripts/twenty_setups_monthly.py -> data/research/twenty_setups_monthly.json"""
import json, os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import twenty_setups as M
START, END, CAP = '2026-06-01', '2026-12-04', 15000.0
MONTHS = ['2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11', '2026-12']
dates, A = M.load(); S = M.build(dates, A); out = {}
def monthly(day_rets):
    eq = CAP; by = defaultdict(float)
    for d, r in day_rets:
        if START <= d <= END: pnl = eq * r; eq += pnl; by[d[:7]] += pnl
    return {m: round(by[m], 2) for m in MONTHS}, round(eq - CAP, 2)
T = len(dates)
for name in sorted(S, key=lambda n: int(n.split()[0])):
    ON, ID, bs = S[name]; r = M.simulate(dates, A, ON, ID)
    w = 1 / len(bs); b = M.simulate(dates, A, {s: [w]*T for s in bs}, {s: [w]*T for s in bs})
    m, tot = monthly(zip(dates, r)); bm, btot = monthly(zip(dates, b))
    out[name] = dict(months=m, total=tot, bench_months=bm, bench_total=btot, bench=('+'.join(bs) if len(bs) < 3 else 'equal-weight 7 semis') + ' buy & hold')
for name, sym in [('19 INTRADAY_MOM_SPY', 'SPY'), ('20 INTRADAY_MOM_SMH', 'SMH')]:
    raw = json.load(open(M.M30))['bars'][sym]; days = defaultdict(list)
    for x in raw: days[x[0][:10]].append(x)
    k = sorted(days); rs, bs_ = [], []
    for i in range(1, len(k)):
        t, p = days[k[i]], days[k[i-1]]
        if len(t) < 7 or k[i] > END: continue
        rl = t[-1][4] / t[-1][1] - 1 - 2 * M.COST
        rs.append((k[i], rl if t[0][4] / p[-1][4] - 1 > 0 else 0.0)); bs_.append((k[i], rl))
    m, tot = monthly(rs); bm, btot = monthly(bs_)
    out[name] = dict(months=m, total=tot, bench_months=bm, bench_total=btot, bench=f'{sym} last half hour every day')
json.dump({'label': 'MEASURED', 'start_capital': CAP, 'window': [START, END], 'note': '2026-12 = Dec 1-4 only', 'results': out},
          open(os.path.join(M.ROOT, 'data', 'research', 'twenty_setups_monthly.json'), 'w'), indent=1)
hdr = ''.join(f'{m[5:]:>8}' for m in MONTHS)
print(f"{'setup':24}{hdr}{'TOTAL':>9}{'B&H tot':>9}")
for n, v in out.items():
    print(f"{n:24}" + ''.join(f"{v['months'][m]:>8.0f}" for m in MONTHS) + f"{v['total']:>9.0f}{v['bench_total']:>9.0f}")
