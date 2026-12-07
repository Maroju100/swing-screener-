#!/usr/bin/env python3
"""20 trading setups on 18 years of data, judged out of sample (asked 2026-12-07).

PAPER RESEARCH ONLY - never places orders.

Why this exists: every earlier test in this repo used ~6 months of 8 correlated
semis, which cannot tell an edge from a lucky regime. This test uses 2008-2026 daily
bars (split + dividend adjusted) for SPY, QQQ, SMH, IWM and 7 semis (SNDK has no long
history), splits the time in two, and requires a setup to work in BOTH halves.

ALL RULES AND PASS CRITERIA BELOW WERE FIXED BEFORE THE FIRST RUN (committed first).

Execution model (no look-ahead): a signal is computed from data up to a day's close.
 - "next open" setups trade at the next day's open;
 - "at close" setups (IBS, overnight, turn of month) trade in the closing auction of
   the signal day, which in practice needs an order a minute or two before the close.
Each day's return is split into the overnight leg (prev close -> open) and the day leg
(open -> close), so a position held only overnight or only intraday is priced exactly.
Cost: 5 bps per side on every change in exposure.

Periods: IN-SAMPLE 2008-11-03 .. 2017-12-29; OUT-OF-SAMPLE 2018-01-02 .. 2026-12-04
(includes the 2018 sell-off, the 2020 crash, the 2022 bear market and 2025-26).

Benchmark: buy-and-hold of the same asset (equal-weight basket for multi-asset setups).

PASS = all of:
 1. CAGR > 0 in both periods (after costs)
 2. Sharpe ratio above the benchmark's in both periods
 3. out of sample, at least 60% of calendar years positive
 4. out of sample, maximum drawdown smaller than the benchmark's
 5. out of sample, block-bootstrap P(Sharpe above benchmark) >= 0.95
PARTIAL = 1 and 2 pass but not all of 3-5.  FAIL otherwise.
With 20 setups tested, about one would pass check 5 by luck alone, so a lone PASS
still needs forward confirmation before it is treated as real.

Setups:
 Trend / momentum (next open)
  1 SPY_SMA200        hold SPY while its close > 200-day average, else cash
  2 QQQ_SMA200        same for QQQ
  3 SMH_SMA200        same for SMH (semiconductor ETF)
  4 DUAL_MOMENTUM     month end: hold whichever of SPY/QQQ/SMH has the best 12-month
                      return, if that return > 0, else cash
  5 SEMI_XS_MOMENTUM  month end: hold the 3 of 7 semis with the best 6-month return
                      (skipping the last month), equal weight
  6 SEMI_XS_MOM_GATED same, but cash while SMH < its 200-day average
  7 SMH_VOL_TARGET    SMH sized to 25% annual volatility (20-day realized), max 1x,
                      resized only when the target moves by more than 0.1
 Mean reversion
  8 SPY_RSI2          buy when RSI(2) < 10 and close > 200-day avg; sell when close >
                      5-day avg (next open)
  9 QQQ_RSI2          same for QQQ
 10 SEMI_RSI2         same rule on each of the 7 semis, 1/7 of capital each
 11 SPY_IBS           (at close) hold close-to-close after a day that closed in the
                      bottom 20% of its range (IBS < 0.2)
 12 QQQ_IBS           same for QQQ
 13 SMH_3DOWN         after 3 down closes with close > 200-day avg, buy next open; sell
                      next open after a close above the prior day's high, or after 5 days
 Calendar / structural (at close)
 14 SPY_OVERNIGHT     buy at the close, sell at the next open, every day
 15 SMH_OVERNIGHT     same for SMH
 16 SEMI_OVERNIGHT    same for the 7 semis, equal weight
 17 SPY_TURN_OF_MONTH hold SPY from the close 4 trading days before month end to the
                      close of the 3rd trading day of the next month
 18 SPY_OVERNIGHT_TREND overnight holding only while SPY > its 200-day average
 Intraday (30-minute bars, 2026-01-30 .. 2026-12-04 only - one window, no in-sample)
 19 INTRADAY_MOM_SPY  if the first half hour closes above yesterday's close, buy the
                      last half hour (open -> close of the final bar)
 20 INTRADAY_MOM_SMH  same for SMH
 Benchmark for 19/20: always holding the last half hour. Judged on: positive after
 costs, above the benchmark, and positive in both halves of the window.

Reproduce: python3 scripts/twenty_setups.py   ->  data/research/twenty_setups.json
"""
import json, math, os, random, statistics
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAILY = os.path.join(ROOT, 'data', 'daily_2008_2026_adj.json')
M30 = os.path.join(ROOT, 'data', 'etf_30min_2025-07_2026-12.json')
OUT = os.path.join(ROOT, 'data', 'research', 'twenty_setups.json')
SEMIS = ['AMD', 'MU', 'TSM', 'INTC', 'LRCX', 'STX', 'WDC']
COST = 5 / 10000
IS = ('2008-11-03', '2017-12-29')
OOS = ('2018-01-02', '2026-12-04')


def load():
    raw = json.load(open(DAILY))['bars']
    dates = [r[0] for r in raw['SPY']]
    A = {}
    for s, rows in raw.items():
        m = {r[0]: r for r in rows}
        A[s] = dict(o=[m[d][1] for d in dates], h=[m[d][2] for d in dates], l=[m[d][3] for d in dates], c=[m[d][4] for d in dates])
    return dates, A


def sma(x, n):
    out = [None] * len(x); s = 0
    for i, v in enumerate(x):
        s += v
        if i >= n: s -= x[i - n]
        if i >= n - 1: out[i] = s / n
    return out


def rsi(x, n):
    out = [None] * len(x); ag = al = 0
    for i in range(1, len(x)):
        d = x[i] - x[i - 1]; g, l = max(d, 0), max(-d, 0)
        if i <= n: ag += g / n; al += l / n
        else: ag = (ag * (n - 1) + g) / n; al = (al * (n - 1) + l) / n
        if i >= n: out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def simulate(dates, A, ON, ID):
    """ON[s][t], ID[s][t]: capital weight in s during day t's overnight / day leg."""
    T = len(dates); rets = [0.0] * T
    for s in ON:
        a = A[s]
        for t in range(1, T):
            ron = a['o'][t] / a['c'][t - 1] - 1; rid = a['c'][t] / a['o'][t] - 1
            on, idw = ON[s][t], ID[s][t]
            # weight `on` through the overnight leg, then weight `idw` through the day leg;
            # the day leg's capital includes the overnight gain/loss on the part still held
            r = on * ron + idw * rid * (1 + (ron if on > 0 and idw > 0 else 0))
            cost = (abs(on - ID[s][t - 1]) + abs(idw - on)) * COST
            rets[t] += r - cost
    return rets


def from_next_open(D):
    """D[t] decided at close t -> held through day t+1's day leg; carried overnight into t+2."""
    T = len(D); ID = [0.0] * T; ON = [0.0] * T
    for t in range(1, T):
        ID[t] = D[t - 1]
        ON[t] = D[t - 2] if t >= 2 else 0.0
    return ON, ID


def from_close(D):
    """D[t] decided at close t and executed in the closing auction -> held close t to close t+1."""
    T = len(D); ID = [0.0] * T; ON = [0.0] * T
    for t in range(1, T):
        ON[t] = D[t - 1]; ID[t] = D[t - 1]
    return ON, ID


def metrics(dates, rets, lo, hi):
    idx = [i for i, d in enumerate(dates) if lo <= d <= hi]
    r = [rets[i] for i in idx]
    eq = 1; peak = 1; mdd = 0; yearly = defaultdict(lambda: 1.0)
    for i, x in zip(idx, r):
        eq *= (1 + x); peak = max(peak, eq); mdd = min(mdd, eq / peak - 1); yearly[dates[i][:4]] *= (1 + x)
    yrs = len(r) / 252
    sd = statistics.pstdev(r)
    return dict(cagr=round((eq ** (1 / yrs) - 1) * 100, 2), sharpe=round(statistics.mean(r) / sd * math.sqrt(252), 2) if sd else 0,
                maxdd=round(mdd * 100, 1), years_pos_pct=round(100 * sum(1 for v in yearly.values() if v > 1) / len(yearly)),
                exposure_note=None), r


def boot_sharpe_p(a, b, n=2000, block=20, seed=11):
    random.seed(seed); L = len(a); wins = 0
    sh = lambda x: statistics.mean(x) / (statistics.pstdev(x) or 1e-12)
    for _ in range(n):
        xa, xb = [], []
        while len(xa) < L:
            j = random.randrange(0, L - block)
            xa += a[j:j + block]; xb += b[j:j + block]
        if sh(xa[:L]) > sh(xb[:L]): wins += 1
    return round(wins / n, 3)


def zeros(T): return [0.0] * T


def build(dates, A):
    T = len(dates); S = {}
    sma200 = {s: sma(A[s]['c'], 200) for s in A}
    sma5 = {s: sma(A[s]['c'], 5) for s in A}
    rsi2 = {s: rsi(A[s]['c'], 2) for s in A}
    month_end = [t + 1 >= T or dates[t + 1][5:7] != dates[t][5:7] for t in range(T)]
    def trend(s):
        D = [1.0 if sma200[s][t] and A[s]['c'][t] > sma200[s][t] else 0.0 for t in range(T)]
        ON, ID = from_next_open(D); return {s: ON}, {s: ID}, [s]
    for name, s in [('1 SPY_SMA200', 'SPY'), ('2 QQQ_SMA200', 'QQQ'), ('3 SMH_SMA200', 'SMH')]:
        S[name] = trend(s)
    # 4 dual momentum
    D = {s: zeros(T) for s in ('SPY', 'QQQ', 'SMH')}; cur = None
    for t in range(T):
        if month_end[t] and t >= 252:
            r12 = {s: A[s]['c'][t] / A[s]['c'][t - 252] - 1 for s in D}
            best = max(r12, key=r12.get); cur = best if r12[best] > 0 else None
        for s in D: D[s][t] = 1.0 if cur == s else 0.0
    ON, ID = {}, {}
    for s in D: ON[s], ID[s] = from_next_open(D[s])
    S['4 DUAL_MOMENTUM'] = (ON, ID, ['SPY'])
    # 5/6 semis cross-sectional momentum
    for name, gated in [('5 SEMI_XS_MOMENTUM', False), ('6 SEMI_XS_MOM_GATED', True)]:
        D = {s: zeros(T) for s in SEMIS}; hold = []
        for t in range(T):
            if month_end[t] and t >= 147:
                sc = {s: A[s]['c'][t - 21] / A[s]['c'][t - 147] - 1 for s in SEMIS}
                hold = sorted(sc, key=sc.get, reverse=True)[:3]
            on = not gated or (sma200['SMH'][t] and A['SMH']['c'][t] > sma200['SMH'][t])
            for s in SEMIS: D[s][t] = (1 / 3 if (s in hold and on) else 0.0)
        ON, ID = {}, {}
        for s in SEMIS: ON[s], ID[s] = from_next_open(D[s])
        S[name] = (ON, ID, SEMIS)
    # 7 vol target
    c = A['SMH']['c']; D = zeros(T); w = 0.0
    for t in range(21, T):
        rr = [c[i] / c[i - 1] - 1 for i in range(t - 19, t + 1)]
        vol = statistics.pstdev(rr) * math.sqrt(252)
        tgt = min(1.0, 0.25 / vol) if vol > 0 else 1.0
        if abs(tgt - w) > 0.1: w = tgt
        D[t] = w
    ON, ID = from_next_open(D); S['7 SMH_VOL_TARGET'] = ({'SMH': ON}, {'SMH': ID}, ['SMH'])
    # 8-10 RSI2
    def rsi2_pos(s, wt):
        D = zeros(T); inpos = False
        for t in range(T):
            if not inpos and rsi2[s][t] is not None and sma200[s][t] and rsi2[s][t] < 10 and A[s]['c'][t] > sma200[s][t]: inpos = True
            elif inpos and sma5[s][t] and A[s]['c'][t] > sma5[s][t]: inpos = False
            D[t] = wt if inpos else 0.0
        return from_next_open(D)
    for name, s in [('8 SPY_RSI2', 'SPY'), ('9 QQQ_RSI2', 'QQQ')]:
        ON, ID = rsi2_pos(s, 1.0); S[name] = ({s: ON}, {s: ID}, [s])
    ON, ID = {}, {}
    for s in SEMIS: ON[s], ID[s] = rsi2_pos(s, 1 / 7)
    S['10 SEMI_RSI2'] = (ON, ID, SEMIS)
    # 11-12 IBS
    for name, s in [('11 SPY_IBS', 'SPY'), ('12 QQQ_IBS', 'QQQ')]:
        a = A[s]; D = [1.0 if a['h'][t] > a['l'][t] and (a['c'][t] - a['l'][t]) / (a['h'][t] - a['l'][t]) < 0.2 else 0.0 for t in range(T)]
        ON, ID = from_close(D); S[name] = ({s: ON}, {s: ID}, [s])
    # 13 SMH 3 down
    a = A['SMH']; D = zeros(T); inpos = False; held = 0
    for t in range(3, T):
        if not inpos:
            if sma200['SMH'][t] and a['c'][t] > sma200['SMH'][t] and all(a['c'][t - j] < a['c'][t - j - 1] for j in range(3)):
                inpos = True; held = 0
        else:
            held += 1
            if a['c'][t] > a['h'][t - 1] or held >= 5: inpos = False
        D[t] = 1.0 if inpos else 0.0
    ON, ID = from_next_open(D); S['13 SMH_3DOWN'] = ({'SMH': ON}, {'SMH': ID}, ['SMH'])
    # 14-16 overnight
    def overnight(syms, gate=None):
        ON, ID = {}, {}
        for s in syms:
            on = zeros(T)
            for t in range(1, T):
                ok = True if gate is None else gate(t - 1)
                on[t] = (1 / len(syms)) if ok else 0.0
            ON[s] = on; ID[s] = zeros(T)
        return ON, ID
    for name, syms in [('14 SPY_OVERNIGHT', ['SPY']), ('15 SMH_OVERNIGHT', ['SMH']), ('16 SEMI_OVERNIGHT', SEMIS)]:
        ON, ID = overnight(syms); S[name] = (ON, ID, syms)
    ON, ID = overnight(['SPY'], gate=lambda t: bool(sma200['SPY'][t] and A['SPY']['c'][t] > sma200['SPY'][t]))
    S['18 SPY_OVERNIGHT_TREND'] = (ON, ID, ['SPY'])
    # 17 turn of month: in window from close of 4th-last day to close of 3rd day
    pos_in_month = [0] * T; from_end = [0] * T
    t = 0
    while t < T:
        u = t
        while u + 1 < T and dates[u + 1][5:7] == dates[t][5:7]: u += 1
        for k in range(t, u + 1): pos_in_month[k] = k - t + 1; from_end[k] = u - k + 1
        t = u + 1
    D = [1.0 if (from_end[t] <= 4 and from_end[t] >= 2) or from_end[t] == 1 or pos_in_month[t] <= 2 else 0.0 for t in range(T)]
    # held from close t to close t+1 when D[t]: covers close of 4th-last ... close of 3rd day
    ON, ID = from_close(D); S['17 SPY_TURN_OF_MONTH'] = ({'SPY': ON}, {'SPY': ID}, ['SPY'])
    return S


def intraday(sym):
    raw = json.load(open(M30))['bars'][sym]
    days = defaultdict(list)
    for r in raw: days[r[0][:10]].append(r)
    keys = sorted(days); res = []
    for i in range(1, len(keys)):
        today, prev = days[keys[i]], days[keys[i - 1]]
        if len(today) < 7 or keys[i] > '2026-12-04': continue
        r_first = today[0][4] / prev[-1][4] - 1
        last = today[-1]; r_last = last[4] / last[1] - 1
        res.append(dict(day=keys[i], signal=r_first > 0, r_last=r_last))
    strat = [(x['r_last'] - 2 * COST) if x['signal'] else 0.0 for x in res]
    bench = [x['r_last'] - 2 * COST for x in res]
    traded = [x for x in strat if x != 0.0]
    h = len(res) // 2
    def tot(v): return round((math.prod(1 + x for x in v) - 1) * 100, 2)
    sd = statistics.pstdev(traded) if len(traded) > 1 else 0
    out = dict(days=len(res), trades=len(traded), total_pct=tot(strat), bench_total_pct=tot(bench),
               avg_trade_bps=round(statistics.mean(traded) * 1e4, 1) if traded else None,
               t_stat=round(statistics.mean(traded) / (sd / math.sqrt(len(traded))), 2) if sd else None,
               win_pct=round(100 * sum(1 for x in traded if x > 0) / len(traded), 1) if traded else None,
               half1_pct=tot(strat[:h]), half2_pct=tot(strat[h:]),
               window=[res[0]['day'], res[-1]['day']])
    out['verdict'] = 'PASS' if (out['total_pct'] > 0 and out['total_pct'] > out['bench_total_pct'] and out['half1_pct'] > 0 and out['half2_pct'] > 0) else 'FAIL'
    return out


def main():
    dates, A = load()
    S = build(dates, A)
    results = {}
    for name in sorted(S, key=lambda n: int(n.split()[0])):
        ON, ID, bench_syms = S[name]
        T = len(dates)
        rets = simulate(dates, A, ON, ID)
        w = 1 / len(bench_syms)
        bON = {s: [w] * T for s in bench_syms}; bID = {s: [w] * T for s in bench_syms}
        bench = simulate(dates, A, bON, bID)
        row = {}
        for per, (lo, hi) in [('IS', IS), ('OOS', OOS)]:
            m, r = metrics(dates, rets, lo, hi); bm, br = metrics(dates, bench, lo, hi)
            expo = [ (sum(ON[s][i] for s in ON) + sum(ID[s][i] for s in ID)) / 2 for i, d in enumerate(dates) if lo <= d <= hi]
            m['exposure_pct'] = round(100 * statistics.mean(expo)); m.pop('exposure_note')
            bm.pop('exposure_note')
            row[per] = m; row[per + '_bench'] = bm
            if per == 'OOS': row['oos_p_sharpe_beats_bench'] = boot_sharpe_p(r, br)
        c1 = row['IS']['cagr'] > 0 and row['OOS']['cagr'] > 0
        c2 = row['IS']['sharpe'] > row['IS_bench']['sharpe'] and row['OOS']['sharpe'] > row['OOS_bench']['sharpe']
        c3 = row['OOS']['years_pos_pct'] >= 60
        c4 = row['OOS']['maxdd'] > row['OOS_bench']['maxdd']
        c5 = row['oos_p_sharpe_beats_bench'] >= 0.95
        row['checks'] = dict(cagr_pos_both=c1, sharpe_beats_both=c2, oos_years_pos_60=c3, oos_dd_better=c4, oos_boot_95=c5)
        row['verdict'] = 'PASS' if all([c1, c2, c3, c4, c5]) else ('PARTIAL' if c1 and c2 else 'FAIL')
        results[name] = row
    results['19 INTRADAY_MOM_SPY'] = intraday('SPY')
    results['20 INTRADAY_MOM_SMH'] = intraday('SMH')
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({'label': 'MEASURED', 'cost_bps_per_side': 5, 'in_sample': IS, 'out_of_sample': OOS, 'results': results}, open(OUT, 'w'), indent=1)
    print(f"{'setup':24}{'IS cagr/sh':>14}{'bench':>12}{'OOS cagr/sh':>14}{'bench':>12}{'OOS dd':>8}{'b dd':>7}{'yrs+':>6}{'P':>6}{'exp%':>6}  verdict")
    for name, r in results.items():
        if 'IS' not in r:
            print(f"{name:24} days {r['days']} trades {r['trades']} total {r['total_pct']}% vs always {r['bench_total_pct']}% | halves {r['half1_pct']}/{r['half2_pct']} | avg {r['avg_trade_bps']}bps t {r['t_stat']}  {r['verdict']}")
            continue
        I, Ib, O, Ob = r['IS'], r['IS_bench'], r['OOS'], r['OOS_bench']
        print(f"{name:24}{I['cagr']:>7}/{I['sharpe']:<6}{Ib['cagr']:>6}/{Ib['sharpe']:<5}{O['cagr']:>7}/{O['sharpe']:<6}{Ob['cagr']:>6}/{Ob['sharpe']:<5}{O['maxdd']:>8}{Ob['maxdd']:>7}{O['years_pos_pct']:>6}{r['oos_p_sharpe_beats_bench']:>6}{O['exposure_pct']:>6}  {r['verdict']}")


if __name__ == '__main__':
    main()
