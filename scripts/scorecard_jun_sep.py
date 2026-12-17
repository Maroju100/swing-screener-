#!/usr/bin/env python3
"""Strategy scorecard for 2026-06-01 .. 2026-09-30 (asked 2026-12-17: "do a strategy scorecard
now for june to sep to see how the setups did in rising market").

PRE-REGISTERED (committed before the first run). Every setup uses its existing, unchanged
rules; only the window changes. Nothing is tuned.
 A. Margin-Style versions: sliced from data/research/all_setups_2026-06-01_2026-11-27_daily.json
    (engine replays started flat with $15k on 2026-06-01): P&L = equity at 2026-09-30 - 15,000,
    worst drop measured inside Jun 1 - Sep 30.
 B. Twenty swing setups: Jun-Sep months summed from data/research/twenty_setups_monthly.json.
 C. Ten textbook day-trade setups: daytrade_setups_3m.run_setups on
    data/semis_5min_2026-04-17_2026-10-21.json, window Jun 1 - Sep 30 (all daylight time, so the
    script's hard-coded UTC times apply as written).
 D. Morning-surge setup, all 8 ($1,250 each): semis_morning_surge_julsep run_cdt, 5-minute bars,
    window Jun 1 - Sep 30; primary T 0.8% exit A gated morning-only; also 0 bps and no-gate.
 E. Buy-sharp-rise/sell-drop: momentum_chase_daytrade.run_day, long only, T 0.5% and 1.0%, 5 bps.
 F. Reference: equal-weight hold of the 8 semis, Jun 1 open -> Sep 30 close.
 Not re-run: the morning routine replay (needs SPY 5-minute bars for Jun-Sep, not on file).

Run: python3 scripts/scorecard_jun_sep.py -> data/research/scorecard_jun_sep.json
"""
import json, os, sys, tempfile, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0]]
import daytrade_setups_3m as D
import semis_morning_surge_julsep as J
import sndk_morning_surge as S
import momentum_chase_daytrade as M

ROOT = D.ROOT
OUT = os.path.join(ROOT, 'data', 'research', 'scorecard_jun_sep.json')
START, END = '2026-06-01', '2026-09-30'
MONTHS = ['2026-06', '2026-07', '2026-08', '2026-09']
F5 = os.path.join(ROOT, 'data', 'semis_5min_2026-04-17_2026-10-21.json')

MARGIN = [('reference', 'v2 LIVE (current rules)', None), ('reference', 'v1 (old rules)', None),
          ('v2_pause', 'PAUSE_15', None), ('rank_admissible0', 'Intraday stop -1.0% (tighter)', 'v2'),
          ('sizing_rules', 'D Volatility sizing: buy x min(1, 3% / 20-day vol)', 'v2'),
          ('rank_admissible0', 'No intraday stop at all', 'v2'), ('reference', 'HOLD 8 chips equal weight', None)]


def margin_rows():
    d = json.load(open(os.path.join(ROOT, 'data', 'research', 'all_setups_2026-06-01_2026-11-27_daily.json')))
    days = d['days']
    j = max(i for i, x in enumerate(days) if x <= END)
    out = []
    for study, label, base in MARGIN:
        cands = [r for r in d['rows'] if r['study'] == study and r['label'] == label and (base is None or r['base'] == base)]
        assert cands, (study, label, base)
        r = cands[0]
        eq = json.loads(r['daily_equity']) if isinstance(r['daily_equity'], str) else r['daily_equity']
        eq = [float(x) for x in eq]
        pk, mdd = 15000.0, 0.0
        for x in eq[:j + 1]:
            pk = max(pk, x); mdd = min(mdd, x / pk - 1)
        mon = {}
        prev = 15000.0
        for m in MONTHS:
            last = max(i for i, x in enumerate(days) if x[:7] == m)
            mon[m] = round(eq[last] - prev, 2); prev = eq[last]
        out.append({'study': study, 'label': label, 'base': r['base'], 'pnl': round(eq[j] - 15000, 2),
                    'return_pct': round((eq[j] / 15000 - 1) * 100, 2), 'max_dd_pct': round(mdd * 100, 2), 'months': mon})
    return out


def twenty():
    t = json.load(open(os.path.join(ROOT, 'data', 'research', 'twenty_setups_monthly.json')))['results']
    out = []
    for k, v in t.items():
        p = sum(v['months'].get(m, 0) for m in MONTHS); b = sum(v['bench_months'].get(m, 0) for m in MONTHS)
        out.append({'setup': k, 'pnl': round(p, 2), 'return_pct': round(p / 150, 2), 'bench': v['bench'],
                    'bench_pnl': round(b, 2), 'months': {m: v['months'].get(m, 0) for m in MONTHS}})
    return out


def daytrade10():
    D.DATA, D.START, D.END = F5, START, END
    res, days = D.run_setups()
    half = days[len(days) // 2 - 1]
    out = {}
    for name, r in res.items():
        c = r['curve']; ks = sorted(c)
        pk, mdd = D.CAP, 0.0
        for k in ks:
            pk = max(pk, c[k]); mdd = min(mdd, c[k] / pk - 1)
        out[name] = {'pnl': round(c[ks[-1]] - D.CAP, 2), 'return_pct': round((c[ks[-1]] / D.CAP - 1) * 100, 2),
                     'first_half_pnl': round(c[half] - D.CAP, 2), 'second_half_pnl': round(c[ks[-1]] - c[half], 2),
                     'trades': r['trades'], 'win_rate': r['win_rate'], 'max_dd_pct': round(mdd * 100, 2)}
    return out, days


def surge():
    run_cdt = J.make_runner(('13:30', '16:00'))
    b5 = J.convert(F5)
    pc = J.prev_closes_from(b5)
    out = {}
    for label, cost, gate in (('your setup', 0.0005, True), ('your setup, no costs', 0.0, True), ('no group-up gate', 0.0005, False)):
        per = {}; port = collections.defaultdict(float); ntr = 0; wins = 0
        for s in S.SYMS:
            tr, daily = run_cdt(s, b5, START, END, 5, 0.008, 'A', cost, True, gate, pc)
            per[s] = round(sum(daily.values()) / 8, 2)
            for d, v in daily.items():
                port[d] += v / 8
            ntr += len(tr); wins += sum(t['ret'] > 0 for t in tr)
        ds = sorted(port); vals = [port[d] for d in ds]; h = len(ds) // 2
        out[label] = {'pnl': round(sum(vals), 2), 'return_pct': round(sum(vals) / 100, 2), 'trades': ntr,
                      'win_rate': round(wins / ntr * 100, 1) if ntr else None,
                      'first_half_pnl': round(sum(vals[:h]), 2), 'second_half_pnl': round(sum(vals[h:]), 2), 'per_symbol_at_1250': per}
    return out, b5


def chase(b5):
    days = {}
    for s in M.SYMS:
        by = collections.defaultdict(list)
        for r in b5[s]:
            if START <= r[0][:10] <= END:
                by[r[0][:10]].append((r[0], r[1], r[4]))
        days[s] = by
    sessions = sorted({d for s in M.SYMS for d in days[s]})
    out = {}
    for T in (0.005, 0.010):
        daily, per_sym, ntr, wins = M.simulate(days, T, 0.0005, False)
        sm = M.summarize(daily, sessions)
        out[f'T {T*100:.1f}%'] = {'pnl': sm['total'], 'return_pct': sm['return_pct'], 'trades': ntr,
                                  'win_rate': round(wins / ntr * 100, 1), 'first_half_pnl': sm['first_half'], 'second_half_pnl': sm['second_half']}
    return out


def hold(b5):
    v = 0.0
    for s in S.SYMS:
        rows = [r for r in b5[s] if START <= r[0][:10] <= END]
        v += 15000 / 8 * rows[-1][4] / rows[0][1]
    return round(v - 15000, 2)


def main():
    out = {'window': [START, END]}
    out['margin_style'] = margin_rows()
    out['twenty_swing'] = twenty()
    out['daytrade10'], days = daytrade10()
    out['sessions'] = len(days)
    out['morning_surge_all8'], b5 = surge()
    out['momentum_chase'] = chase(b5)
    out['hold_8_semis_15k'] = hold(b5)
    json.dump(out, open(OUT, 'w'), indent=1)
    print(f"window {START}..{END}, {out['sessions']} sessions; hold 8 semis $15k: {out['hold_8_semis_15k']:+,.0f}")
    print('\nMARGIN-STYLE ($15k)')
    for r in out['margin_style']:
        print(f"  {r['label'][:45]:45} {r['pnl']:+9,.0f} {r['return_pct']:+7.1f}%  dd {r['max_dd_pct']:6.1f}%  {r['months']}")
    print('\nTWENTY SWING ($15k)')
    for r in sorted(out['twenty_swing'], key=lambda x: -x['pnl']):
        print(f"  {r['setup']:24} {r['pnl']:+8,.0f} {r['return_pct']:+6.1f}%  bench {r['bench_pnl']:+8,.0f} ({r['bench']})  {r['months']}")
    print('\nDAY-TRADE 10 ($15k)')
    for k, v in sorted(out['daytrade10'].items(), key=lambda x: -x[1]['pnl']):
        print(f"  {k:26} {v['pnl']:+8,.0f} {v['return_pct']:+6.1f}%  H1 {v['first_half_pnl']:+7,.0f} H2 {v['second_half_pnl']:+7,.0f}  tr {v['trades']} win {v['win_rate']}%  dd {v['max_dd_pct']}%")
    print('\nMORNING SURGE all 8 ($10k)')
    for k, v in out['morning_surge_all8'].items():
        print(f"  {k:22} {v['pnl']:+8,.0f} {v['return_pct']:+6.1f}%  tr {v['trades']} win {v['win_rate']}%  H1 {v['first_half_pnl']:+,.0f} H2 {v['second_half_pnl']:+,.0f}  {v['per_symbol_at_1250']}")
    print('\nMOMENTUM CHASE ($10k, long only, 5 bps)')
    for k, v in out['momentum_chase'].items():
        print(f"  {k}: {v}")


if __name__ == '__main__':
    main()
