#!/usr/bin/env python3
"""The SNDK morning-surge setup (scripts/sndk_morning_surge.py), run on each of the 8 semis.

Asked 2026-12-17: "Test the same setup on all 8 semis".

PRE-REGISTERED (committed before the first run): rules are IDENTICAL to
sndk_morning_surge.py, with the traded stock swapped in for SNDK:
- Gate: >= 7 of 8 semis above previous close AND the traded stock above its own VWAP.
- Entry: traded stock's 10-minute return >= T (0.5 / 0.8 / 1.2 %), mornings 8:30-11:00 CT.
- Exit A (primary): last-5-minute return <= 0. Exit B: 0.5% off the high since entry.
- Stop -1%, flat at the close, fills at the next bar's open, 5 bps/side (and 0 bps).
- Primary row: T = 0.8%, exit A, morning-only with gate, 5 bps (same as the SNDK study).
Reported two ways:
 1. Each stock on its own with $10,000 (comparable to the SNDK result).
 2. One $10,000 portfolio: $1,250 per stock, all 8 trading the setup at once.
Self-check: the generalized code must reproduce the committed SNDK primary row to the cent,
or the script exits without reporting.

Run: python3 scripts/semis_morning_surge_all8.py -> data/research/semis_morning_surge_all8.json
"""
import json, os, sys, inspect, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sndk_morning_surge as S

src = inspect.getsource(S.run)
src = src.replace("def run(bars_all,", "def run_sym(sym, bars_all,", 1)
assert src.count("bars_all['SNDK']") == 1 and src.count("pc['SNDK']") == 1
src = src.replace("bars_all['SNDK']", "bars_all[sym]").replace("pc['SNDK']", "pc[sym]")
ns = dict(S.__dict__)
exec(compile(src, '<run_sym>', 'exec'), ns)
run_sym = ns['run_sym']
OUT = os.path.join(S.ROOT, 'data', 'research', 'semis_morning_surge_all8.json')


def bench(bars_all, sym, s, e):
    sd = S.by_day([r for r in bars_all[sym] if s <= r[0][:10] <= e])
    ks = list(sd)
    return round(S.CAP * (sd[ks[-1]][-1][4] / sd[ks[0]][0][1] - 1), 2)


def main():
    pc = S.prev_closes()
    b1 = json.load(open(S.F1))['bars']
    b5 = json.load(open(S.F5))['bars']
    # self-check against the committed SNDK study
    ref = [r for r in json.load(open(S.OUT))['results'] if 'trade_list' in r][0]
    tr, daily = run_sym('SNDK', b1, '2026-11-04', '2026-12-16', 1, 0.008, 'A', 0.0005, True, True, pc)
    got = S.summarize(tr, daily)['total']
    if abs(got - ref['total']) > 0.005:
        sys.exit(f'SELF-CHECK FAILED: SNDK {got} vs committed {ref["total"]}')
    print(f'self-check PASS: SNDK primary row {got} == committed {ref["total"]}')

    out = {'self_check': {'sndk_primary_total': got}, 'results': [], 'portfolio': [], 'buy_and_hold': {}}
    setups = [('1min', b1, '2026-11-04', '2026-12-16', 1), ('5min', b5, '2026-09-16', '2026-12-16', 5)]
    for name, bars, s, e, mpb in setups:
        out['buy_and_hold'][name] = {sym: bench(bars, sym, s, e) for sym in S.SYMS}
        for T in (0.005, 0.008, 0.012):
            for ex in ('A', 'B'):
                for mo, gate, label in ((True, True, 'your setup'), (False, True, 'all-day entries'), (True, False, 'no group-up gate')):
                    for cost in (0.0005, 0.0):
                        port = collections.defaultdict(float)
                        per = {}
                        for sym in S.SYMS:
                            tr, daily = run_sym(sym, bars, s, e, mpb, T, ex, cost, mo, gate, pc)
                            sm = S.summarize(tr, daily)
                            per[sym] = {k: sm[k] for k in ('total', 'trades', 'days_traded', 'win_rate_pct', 'avg_trade_pct', 'first_half', 'second_half', 'max_drawdown')}
                            for d, v in daily.items():
                                port[d] += v / 8.0
                        days = sorted(port)
                        vals = [port[d] for d in days]
                        h = len(days) // 2
                        eq = pk = mdd = 0.0
                        for v in vals:
                            eq += v; pk = max(pk, eq); mdd = min(mdd, eq - pk)
                        key = {'data': name, 'T_pct': T * 100, 'exit': ex, 'variant': label, 'cost_bps': cost * 1e4}
                        out['results'].append({**key, 'per_symbol': per})
                        out['portfolio'].append({**key, 'total': round(sum(vals), 2), 'first_half': round(sum(vals[:h]), 2),
                                                 'second_half': round(sum(vals[h:]), 2), 'max_drawdown': round(mdd, 2),
                                                 'symbols_positive': sum(per[x]['total'] > 0 for x in S.SYMS)})
    json.dump(out, open(OUT, 'w'), indent=1)

    print('\nPRIMARY (T 0.8%, exit A, your setup) - each stock alone with $10,000')
    for name in ('1min', '5min'):
        for cost in (0.0005, 0.0):
            r = [x for x in out['results'] if x['data'] == name and x['T_pct'] == 0.8 and x['exit'] == 'A' and x['variant'] == 'your setup' and x['cost_bps'] == cost * 1e4][0]
            print(f"\n{name} {cost*1e4:.0f}bps  sym   trades days win%  avg%     total      H1      H2   hold")
            for sym in S.SYMS:
                p = r['per_symbol'][sym]
                print(f"            {sym:5} {p['trades']:5d} {p['days_traded']:4d} {(p['win_rate_pct'] or 0):5.1f} {(p['avg_trade_pct'] or 0):6.3f} {p['total']:9,.0f} {p['first_half']:7,.0f} {p['second_half']:7,.0f} {out['buy_and_hold'][name][sym]:7,.0f}")
    print('\nPORTFOLIO $1,250 per stock')
    print(f"{'data':4} {'T%':>3} {'ex':2} {'variant':17} {'bps':>3} {'total':>8} {'H1':>7} {'H2':>7} {'maxDD':>7} {'#pos':>4}")
    for p in out['portfolio']:
        print(f"{p['data']:4} {p['T_pct']:3.1f} {p['exit']:2} {p['variant']:17} {p['cost_bps']:3.0f} {p['total']:8,.0f} {p['first_half']:7,.0f} {p['second_half']:7,.0f} {p['max_drawdown']:7,.0f} {p['symbols_positive']:4d}")


if __name__ == '__main__':
    main()
