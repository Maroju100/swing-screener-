#!/usr/bin/env python3
"""Replay of the semis-dashboard day-trading ROUTINE on 12 weeks of 5-minute bars.

PAPER RESEARCH ONLY. Never places orders. Asked 2026-12-04: "Replay the routine on
12 weeks of 5-min bars and give pl, trades table and all the needed details".

The routine is the reading checklist written for the Semis Momentum dashboard
(opening strength + VWAP + running tick-volume + MACD + exit confidence + ATR).
ALL RULES AND PARAMETERS BELOW WERE FIXED BEFORE THE FIRST RUN and are not tuned.
Every number this prints is MEASURED by bar-by-bar replay; nothing is scaled.

RULES (decided at the CLOSE of a 5-min bar, filled at the OPEN of the next bar):
  Universe AMD MU WDC SNDK TSM INTC LRCX STX, long only, benchmark SPY.
  Capital $15,000, fixed notional (no compounding): $3,750 per trade, max 4 open,
  max 2 entries per symbol per day.
  Day type: basket efficiency ratio over the first 30 min (mean over the 8 semis of
  |net| / path of 5-min closes). Below 0.18 = choppy -> half size ($1,875).
  No entry decision before 10:00 ET (first 30 min), no entry fill after 15:00 ET.
  ENTRY - all of:
    a) since-open return >= average of the other seven (vs basket >= 0)
       AND since-open return > SPY's since-open return (RS > 0 vs SPY)
    b) close above today's VWAP
    c) running tick-volume net (buy - sell since open) higher than 3 bars ago
    d) MACD(12,26,9) histogram > 0 and rising
    e) pullback that held: bar low within 0.3% of VWAP (or below it), close above
    f) not late: exit-confidence score < 20 (dashboard formula)
    Ties ranked by vs-basket, strongest first.
  EXIT - checked at each bar close, first match wins:
    1) close below VWAP                         -> sell all  (VWAP_STOP)
    2) close <= entry - 1 x ATR(14) at entry    -> sell all  (ATR_STOP)
    3) exit-confidence >= 20, first time        -> sell half (TRIM)
    4) tick-volume net below 3 bars ago and
       close above entry                        -> sell all  (FLOW_ROLLOVER)
    5) last bar of the day                      -> sell all at that close (EOD)
  Cost: 5 bps per side (also reported at 0 and 10).
  Tick rule: a bar's volume is buying if its close > previous close, selling if <.

Reproduce:  python3 scripts/semis_daytrade_routine_replay.py
Data:       data/semis_5min_2026-09-10_2026-12-04.json (Robinhood 5-minute bars)
Outputs:    data/research/daytrade_routine_replay.json
            data/research/daytrade_routine_trades.csv
"""
import csv, json, math, os, random, statistics
from collections import defaultdict
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data', 'semis_5min_2026-09-10_2026-12-04.json')
OUT_JSON = os.path.join(ROOT, 'data', 'research', 'daytrade_routine_replay.json')
OUT_CSV = os.path.join(ROOT, 'data', 'research', 'daytrade_routine_trades.csv')

SEMIS = ["AMD", "MU", "WDC", "SNDK", "TSM", "INTC", "LRCX", "STX"]
BENCH = "SPY"
CAPITAL = 15000.0
NOTIONAL = 3750.0
MAX_OPEN = 4
MAX_ENTRIES_PER_SYM_DAY = 2
CHOPPY_ER = 0.18
FIRST_DECISION_IDX = 5     # bar 9:55-10:00 closes at 10:00 ET
LAST_ENTRY_FILL_IDX = 66   # bar beginning 15:00 ET
PULLBACK_BAND = 0.003
EXITCONF_LATE = 20.0
EXCLUDE_DAYS = {"2026-12-04"}  # fetched mid-session: incomplete
FIRST_TRADE_DAY = "2026-09-11"  # 09-10 is indicator warm-up only

ET = timezone(timedelta(hours=-4))


def et_offset(day):
    # US DST ended 2026-11-01
    return timedelta(hours=-4) if day < "2026-11-01" else timedelta(hours=-5)


def load():
    raw = json.load(open(DATA))['bars']
    out = {}
    for s, rows in raw.items():
        out[s] = [{'ts': r[0], 'o': r[1], 'h': r[2], 'l': r[3], 'c': r[4], 'v': r[5]} for r in rows]
    return out


def ema(vals, n):
    k = 2 / (n + 1); out = []; e = None
    for v in vals:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def indicators(bars):
    """Continuous (multi-day) MACD hist and Wilder ATR14; per-day VWAP, tick net, exit-conf."""
    c = [b['c'] for b in bars]
    e12, e26 = ema(c, 12), ema(c, 26)
    macd = [a - b for a, b in zip(e12, e26)]
    sig = ema(macd, 9)
    hist = [m - s for m, s in zip(macd, sig)]
    atr = []; a = None
    for i, b in enumerate(bars):
        pc = bars[i - 1]['c'] if i else b['o']
        tr = max(b['h'] - b['l'], abs(b['h'] - pc), abs(b['l'] - pc))
        a = tr if a is None else (a * 13 + tr) / 14
        atr.append(a)
    for i, b in enumerate(bars):
        b['hist'] = hist[i]; b['atr'] = atr[i]
        b['day'] = b['ts'][:10]
    # per day
    byday = defaultdict(list)
    for i, b in enumerate(bars):
        byday[b['day']].append(i)
    for day, idxs in byday.items():
        pv = vol = 0.0; net = 0.0; closes = []
        o = bars[idxs[0]]['o']
        for k, i in enumerate(idxs):
            b = bars[i]
            tp = (b['h'] + b['l'] + b['c']) / 3
            pv += tp * b['v']; vol += b['v']
            b['vwap'] = pv / vol if vol > 0 else b['c']
            ref = o if k == 0 else bars[idxs[k - 1]]['c']
            net += b['v'] if b['c'] > ref else (-b['v'] if b['c'] < ref else 0)
            b['net'] = net
            b['k'] = k
            b['dopen'] = o
            closes.append(b['c'])
            # exit-confidence (dashboard formula)
            if b['c'] > b['vwap']:
                rngc = (max(closes) - min(closes)) if len(closes) > 3 else b['c'] * 0.01
                ext = (b['c'] - b['vwap']) / (rngc if rngc > 0 else b['c'] * 0.01)
                lo = max(0, i - 20); base = bars[lo:i]
                avgv = sum(x['v'] for x in base) / len(base) if len(base) >= 5 else None
                relv = b['v'] / avgv if avgv and avgv > 0 else 1.0
                sext = max(0, min(100, ext * 100)); svol = max(0, min(100, (relv - 1) / 2 * 100))
                b['xconf'] = 0.45 * sext + 0.55 * svol
            else:
                b['xconf'] = 0.0
    return byday


def run(cost_bps, D=None, days_filter=None):
    D = D or load()
    byday = {s: indicators(D[s]) for s in D}
    idx = {s: {b['ts']: i for i, b in enumerate(D[s])} for s in D}
    cost = cost_bps / 10000.0
    days = sorted(d for d in byday[BENCH] if d >= FIRST_TRADE_DAY and d not in EXCLUDE_DAYS)
    if days_filter:
        days = [d for d in days if days_filter(d)]
    trades = []; daily = {}; day_meta = {}
    for day in days:
        stamps = [D[BENCH][i]['ts'] for i in byday[BENCH][day]]
        n = len(stamps)
        def bar(s, k):
            i = idx[s].get(stamps[k])
            return D[s][i] if i is not None else None
        # day type
        ers = []
        for s in SEMIS:
            cl = [bar(s, k)['c'] for k in range(min(6, n)) if bar(s, k)]
            if len(cl) >= 3:
                path = sum(abs(cl[j] - cl[j - 1]) for j in range(1, len(cl)))
                ers.append(abs(cl[-1] - cl[0]) / path if path > 0 else 0)
        basket_er = sum(ers) / len(ers) if ers else 0
        choppy = basket_er < CHOPPY_ER
        size = NOTIONAL / 2 if choppy else NOTIONAL
        day_meta[day] = {'basket_er_30m': round(basket_er, 3), 'choppy_half_size': choppy}
        pos = {}; entries = defaultdict(int); pend_entry = []; pend_exit = {}
        day_pnl = 0.0
        for k in range(n):
            # 1) fills at this bar's OPEN for decisions made at the previous close
            for s, frac, reason in list(pend_exit.values()):
                b = bar(s, k)
                if not b or s not in pos: continue
                p = pos[s]; sh = p['shares'] * frac
                px = b['o'] * (1 - cost)
                pnl = sh * (px - p['fill'])
                p['legs'].append({'t': b['ts'], 'px': b['o'], 'sh': sh, 'reason': reason, 'pnl': pnl})
                p['shares'] -= sh; day_pnl += pnl
                if frac < 1: p['trimmed'] = True
                if p['shares'] <= 1e-9:
                    trades.append(close_trade(p)); del pos[s]
            pend_exit = {}
            for s, rank in pend_entry:
                if s in pos or len(pos) >= MAX_OPEN: continue
                b = bar(s, k)
                if not b: continue
                fill = b['o'] * (1 + cost)
                pos[s] = {'sym': s, 'day': day, 'entry_t': b['ts'], 'entry_px': b['o'], 'fill': fill,
                          'shares': size / fill, 'shares0': size / fill, 'notional': size,
                          'atr': bar(s, k - 1)['atr'], 'trimmed': False, 'legs': [],
                          'vs_basket_at_signal': rank, 'choppy': choppy}
                entries[s] += 1
            pend_entry = []
            # 2) decisions at this bar's CLOSE
            last = (k == n - 1)
            for s in list(pos):
                b = bar(s, k)
                if not b: continue
                p = pos[s]
                if last:
                    sh = p['shares']; px = b['c'] * (1 - cost); pnl = sh * (px - p['fill'])
                    p['legs'].append({'t': b['ts'], 'px': b['c'], 'sh': sh, 'reason': 'EOD', 'pnl': pnl})
                    day_pnl += pnl; p['shares'] = 0
                    trades.append(close_trade(p)); del pos[s]; continue
                prev3 = bar(s, k - 3) if k >= 3 else None
                if b['c'] < b['vwap']:
                    pend_exit[s] = (s, 1.0, 'VWAP_STOP')
                elif b['c'] <= p['entry_px'] - p['atr']:
                    pend_exit[s] = (s, 1.0, 'ATR_STOP')
                elif not p['trimmed'] and b['xconf'] >= EXITCONF_LATE:
                    pend_exit[s] = (s, 0.5, 'TRIM')
                elif prev3 and b['net'] < prev3['net'] and b['c'] > p['entry_px']:
                    pend_exit[s] = (s, 1.0, 'FLOW_ROLLOVER')
            if last or k < FIRST_DECISION_IDX or k + 1 > LAST_ENTRY_FILL_IDX:
                continue
            since = {}
            for s in SEMIS + [BENCH]:
                b = bar(s, k)
                if b: since[s] = b['c'] / b['dopen'] - 1
            if BENCH not in since: continue
            cands = []
            for s in SEMIS:
                if s in pos or s not in since or entries[s] >= MAX_ENTRIES_PER_SYM_DAY: continue
                b = bar(s, k); b1 = bar(s, k - 1); b3 = bar(s, k - 3)
                if not (b and b1 and b3): continue
                others = [since[x] for x in SEMIS if x != s and x in since]
                vsb = since[s] - sum(others) / len(others)
                ok = (vsb >= 0 and since[s] - since[BENCH] > 0
                      and b['c'] > b['vwap']
                      and b['net'] > b3['net']
                      and b['hist'] > 0 and b['hist'] > b1['hist']
                      and b['l'] <= b['vwap'] * (1 + PULLBACK_BAND)
                      and b['xconf'] < EXITCONF_LATE)
                if ok: cands.append((s, vsb))
            cands.sort(key=lambda x: -x[1])
            pend_entry = [(s, round(v * 100, 2)) for s, v in cands]
        daily[day] = day_pnl
    return trades, daily, day_meta


def close_trade(p):
    sold = sum(l['sh'] for l in p['legs'])
    pnl = sum(l['pnl'] for l in p['legs'])
    avg_exit = sum(l['sh'] * l['px'] for l in p['legs']) / sold
    et = lambda ts: (datetime.fromisoformat(ts.replace('Z', '+00:00')) + et_offset(ts[:10])).strftime('%H:%M')
    t_in = datetime.fromisoformat(p['entry_t'].replace('Z', '+00:00'))
    t_out = datetime.fromisoformat(p['legs'][-1]['t'].replace('Z', '+00:00'))
    return {'date': p['day'], 'symbol': p['sym'],
            'entry_time_et': et(p['entry_t']), 'entry_price': round(p['entry_px'], 4),
            'shares': round(p['shares0'], 6), 'notional': p['notional'],
            'half_size_choppy_day': p['choppy'], 'vs_basket_pp_at_signal': p['vs_basket_at_signal'],
            'exit_time_et': et(p['legs'][-1]['t']), 'avg_exit_price': round(avg_exit, 4),
            'exit_reasons': '+'.join(l['reason'] for l in p['legs']),
            'minutes_held': int((t_out - t_in).total_seconds() // 60) + (5 if p['legs'][-1]['reason'] == 'EOD' else 0),
            'pnl': round(pnl, 2), 'return_pct': round(pnl / p['notional'] * 100, 3)}


def stats(trades, daily):
    pn = [t['pnl'] for t in trades]
    wins = [x for x in pn if x > 0]; losses = [x for x in pn if x <= 0]
    dv = [daily[d] for d in sorted(daily)]
    eq = 0; peak = 0; mdd = 0
    for v in dv:
        eq += v; peak = max(peak, eq); mdd = min(mdd, eq - peak)
    sd = statistics.pstdev(dv) if len(dv) > 1 else 0
    random.seed(7); boots = []
    for _ in range(5000):
        smp = [random.choice(dv) for _ in dv]; boots.append(sum(smp) / len(smp))
    boots.sort()
    return {'total_pnl': round(sum(pn), 2), 'return_on_15k_pct': round(sum(pn) / CAPITAL * 100, 2),
            'trades': len(pn), 'win_rate_pct': round(len(wins) / len(pn) * 100, 1) if pn else None,
            'avg_win': round(statistics.mean(wins), 2) if wins else 0,
            'avg_loss': round(statistics.mean(losses), 2) if losses else 0,
            'profit_factor': round(sum(wins) / -sum(losses), 2) if losses and sum(losses) < 0 else None,
            'days': len(dv), 'days_traded': sum(1 for v in dv if v != 0),
            'green_days': sum(1 for v in dv if v > 0), 'red_days': sum(1 for v in dv if v < 0),
            'best_day': round(max(dv), 2) if dv else 0, 'worst_day': round(min(dv), 2) if dv else 0,
            'max_drawdown': round(mdd, 2),
            'daily_sharpe_annualized': round(statistics.mean(dv) / sd * math.sqrt(252), 2) if sd else None,
            'mean_daily_pnl_95ci': [round(boots[125], 2), round(boots[-126], 2)],
            'p_mean_daily_pnl_gt_0': round(sum(1 for b in boots if b > 0) / len(boots), 3)}


def drift_benchmark(D, cost_bps):
    """Context only: buy all 8 semis at the 10:00 ET open, sell at the close, every day."""
    byday = {s: defaultdict(list) for s in SEMIS}
    for s in SEMIS:
        for b in D[s]: byday[s][b['ts'][:10]].append(b)
    cost = cost_bps / 10000; tot = 0; per = {}
    for day in sorted(byday['AMD']):
        if day < FIRST_TRADE_DAY or day in EXCLUDE_DAYS: continue
        dp = 0
        for s in SEMIS:
            bs = byday[s][day]
            if len(bs) < 7: continue
            buy = bs[6]['o'] * (1 + cost); sell = bs[-1]['c'] * (1 - cost)
            dp += CAPITAL / 8 / buy * (sell - buy)
        per[day] = dp; tot += dp
    return round(tot, 2), per


def main():
    D = load()
    trades, daily, meta = run(5, D)
    days = sorted(daily)
    half = len(days) // 2
    h1, h2 = set(days[:half]), set(days[half:])
    res = {'rules_fixed_before_first_run': True, 'label': 'MEASURED (bar-by-bar replay, 5-min bars)',
           'window': [days[0], days[-1]], 'capital': CAPITAL, 'cost_bps_per_side': 5,
           'all': stats(trades, daily),
           'first_half': stats([t for t in trades if t['date'] in h1], {d: daily[d] for d in h1}),
           'second_half': stats([t for t in trades if t['date'] in h2], {d: daily[d] for d in h2}),
           'halves_split': [days[0], days[half - 1], days[half], days[-1]]}
    res['cost_sensitivity'] = {}
    for c in (0, 5, 10):
        t, d, _ = run(c, D)
        res['cost_sensitivity'][str(c)] = {'total_pnl': round(sum(x['pnl'] for x in t), 2), 'trades': len(t)}
    by_sym = defaultdict(list); by_reason = defaultdict(list); by_month = defaultdict(float)
    for t in trades:
        by_sym[t['symbol']].append(t['pnl'])
        by_reason[t['exit_reasons'].split('+')[-1]].append(t['pnl'])
    for d, v in daily.items(): by_month[d[:7]] += v
    res['by_symbol'] = {s: {'trades': len(v), 'pnl': round(sum(v), 2), 'win_rate_pct': round(sum(1 for x in v if x > 0) / len(v) * 100, 1)} for s, v in sorted(by_sym.items())}
    res['by_final_exit'] = {s: {'trades': len(v), 'pnl': round(sum(v), 2)} for s, v in sorted(by_reason.items())}
    res['by_month'] = {m: round(v, 2) for m, v in sorted(by_month.items())}
    res['choppy_days'] = sum(1 for m in meta.values() if m['choppy_half_size'])
    bt, bper = drift_benchmark(D, 5)
    res['benchmark_all8_10am_to_close'] = {'total_pnl': bt, 'note': 'context only: $15k split over 8 semis, bought 10:00 ET, sold at close, every day, 5 bps/side'}
    res['daily'] = [{'date': d, 'pnl': round(daily[d], 2), **meta[d], 'benchmark_pnl': round(bper.get(d, 0), 2)} for d in days]
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    json.dump(res, open(OUT_JSON, 'w'), indent=1)
    with open(OUT_CSV, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(trades[0].keys())); w.writeheader(); w.writerows(trades)
    a = res['all']
    print(f"MEASURED {days[0]}..{days[-1]} ({len(days)} days), 5 bps/side, $15k, fixed $3,750/trade")
    print(f"P&L ${a['total_pnl']:,.2f} ({a['return_on_15k_pct']}%) | trades {a['trades']} | win {a['win_rate_pct']}% | PF {a['profit_factor']} | maxDD ${a['max_drawdown']:,.2f}")
    print(f"halves: H1 ${res['first_half']['total_pnl']:,.2f}  H2 ${res['second_half']['total_pnl']:,.2f}")
    print(f"costs: {res['cost_sensitivity']}")
    print(f"mean daily 95% CI {a['mean_daily_pnl_95ci']}  P(>0)={a['p_mean_daily_pnl_gt_0']}")
    print(f"benchmark all-8 10am->close: ${bt:,.2f}")
    print('by symbol', res['by_symbol']); print('by exit', res['by_final_exit']); print('by month', res['by_month'])


if __name__ == '__main__':
    main()
