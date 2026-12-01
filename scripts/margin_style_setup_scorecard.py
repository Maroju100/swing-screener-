#!/usr/bin/env python3
"""Scorecard of every explored setup: last-3-months P&L (Sep 1 -> Nov 27, $15k), ranking, and the validation each has.
Inputs (all MEASURED by full engine replay, 5 bps/side): data/research/all_setups_2026-09-01_2026-11-27_daily.json
and compare_all_vs_live.json (5 start dates, 9 months, block bootstrap vs live). Setups that produced identical
results are merged into one row. Dedicated out-of-sample studies are attached by name where one exists.
Reproduce: python3 scripts/margin_style_setup_scorecard.py -> data/research/setup_scorecard.csv
"""
import csv, json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); R = os.path.join(ROOT, 'data', 'research')
c = json.load(open(os.path.join(R, 'compare_all_vs_live.json')))
s = json.load(open(os.path.join(R, 'all_setups_2026-09-01_2026-11-27_daily.json')))
srow = {(x['label'], x['base']): x for x in s['rows']}
OOS = {  # dedicated validation studies (committed), verdicts as recorded
    'NO-MARGIN combo (1+3+5)': '135_oos.json: NOT VALIDATED 0/6 (other stocks, sub-windows, bootstrap)',
    'PAIR 1+3': 'noreset_oos.json: 1/5, mostly ties', 'v2 before peak reset': 'noreset_oos.json: 1/5, mostly ties',
    'PAUSE_10': 'noreset_oos.json: 1/5', 'v2 live (-8/10)': 'noreset_oos.json: 1/5',
    'PAUSE_2': 'v2_pause.json: FAIL', 'PAUSE_3': 'v2_pause.json: FAIL (lost falling Jun-Sep 24.6% vs 48.5%)',
    'PAUSE_5': 'v2_pause.json: FAIL', 'PAUSE_7': 'v2_pause.json: FAIL', 'PAUSE_15': 'v2_pause.json: FAIL',
    'PAUSE_20': 'v2_pause.json: FAIL', 'RS (10d + peak reset)': 'v2_reset_verify: = live engine',
    'C Drawdown throttle: size x (1 + dd/15%)': 'reliability.json: did not qualify',
    'D Volatility sizing: buy x min(1, 3% / 20-day vol)': 'reliability.json: most stable, did not qualify',
    'Symbol cap 25% (was 50%)': 'winner_validation.json: coin flip (combo with no-reset 2/6)',
    'Intraday stop -1.0% (tighter)': 'research ranking + admissible re-run: CI straddles 0; standing directive keeps -1.51%',
    'Intraday stop -2.5% (looser)': 'research ranking: P=0.51 coin flip',
    'No intraday stop at all': 'research: loses money (-11.6%)',
    'Quality filter 3+ down days': 'research variants: harmful (+40.5% vs +155.4%)',
    'Best grid-search config (rejected)': 'grid walk-forward: 0-1 of 3 folds',
    'kill -10%/5d cb1': 'killswitch_long.json (5y, 4 universes): Q2 FAIL', 'kill -12%/5d noSMA cb1': 'killswitch_long.json: Q2 FAIL',
    'K2 fast kill-switch, no SMA-50 lock-out': 'killswitch_long.json: Q1 inconclusive',
    '1 Regime: trim 30% / hold 10d in rising market': 'rule_ideas.json: 0/5', '2a Equal split across qualifiers': 'rule_ideas.json: significantly worse',
    '2b Rank by yesterday\'s drop': 'rule_ideas.json: significantly worse', '3 Buy only once the bounce has started': 'rule_ideas.json: significantly worse',
    '4 Skip buys under $500': 'rule_ideas.json: 0/5 (later deployed in v2 by choice)',
    'CANDIDATE (both rule changes)': 'candidate_pdf.json: 2/5, regime bet', 'Full exit on new high only': 'candidate_pdf.json: regime bet',
    'Smaller tranches only': 'candidate_pdf.json: significantly worse',
}
rows = []
for r in c['rows']:
    x = srow.get((r['label'], r['base']))
    if x: rows.append((x, r))
L = srow[('v2 LIVE (current rules)', 'v2')]
rows.append((L, {'label': 'v2 LIVE (current rules)', 'base': 'v2', 'wins_windows': '-', 'wins_months': '-', 'p_better': None,
                 'ci': [None, None], 'full_dd': c['live']['full_dd'], 'ends': c['live']['ends'], 'qualifies': '-'}))
rows.sort(key=lambda t: -t[0]['end'])
merged = {}
for x, r in rows:
    k = (round(x['end'], 2), round(r['ends']['2026-03-13'], 2))
    merged.setdefault(k, []).append((x, r))
out = []
for rank, (k, grp) in enumerate(sorted(merged.items(), key=lambda kv: -kv[0][0]), 1):
    x, r = grp[0]
    labels = [g[1]['label'] + ' [' + g[1]['base'] + ']' for g in grp]
    val = '; '.join(sorted({OOS[g[1]['label']] for g in grp if g[1]['label'] in OOS}))
    out.append({'rank_3mo': rank, 'setups': ' | '.join(labels), 'end_3mo': round(x['end'], 2), 'pnl_3mo': round(x['end'] - 15000, 2),
                'ret_3mo_pct': round((x['end'] / 15000 - 1) * 100, 2), 'max_dd_3mo_pct': round(x['max_dd'], 2), 'trades_3mo': x['trades'],
                'end_full_mar13': round(r['ends']['2026-03-13'], 2), 'windows_beat_live_of5': r['wins_windows'], 'months_beat_live_of9': r['wins_months'],
                'bootstrap_p_better': None if r['p_better'] is None else round(r['p_better'], 3),
                'passes_replace_bar': r['qualifies'], 'dedicated_validation': val})
f = os.path.join(R, 'setup_scorecard.csv')
with open(f, 'w', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
print(len(out), 'rows ->', f)
print('qualifying:', [o['setups'] for o in out if o['passes_replace_bar'] is True])
print('live rank', [o['rank_3mo'] for o in out if 'v2 LIVE (current rules)' in o['setups']])
