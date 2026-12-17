#!/usr/bin/env python3
"""Strategy scorecard for March - June 2026 (asked 2026-12-17: "Do a scorecard for March to June").

PRE-REGISTERED (committed before the first run). Same setups and unchanged rules as
scripts/scorecard_jun_sep.py; only the window changes. Nothing is tuned.
 Windows (set by what data exists, not chosen by result):
  - Daily setups and Margin-Style: 2026-03-13 .. 2026-06-30. 03-13 is the first day of the
    Margin-Style replay file (data/research/all_setups_2026-03-13_2026-11-27_daily.json,
    flat start with $15k). June overlaps the Jun-Sep scorecard; that is stated on the page.
  - Intraday setups: 2026-04-20 .. 2026-06-30. Real 5-minute bars start 2026-04-17
    (data/semis_5min_2026-04-17_2026-10-21.json); 04-17 supplies the previous close. All
    daylight time, so hard-coded UTC times apply as written.
 A. Margin-Style rows: sliced from the 03-13 replay file (equity at 06-30 - 15,000).
 B. Twenty swing setups: twenty_setups.simulate, compounded from $15k on 03-13, monthly P&L
    (same method as twenty_setups_monthly.py, new window).
 C-F. Ten textbook day-trade setups, morning surge (all 8), buy-rise/sell-drop, and the
    equal-weight hold of the 8 semis: the scorecard_jun_sep functions with the window swapped.
 Not re-run: the morning routine replay (needs SPY 5-minute bars, not on file).

Run: python3 scripts/scorecard_mar_jun.py -> data/research/scorecard_mar_jun.json
"""
import json, os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scorecard_jun_sep as SC
import twenty_setups as TW

ROOT = SC.ROOT
OUT = os.path.join(ROOT, 'data', 'research', 'scorecard_mar_jun.json')
DSTART, END = '2026-03-13', '2026-06-30'
ISTART = '2026-04-20'
MONTHS = ['2026-03', '2026-04', '2026-05', '2026-06']
CAP = 15000.0


def margin_rows():
    d = json.load(open(os.path.join(ROOT, 'data', 'research', 'all_setups_2026-03-13_2026-11-27_daily.json')))
    days = d['days']
    assert days[0] == DSTART
    j = max(i for i, x in enumerate(days) if x <= END)
    out = []
    for study, label, base in SC.MARGIN:
        cands = [r for r in d['rows'] if r['study'] == study and r['label'] == label and (base is None or r['base'] == base)]
        assert cands, (study, label, base)
        r = cands[0]
        eq = json.loads(r['daily_equity']) if isinstance(r['daily_equity'], str) else r['daily_equity']
        eq = [float(x) for x in eq]
        pk, mdd = CAP, 0.0
        for x in eq[:j + 1]:
            pk = max(pk, x); mdd = min(mdd, x / pk - 1)
        mon, prev = {}, CAP
        for m in MONTHS:
            last = max(i for i, x in enumerate(days) if x[:7] == m)
            mon[m] = round(eq[last] - prev, 2); prev = eq[last]
        out.append({'study': study, 'label': label, 'base': r['base'], 'pnl': round(eq[j] - CAP, 2),
                    'return_pct': round((eq[j] / CAP - 1) * 100, 2), 'max_dd_pct': round(mdd * 100, 2), 'months': mon})
    return out


def monthly(day_rets):
    eq = CAP; by = defaultdict(float)
    for d, r in day_rets:
        if DSTART <= d <= END:
            pnl = eq * r; eq += pnl; by[d[:7]] += pnl
    return {m: round(by[m], 2) for m in MONTHS}, round(eq - CAP, 2)


def twenty():
    dates, A = TW.load(); S = TW.build(dates, A); T = len(dates); out = []
    for name in sorted(S, key=lambda n: int(n.split()[0])):
        ON, ID, bs = S[name]; r = TW.simulate(dates, A, ON, ID)
        w = 1 / len(bs); b = TW.simulate(dates, A, {s: [w] * T for s in bs}, {s: [w] * T for s in bs})
        m, tot = monthly(zip(dates, r)); bm, btot = monthly(zip(dates, b))
        out.append({'setup': name, 'pnl': tot, 'return_pct': round(tot / CAP * 100, 2), 'months': m, 'bench_pnl': btot,
                    'bench': ('+'.join(bs) if len(bs) < 3 else 'equal-weight 7 semis') + ' buy & hold'})
    for name, sym in [('19 INTRADAY_MOM_SPY', 'SPY'), ('20 INTRADAY_MOM_SMH', 'SMH')]:
        raw = json.load(open(TW.M30))['bars'][sym]; days = defaultdict(list)
        for x in raw:
            days[x[0][:10]].append(x)
        k = sorted(days); rs, bs_ = [], []
        for i in range(1, len(k)):
            t, p = days[k[i]], days[k[i - 1]]
            if len(t) < 7 or k[i] > END:
                continue
            rl = t[-1][4] / t[-1][1] - 1 - 2 * TW.COST
            rs.append((k[i], rl if t[0][4] / p[-1][4] - 1 > 0 else 0.0)); bs_.append((k[i], rl))
        m, tot = monthly(rs); bm, btot = monthly(bs_)
        out.append({'setup': name, 'pnl': tot, 'return_pct': round(tot / CAP * 100, 2), 'months': m, 'bench_pnl': btot,
                    'bench': f'{sym} last half hour every day'})
    return out


def main():
    SC.START, SC.END = ISTART, END
    out = {'daily_window': [DSTART, END], 'intraday_window': [ISTART, END]}
    out['margin_style'] = margin_rows()
    out['twenty_swing'] = twenty()
    out['daytrade10'], days = SC.daytrade10()
    out['intraday_sessions'] = len(days)
    out['morning_surge_all8'], b5 = SC.surge()
    out['momentum_chase'] = SC.chase(b5)
    out['hold_8_semis_15k_intraday_window'] = SC.hold(b5)
    json.dump(out, open(OUT, 'w'), indent=1)
    print(f"daily {DSTART}..{END}; intraday {ISTART}..{END} ({len(days)} sessions); hold 8 semis $15k over intraday window: {out['hold_8_semis_15k_intraday_window']:+,.0f}")
    print('\nMARGIN-STYLE ($15k)')
    for r in out['margin_style']:
        print(f"  {r['label'][:45]:45} {r['pnl']:+10,.0f} {r['return_pct']:+7.1f}%  dd {r['max_dd_pct']:6.1f}%  {r['months']}")
    print('\nTWENTY SWING ($15k)')
    for r in sorted(out['twenty_swing'], key=lambda x: -x['pnl']):
        print(f"  {r['setup']:24} {r['pnl']:+9,.0f} {r['return_pct']:+6.1f}%  bench {r['bench_pnl']:+9,.0f} ({r['bench']})  {r['months']}")
    print('\nDAY-TRADE 10 ($15k)')
    for k, v in sorted(out['daytrade10'].items(), key=lambda x: -x[1]['pnl']):
        print(f"  {k:26} {v['pnl']:+8,.0f} {v['return_pct']:+6.1f}%  H1 {v['first_half_pnl']:+7,.0f} H2 {v['second_half_pnl']:+7,.0f}  tr {v['trades']} win {v['win_rate']}%  dd {v['max_dd_pct']}%")
    print('\nMORNING SURGE all 8 ($10k)')
    for k, v in out['morning_surge_all8'].items():
        print(f"  {k:22} {v['pnl']:+8,.0f} {v['return_pct']:+6.1f}%  tr {v['trades']} win {v['win_rate']}%  H1 {v['first_half_pnl']:+,.0f} H2 {v['second_half_pnl']:+,.0f}")
    print('\nMOMENTUM CHASE ($10k, long only, 5 bps)')
    for k, v in out['momentum_chase'].items():
        print(f"  {k}: {v}")


if __name__ == '__main__':
    main()
