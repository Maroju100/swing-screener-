#!/usr/bin/env python3
"""Morning-surge setup on all 8 semis, EARLIER window: Jul 1 - Sep 30 2026.

Asked 2026-12-17: "Can we test 3 months back from the 3 months back, i mean july aug sep".
This is the out-of-sample check for scripts/semis_morning_surge_all8.py (Sep 16 - Dec 16):
the rules were set on the later window, so this window has never informed them.

PRE-REGISTERED (committed before the first run). Rules IDENTICAL to sndk_morning_surge.py /
semis_morning_surge_all8.py. One mechanical change: Jul-Sep is daylight time, so the morning
entry window "8:30-11:00 AM CT" is 13:30-16:00 UTC (it was 14:30-17:00 UTC in Nov/Dec).
Data:
 - MAIN: 5-minute bars, all 8, 2026-07-01..2026-09-30 (64 sessions),
   data/semis_5min_2026-04-17_2026-10-21.json (split-adjusted as of its 2026-10-21 fetch;
   only returns are used, so later splits do not matter).
 - SECOND CHECK: 1-minute bars exist only for SNDK, MU, WDC, 2026-08-10..2026-09-21
   (data/semis_1min_2026-08-10_2026-09-21.json). Those three trade on 1-minute bars; the
   "7 of 8 up" gate for the other five uses their last COMPLETED 5-minute bar (a 5-minute
   bar starting at T is first visible at the 1-minute bar starting T+4), so no look-ahead.
Primary row: T = 0.8%, exit A (5-minute return <= 0), morning-only with gate, 5 bps/side.
Self-check: the shared run code (with the Nov/Dec morning window) must reproduce the
committed SNDK Nov-Dec primary row (-339.53) to the cent, or the script exits.

Run: python3 scripts/semis_morning_surge_julsep.py -> data/research/semis_morning_surge_julsep.json
"""
import json, os, sys, inspect, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sndk_morning_surge as S

ROOT = S.ROOT
F5_OLD = os.path.join(ROOT, 'data', 'semis_5min_2026-04-17_2026-10-21.json')
F1_OLD = os.path.join(ROOT, 'data', 'semis_1min_2026-08-10_2026-09-21.json')
OUT = os.path.join(ROOT, 'data', 'research', 'semis_morning_surge_julsep.json')
START, END = '2026-07-01', '2026-09-30'
ONE_MIN_SYMS = ['SNDK', 'MU', 'WDC']

src = inspect.getsource(S.run).replace("def run(bars_all,", "def run_sym(sym, bars_all,", 1)
assert src.count("bars_all['SNDK']") == 1 and src.count("pc['SNDK']") == 1
src = src.replace("bars_all['SNDK']", "bars_all[sym]").replace("pc['SNDK']", "pc[sym]")


def make_runner(morning):
    ns = dict(S.__dict__)
    ns['MORNING'] = morning
    exec(compile(src, '<run_sym>', 'exec'), ns)
    return ns['run_sym']


def convert(f):
    raw = json.load(open(f))['bars']
    return {s: [[f"{d}T{r[0]}:00Z"] + r[1:] for d in sorted(raw[s]) for r in raw[s][d]] for s in raw}


def prev_closes_from(b5):
    pc = {}
    for s in S.SYMS:
        days = S.by_day(b5[s]); keys = list(days)
        pc[s] = {keys[i]: days[keys[i - 1]][-1][4] for i in range(1, len(keys))}
    return pc


def summarize_port(per_daily):
    port = collections.defaultdict(float)
    for daily in per_daily.values():
        for d, v in daily.items():
            port[d] += v / 8.0
    days = sorted(port); vals = [port[d] for d in days]; h = len(days) // 2
    eq = pk = mdd = 0.0
    for v in vals:
        eq += v; pk = max(pk, eq); mdd = min(mdd, eq - pk)
    months = collections.OrderedDict()
    for d in days:
        months[d[:7]] = months.get(d[:7], 0.0) + port[d]
    return {'total': round(sum(vals), 2), 'first_half': round(sum(vals[:h]), 2), 'second_half': round(sum(vals[h:]), 2),
            'max_drawdown': round(mdd, 2), 'months': {m: round(v, 2) for m, v in months.items()}}


def main():
    # self-check on the Nov/Dec data with the Nov/Dec morning window
    run_cst = make_runner(('14:30', '17:00'))
    tr, daily = run_cst('SNDK', json.load(open(S.F1))['bars'], '2026-11-04', '2026-12-16', 1, 0.008, 'A', 0.0005, True, True, S.prev_closes())
    got = S.summarize(tr, daily)['total']
    if abs(got - (-339.53)) > 0.005:
        sys.exit(f'SELF-CHECK FAILED: {got}')
    print(f'self-check PASS: SNDK Nov-Dec primary {got}')

    run_cdt = make_runner(('13:30', '16:00'))
    b5 = convert(F5_OLD)
    pc = prev_closes_from(b5)
    out = {'window': [START, END], 'main_5min': [], 'second_1min': [], 'buy_and_hold_5min': {}}
    for sym in S.SYMS:
        sd = S.by_day([r for r in b5[sym] if START <= r[0][:10] <= END]); ks = list(sd)
        out['buy_and_hold_5min'][sym] = round(S.CAP * (sd[ks[-1]][-1][4] / sd[ks[0]][0][1] - 1), 2)

    for T in (0.005, 0.008, 0.012):
        for ex in ('A', 'B'):
            for mo, gate, label in ((True, True, 'your setup'), (False, True, 'all-day entries'), (True, False, 'no group-up gate')):
                for cost in (0.0005, 0.0):
                    per, per_daily, ntr = {}, {}, collections.Counter()
                    for sym in S.SYMS:
                        tr, daily = run_cdt(sym, b5, START, END, 5, T, ex, cost, mo, gate, pc)
                        sm = S.summarize(tr, daily)
                        per[sym] = {k: sm[k] for k in ('total', 'trades', 'days_traded', 'win_rate_pct', 'avg_trade_pct', 'first_half', 'second_half')}
                        per_daily[sym] = daily
                        for t in tr:
                            ntr[t['day']] += 1
                    row = {'T_pct': T * 100, 'exit': ex, 'variant': label, 'cost_bps': cost * 1e4, 'per_symbol': per,
                           'portfolio': summarize_port(per_daily), 'symbols_positive': sum(per[s]['total'] > 0 for s in S.SYMS),
                           'trades_total': sum(ntr.values()), 'days_with_trades': len(ntr)}
                    out['main_5min'].append(row)

    # second check: 1-minute for SNDK/MU/WDC, gate from completed 5-minute bars for the rest
    b1raw = convert(F1_OLD)
    s1, e1 = '2026-08-10', '2026-09-21'
    mixed = {}
    for s in S.SYMS:
        if s in ONE_MIN_SYMS:
            mixed[s] = b1raw[s]
        else:
            rows = []
            for r in b5[s]:
                if s1 <= r[0][:10] <= e1:
                    hh, mm = int(r[0][11:13]), int(r[0][14:16]) + 4
                    rows.append([f"{r[0][:11]}{hh:02d}:{mm:02d}:00Z"] + r[1:])
            mixed[s] = rows
    for T in (0.005, 0.008, 0.012):
        for cost in (0.0005, 0.0):
            for sym in ONE_MIN_SYMS:
                tr, daily = run_cdt(sym, mixed, s1, e1, 1, T, 'A', cost, True, True, pc)
                sm = S.summarize(tr, daily)
                out['second_1min'].append({'symbol': sym, 'T_pct': T * 100, 'exit': 'A', 'variant': 'your setup', 'cost_bps': cost * 1e4,
                                           **{k: sm[k] for k in ('total', 'trades', 'days_traded', 'sessions', 'win_rate_pct', 'avg_trade_pct', 'first_half', 'second_half')}})
    json.dump(out, open(OUT, 'w'), indent=1)

    print(f"\nMAIN 5-min, {START}..{END}, primary (T 0.8%, exit A, your setup)")
    for cost in (0.0005, 0.0):
        r = [x for x in out['main_5min'] if x['T_pct'] == 0.8 and x['exit'] == 'A' and x['variant'] == 'your setup' and x['cost_bps'] == cost * 1e4][0]
        print(f"  {cost*1e4:.0f} bps: portfolio {r['portfolio']}  trades {r['trades_total']} on {r['days_with_trades']} days")
        for s in S.SYMS:
            p = r['per_symbol'][s]
            print(f"     {s:5} trades {p['trades']:3d} days {p['days_traded']:2d} win {(p['win_rate_pct'] or 0):5.1f} avg {(p['avg_trade_pct'] or 0):6.3f}  total {p['total']:8,.0f}  H1 {p['first_half']:7,.0f} H2 {p['second_half']:7,.0f}  hold {out['buy_and_hold_5min'][s]:8,.0f}")
    print('\nALL 5-min portfolio rows')
    for r in out['main_5min']:
        p = r['portfolio']
        print(f"  T{r['T_pct']:.1f} {r['exit']} {r['variant']:17} {r['cost_bps']:.0f}bps  total {p['total']:7,.0f} H1 {p['first_half']:6,.0f} H2 {p['second_half']:6,.0f} DD {p['max_drawdown']:6,.0f} pos {r['symbols_positive']} trades {r['trades_total']}")
    print('\nSECOND CHECK 1-min (SNDK/MU/WDC, Aug 10 - Sep 21), your setup exit A, $10k each')
    for r in out['second_1min']:
        print(f"  {r['symbol']:5} T{r['T_pct']:.1f} {r['cost_bps']:.0f}bps trades {r['trades']:3d} days {r['days_traded']:2d}/{r['sessions']} win {(r['win_rate_pct'] or 0):5.1f} avg {(r['avg_trade_pct'] or 0):6.3f} total {r['total']:7,.0f} H1 {r['first_half']:6,.0f} H2 {r['second_half']:6,.0f}")


if __name__ == '__main__':
    main()
