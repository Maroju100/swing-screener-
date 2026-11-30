#!/usr/bin/env python3
"""Should any explored setup replace live v2? Compares every setup against live across five start dates
(Mar 13, Jun 1, Sep 1, Oct 1, Nov 2 -> Nov 27) and, inside the full Mar 13 run, month by month, plus a block
bootstrap on the full-run daily return difference. $15k, 5 bps/side, same data and gates as
margin_style_all_setups_window.py. HINDSIGHT: every setup was invented after seeing part of this data.
A candidate must beat live in ALL five windows, in at least 6 of 9 months, and have a bootstrap CI above zero.
MEASURED. Reproduce: python3 scripts/margin_style_compare_all_vs_live.py
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import margin_style_research as R
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = ['2026-03-13', '2026-06-01', '2026-09-01', '2026-10-01', '2026-11-02']
LIVE = ('v2 LIVE (current rules)', 'v2')
data = {w: json.load(open(os.path.join(ROOT, 'data', 'research', f'all_setups_{w}_2026-11-27_daily.json'))) for w in WS}
rows = {w: {(x['label'], x['base']): x for x in data[w]['rows']} for w in WS}
keys = [k for k in rows[WS[0]] if all(k in rows[w] for w in WS)]
full = data[WS[0]]; days = full['days']
months = sorted({d[:7] for d in days})
def mret(x):
    eq = dict(zip(days, x['daily_equity'])); out = {}; prev = 15000.0
    for m in months:
        md = [d for d in days if d[:7] == m]; out[m] = eq[md[-1]] / prev - 1; prev = eq[md[-1]]
    return out
L = rows[WS[0]][LIVE]; Lm = mret(L)
Lr = R.daily_returns({'day_equity': dict(zip(days, L['daily_equity']))})
res = []
for k in keys:
    if k == LIVE: continue
    x = rows[WS[0]][k]; m = mret(x)
    wins_w = sum(rows[w][k]['end'] > rows[w][LIVE]['end'] + 0.005 for w in WS)
    wins_m = sum(m[mm] > Lm[mm] + 1e-9 for mm in months)
    lo, hi, p = R.block_bootstrap_diff(R.daily_returns({'day_equity': dict(zip(days, x['daily_equity']))}), Lr)
    res.append({'label': k[0], 'base': k[1], 'ends': {w: round(rows[w][k]['end'], 2) for w in WS}, 'full_dd': x['max_dd'],
                'wins_windows': wins_w, 'wins_months': wins_m, 'ci': [lo, hi], 'p_better': p,
                'qualifies': wins_w == 5 and wins_m >= 6 and lo > 0})
res.sort(key=lambda r: (-r['wins_windows'], -r['ends'][WS[0]]))
out = {'live': {'ends': {w: round(rows[w][LIVE]['end'], 2) for w in WS}, 'full_dd': L['max_dd'], 'months': Lm},
       'months': months, 'n_setups': len(res), 'qualifying': [r['label'] for r in res if r['qualifies']], 'rows': res}
json.dump(out, open(os.path.join(ROOT, 'data', 'research', 'compare_all_vs_live.json'), 'w'), indent=1)
print('live', out['live']['ends'], 'dd', L['max_dd'])
from collections import Counter
print('windows-won distribution', sorted(Counter(r['wins_windows'] for r in res).items()))
for r in res[:15]:
    print(f"{r['wins_windows']}/5 win  {r['wins_months']}/{len(months)} mo  P {r['p_better']:.2f} CI[{r['ci'][0]*100:+.2f},{r['ci'][1]*100:+.2f}]  dd {r['full_dd']:+.1f}  "
          + ' '.join(f"{r['ends'][w]:>9,.0f}" for w in WS) + f"  {r['label']} [{r['base']}]")
print('QUALIFYING:', out['qualifying'])
