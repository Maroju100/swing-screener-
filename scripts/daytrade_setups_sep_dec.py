#!/usr/bin/env python3
"""The 10 textbook day-trade setups (scripts/daytrade_setups_3m.py), re-run on the latest
3 months: 2026-09-16 .. 2026-12-16, so every row of the 2026-12-17 summary shares one window.

PRE-REGISTERED (committed before the first run): setup code is imported UNCHANGED from
daytrade_setups_3m.py (same textbook parameters, $15k, 5 bps/side, long only, one round
trip per stock per day, next-bar fills). Only the data changes:
  data/semis_5min_2026-09-10_2026-12-16.json.
That script's clock times are hard-coded for daylight time (session 13:30-20:00 UTC). From
2026-11-02 the session is 14:30-21:00 UTC, so bars on/after 2026-11-02 are relabelled one
hour earlier; every rule then fires at the same New York clock time as in the original.

Run: python3 scripts/daytrade_setups_sep_dec.py -> data/research/daytrade_setups_sep_dec.json
"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0]]
import daytrade_setups_3m as D

ROOT = D.ROOT
SRC = os.path.join(ROOT, 'data', 'semis_5min_2026-09-10_2026-12-16.json')
OUT = os.path.join(ROOT, 'data', 'research', 'daytrade_setups_sep_dec.json')
START, END = '2026-09-16', '2026-12-16'
DST_END = '2026-11-02'


def convert():
    raw = json.load(open(SRC))['bars']
    out = {}
    for s in ['AMD', 'MU', 'WDC', 'SNDK', 'TSM', 'INTC', 'LRCX', 'STX']:
        by = {}
        for t, o, h, l, c, v in raw[s]:
            day, hh, mm = t[:10], int(t[11:13]), int(t[14:16])
            if day >= DST_END:
                hh -= 1
            by.setdefault(day, []).append([f'{hh:02d}:{mm:02d}', o, h, l, c, v])
        out[s] = by
    return out


def main():
    bars = convert()
    tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
    json.dump({'bars': bars}, tmp); tmp.close()
    D.DATA, D.START, D.END = tmp.name, START, END
    res, days = D.run_setups()
    hold_start = {s: bars[s][days[0]][0][1] for s in bars}
    hold_end = {s: bars[s][days[-1]][-1][4] for s in bars}
    hold = D.CAP / 8 * sum(hold_end[s] / hold_start[s] for s in bars)
    half = days[len(days) // 2 - 1]
    out = {'window': [days[0], days[-1]], 'sessions': len(days), 'capital': D.CAP, 'cost_per_side': D.COST,
           'buy_and_hold_end': round(hold, 2), 'half_split_after': half, 'results': {}}
    for name, r in res.items():
        c = r['curve']; ks = sorted(c)
        mid = c[half]
        peak, mdd = D.CAP, 0.0
        for k in ks:
            peak = max(peak, c[k]); mdd = min(mdd, c[k] / peak - 1)
        out['results'][name] = {'end': c[ks[-1]], 'pnl': round(c[ks[-1]] - D.CAP, 2),
                                'return_pct': round((c[ks[-1]] / D.CAP - 1) * 100, 2),
                                'first_half_pnl': round(mid - D.CAP, 2), 'second_half_pnl': round(c[ks[-1]] - mid, 2),
                                'max_dd_pct': round(mdd * 100, 2), 'trades': r['trades'], 'win_rate': r['win_rate']}
    os.unlink(tmp.name)
    json.dump(out, open(OUT, 'w'), indent=1)
    print(f"window {out['window']} sessions {out['sessions']}  buy&hold 8 -> ${hold:,.0f} ({hold - D.CAP:+,.0f})")
    for k, v in sorted(out['results'].items(), key=lambda x: -x[1]['pnl']):
        print(f"  {k:26} P&L {v['pnl']:+8,.0f} ({v['return_pct']:+5.1f}%)  H1 {v['first_half_pnl']:+7,.0f}  H2 {v['second_half_pnl']:+7,.0f}  "
              f"trades {v['trades']:4d} win {v['win_rate']:5.1f}%  dd {v['max_dd_pct']:6.2f}%")


if __name__ == '__main__':
    main()
