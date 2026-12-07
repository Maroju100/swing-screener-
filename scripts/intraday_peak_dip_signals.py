#!/usr/bin/env python3
"""Can volume / VWAP / RSI / tick-flow tell an intraday top or bottom is in? (asked 2026-12-07)

PAPER RESEARCH ONLY - never places orders.

Prompted by SNDK on 2026-12-07: it rose to a high around 9:25-9:40 AM CT, then fell
~4% to a low around 10:40 AM CT. The question is whether parameters on the dashboard
(volume, VWAP stretch, RSI, buying/selling flow) can flag such a peak or dip early
enough to sell high / buy low, and how big the move after the signal is.

EVERYTHING BELOW WAS FIXED BEFORE THE FIRST RUN (committed first) and is not tuned.

Data: data/semis_5min_2026-09-10_2026-12-04.json (Robinhood 5-minute bars), the 8
semis, trading days 2026-09-11 .. 2026-12-04 (09-10 is indicator warm-up).

Per 5-minute bar k (decided at the bar's CLOSE; the move is measured from the NEXT
bar's OPEN, so nothing uses a price that was not yet known):
  VWAP, sigma  : volume-weighted mean and std of typical price since the open
  z            : (close - VWAP) / sigma
  RSI          : RSI(14) on 5-minute closes, carried across days
  volume ratio : bar volume / mean volume of the previous 6 bars
  flow         : running buy-minus-sell volume since the open (tick rule)
  HOD / LOD    : session high / low up to the previous bar
Only bars from 10:00 ET (after the first 30 minutes) to 15:00 ET are scored, and only
if the full 60-minute window after them exists.

PEAK signals (expect the price to FALL next):
  P1 STRETCH     z >= +2
  P2 RSI_HIGH    RSI >= 70
  P3 WEAK_HIGH   new session high on volume < 0.8x the previous 6 bars' average
  P4 FAILED_HIGH (today's SNDK pattern) high within 0.6% of HOD but not above it,
                 last 3 bars' volume < the 3 before, red bar (close < open), z >= 1
  P5 FLOW_TURN   flow below its level 3 bars ago, close within 0.5% of HOD, above VWAP
DIP signals (expect the price to RISE next) - mirror images:
  D1 z <= -2 ; D2 RSI <= 30 ; D3 new session low on fading volume ;
  D4 FAILED_LOW (low within 0.6% of LOD but not below, fading volume, green bar, z <= -1) ;
  D5 flow above its level 3 bars ago, close within 0.5% of LOD, below VWAP
A repeat of the same signal on the same stock within 30 minutes is not counted again.

Scored per signal: forward return over the next 30 and 60 minutes (bps), compared
with the average forward return of ALL scored bars (the baseline); share of signals
followed by a move the right way; the average further fall (peaks) / rise (dips) seen
within 60 minutes; both halves of the period separately; and SNDK alone.

Trading test (also fixed in advance): buy at the next open on any DIP signal, sell at
the next open after any PEAK signal, else after 60 minutes, else at the close. One
position per stock, $3,750 per trade, 5 bps per side. Reported for the whole period
and each half.

Reproduce: python3 scripts/intraday_peak_dip_signals.py
Output:    data/research/intraday_peak_dip_signals.json
"""
import json, math, os, statistics
from collections import defaultdict
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data', 'semis_5min_2026-09-10_2026-12-04.json')
OUT = os.path.join(ROOT, 'data', 'research', 'intraday_peak_dip_signals.json')
SEMIS = ["AMD", "MU", "WDC", "SNDK", "TSM", "INTC", "LRCX", "STX"]
FIRST_DAY = '2026-09-11'
FIRST_IDX, LAST_IDX = 6, 66          # 10:00 ET .. 15:00 ET decision bars
H30, H60 = 6, 12
COST = 5 / 10000
NOTIONAL = 3750.0
SIGS = ['P1_STRETCH', 'P2_RSI_HIGH', 'P3_WEAK_HIGH', 'P4_FAILED_HIGH', 'P5_FLOW_TURN',
        'D1_STRETCH', 'D2_RSI_LOW', 'D3_WEAK_LOW', 'D4_FAILED_LOW', 'D5_FLOW_TURN']


def load():
    raw = json.load(open(DATA))['bars']
    return {s: [dict(ts=r[0], o=r[1], h=r[2], l=r[3], c=r[4], v=r[5]) for r in raw[s]] for s in SEMIS}


def prep(bars):
    closes = [b['c'] for b in bars]
    rsi = [None] * len(bars); ag = al = None
    for i in range(1, len(bars)):
        d = closes[i] - closes[i - 1]; g, l = max(d, 0), max(-d, 0)
        if i <= 14:
            ag = (ag or 0) + g / 14; al = (al or 0) + l / 14
        else:
            ag = (ag * 13 + g) / 14; al = (al * 13 + l) / 14
        if i >= 14: rsi[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    days = defaultdict(list)
    for i, b in enumerate(bars):
        b['rsi'] = rsi[i]; days[b['ts'][:10]].append(i)
    for d, idx in days.items():
        pv = vv = pv2 = 0.0; net = 0.0; hod = lod = None
        for k, i in enumerate(idx):
            b = bars[i]; tp = (b['h'] + b['l'] + b['c']) / 3
            pv += tp * b['v']; vv += b['v']; pv2 += tp * tp * b['v']
            vw = pv / vv if vv else b['c']
            var = max(pv2 / vv - vw * vw, 0) if vv else 0
            b['vwap'] = vw; b['sig'] = math.sqrt(var); b['z'] = (b['c'] - vw) / b['sig'] if b['sig'] > 0 else 0
            ref = b['o'] if k == 0 else bars[idx[k - 1]]['c']
            net += b['v'] if b['c'] > ref else (-b['v'] if b['c'] < ref else 0)
            b['net'] = net; b['k'] = k
            b['hod_prev'] = hod; b['lod_prev'] = lod
            hod = b['h'] if hod is None else max(hod, b['h']); lod = b['l'] if lod is None else min(lod, b['l'])
    return days


def signals_at(bars, idx, k):
    b = bars[idx[k]]
    prev6 = [bars[idx[j]]['v'] for j in range(k - 6, k)]
    avg6 = sum(prev6) / 6 if prev6 else 0
    v3 = sum(bars[idx[j]]['v'] for j in range(k - 2, k + 1)); v3p = sum(bars[idx[j]]['v'] for j in range(k - 5, k - 2))
    hod, lod = b['hod_prev'], b['lod_prev']
    net3 = bars[idx[k - 3]]['net']
    out = set()
    if b['z'] >= 2: out.add('P1_STRETCH')
    if b['z'] <= -2: out.add('D1_STRETCH')
    if b['rsi'] is not None and b['rsi'] >= 70: out.add('P2_RSI_HIGH')
    if b['rsi'] is not None and b['rsi'] <= 30: out.add('D2_RSI_LOW')
    if b['h'] > hod and avg6 > 0 and b['v'] < 0.8 * avg6: out.add('P3_WEAK_HIGH')
    if b['l'] < lod and avg6 > 0 and b['v'] < 0.8 * avg6: out.add('D3_WEAK_LOW')
    if b['h'] <= hod and b['h'] >= hod * (1 - 0.006) and v3 < v3p and b['c'] < b['o'] and b['z'] >= 1: out.add('P4_FAILED_HIGH')
    if b['l'] >= lod and b['l'] <= lod * (1 + 0.006) and v3 < v3p and b['c'] > b['o'] and b['z'] <= -1: out.add('D4_FAILED_LOW')
    if b['net'] < net3 and b['c'] >= hod * (1 - 0.005) and b['c'] > b['vwap']: out.add('P5_FLOW_TURN')
    if b['net'] > net3 and b['c'] <= lod * (1 + 0.005) and b['c'] < b['vwap']: out.add('D5_FLOW_TURN')
    return out


def run():
    D = load()
    prepd = {s: prep(D[s]) for s in SEMIS}
    days_all = sorted(d for d in prepd['AMD'] if d >= FIRST_DAY)
    half = len(days_all) // 2
    h1 = set(days_all[:half])
    events = []; base = defaultdict(list)
    for s in SEMIS:
        bars = D[s]
        for d in days_all:
            idx = prepd[s].get(d)
            if not idx or len(idx) < 40: continue
            last_fire = {}
            for k in range(FIRST_IDX, min(LAST_IDX, len(idx) - H60 - 1) + 1):
                entry = bars[idx[k + 1]]['o']
                f30 = (bars[idx[k + H30]]['c'] / entry - 1) * 1e4
                f60 = (bars[idx[k + H60]]['c'] / entry - 1) * 1e4
                win = [bars[idx[j]] for j in range(k + 1, k + H60 + 1)]
                mae_dn = (min(x['l'] for x in win) / entry - 1) * 1e4   # biggest fall within 60m
                mfe_up = (max(x['h'] for x in win) / entry - 1) * 1e4   # biggest rise within 60m
                rec = dict(sym=s, day=d, k=k, f30=f30, f60=f60, dn=mae_dn, up=mfe_up, h1=d in h1)
                base['all'].append(rec)
                for sig in signals_at(bars, idx, k):
                    if sig in last_fire and k - last_fire[sig] < 6: continue
                    last_fire[sig] = k
                    events.append(dict(rec, sig=sig))
    def summ(rows, peak):
        if not rows: return None
        f30 = [r['f30'] for r in rows]; f60 = [r['f60'] for r in rows]
        right = [(r['f60'] < 0) if peak else (r['f60'] > 0) for r in rows]
        sd = statistics.pstdev(f60) if len(f60) > 1 else 0
        return dict(n=len(rows), fwd30_bps=round(statistics.mean(f30), 1), fwd60_bps=round(statistics.mean(f60), 1),
                    right_way_pct=round(100 * sum(right) / len(rows), 1),
                    t_stat_60=round(statistics.mean(f60) / (sd / math.sqrt(len(f60))), 2) if sd else None,
                    avg_max_fall_60_bps=round(statistics.mean(r['dn'] for r in rows), 1),
                    avg_max_rise_60_bps=round(statistics.mean(r['up'] for r in rows), 1))
    B = base['all']
    res = {'label': 'MEASURED (5-min bars, decisions at bar close, measured from next open)',
           'window': [days_all[0], days_all[-1]], 'days': len(days_all),
           'baseline': summ(B, True), 'baseline_h1': summ([r for r in B if r['h1']], True), 'baseline_h2': summ([r for r in B if not r['h1']], True),
           'signals': {}}
    b60 = statistics.mean(r['f60'] for r in B)
    for sig in SIGS:
        peak = sig.startswith('P')
        ev = [e for e in events if e['sig'] == sig]
        res['signals'][sig] = {'all': summ(ev, peak), 'h1': summ([e for e in ev if e['h1']], peak),
                               'h2': summ([e for e in ev if not e['h1']], peak),
                               'sndk': summ([e for e in ev if e['sym'] == 'SNDK'], peak)}
        a = res['signals'][sig]['all']
        if a: a['vs_baseline_60_bps'] = round(a['fwd60_bps'] - b60, 1)
    # trading test
    trades = []
    for s in SEMIS:
        bars = D[s]
        for d in days_all:
            idx = prepd[s].get(d)
            if not idx or len(idx) < 20: continue
            pos = None; n = len(idx)
            for k in range(FIRST_IDX, n - 1):
                sig = signals_at(bars, idx, k) if k <= n - 2 else set()
                if pos:
                    held = k - pos['k']
                    if any(x.startswith('P') for x in sig) or held >= H60 or k == n - 2:
                        px = bars[idx[k + 1]]['o'] * (1 - COST)
                        trades.append(dict(sym=s, day=d, pnl=NOTIONAL / pos['px'] * (px - pos['px']), h1=d in h1))
                        pos = None
                    continue
                if k <= LAST_IDX and any(x.startswith('D') for x in sig):
                    pos = dict(k=k, px=bars[idx[k + 1]]['o'] * (1 + COST))
    def tsum(t):
        p = [x['pnl'] for x in t]
        return dict(trades=len(p), pnl=round(sum(p), 2), win_pct=round(100 * sum(1 for x in p if x > 0) / len(p), 1) if p else None,
                    avg_trade=round(statistics.mean(p), 2) if p else None)
    res['trading_test'] = {'rule': 'buy next open on any DIP signal; sell next open on any PEAK signal, else after 60 min, else at the close; $3,750/trade; 5 bps/side',
                           'all': tsum(trades), 'h1': tsum([t for t in trades if t['h1']]), 'h2': tsum([t for t in trades if not t['h1']])}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(res, open(OUT, 'w'), indent=1)
    print(f"MEASURED {days_all[0]}..{days_all[-1]} ({len(days_all)} days), 8 semis, 5-min bars")
    print('baseline fwd60 %.1f bps over %d bars' % (b60, len(B)))
    print(f"{'signal':16}{'n':>6}{'fwd30':>8}{'fwd60':>8}{'vsBase':>8}{'right%':>8}{'t':>7}{'fall60':>8}{'rise60':>8} | {'H1 fwd60':>9}{'H2 fwd60':>9} | SNDK n,fwd60")
    for sig in SIGS:
        x = res['signals'][sig]; a = x['all']
        if not a: print(sig, 'no events'); continue
        print(f"{sig:16}{a['n']:>6}{a['fwd30_bps']:>8}{a['fwd60_bps']:>8}{a['vs_baseline_60_bps']:>8}{a['right_way_pct']:>8}{a['t_stat_60']:>7}{a['avg_max_fall_60_bps']:>8}{a['avg_max_rise_60_bps']:>8} | "
              f"{(x['h1'] or {}).get('fwd60_bps','-'):>9}{(x['h2'] or {}).get('fwd60_bps','-'):>9} | {(x['sndk'] or {}).get('n',0)},{(x['sndk'] or {}).get('fwd60_bps','-')}")
    print('trading test', res['trading_test'])


if __name__ == '__main__':
    run()
