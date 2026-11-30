#!/usr/bin/env python3
"""Extend margin_live_{daily,hourly}_to_2026-11-16.json to 2026-11-27.
Committed bars stay authoritative; only bars strictly after 2026-11-16 are appended from the broker refetch
(data/raw/{daily_2026-06-01,hourly_2026-10-01}_2026-11-27.json, get_equity_historicals, split-adjusted, fetched 2026-11-30).
SNDK split 8:1 around 2026-11-20: the refetch is split-adjusted (overlap ratio 8.00 on every hourly 17:00 bar),
so every committed SNDK price is divided by 8 to keep one consistent series. Reproduce: python3 scripts/extend_to_2026_11_27.py
"""
import json, os, copy
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); D = os.path.join(ROOT, 'data')
SPLIT = {'SNDK': 8.0}; CUT = '2026-11-17'
def build(old, raw, out, label):
    o = json.load(open(os.path.join(D, old))); n = {r['symbol']: r['bars'] for r in json.load(open(os.path.join(D, 'raw', raw)))['data']['results']}
    added = 0
    for r in o['data']['results']:
        s = r['symbol']; f = SPLIT.get(s)
        if f:
            for b in r['bars']:
                for k in ('open_price', 'high_price', 'low_price', 'close_price'):
                    if k in b: b[k] = f'{float(b[k]) / f:.6f}'
        keys = set(r['bars'][0].keys())
        new = [{k: v for k, v in b.items() if k in keys} for b in n[s] if b['begins_at'][:10] >= CUT and not b.get('interpolated')]
        r['bars'] += new; added += len(new)
    o['_provenance']['extended_2026-11-27'] = {'source': f'data/raw/{raw}', 'appended_after': '2026-11-16', 'bars_appended': added, 'split_adjusted': SPLIT}
    json.dump(o, open(os.path.join(D, out), 'w'))
    print(label, 'appended', added)
build('margin_live_daily_to_2026-11-16.json', 'daily_2026-06-01_2026-11-27.json', 'margin_live_daily_to_2026-11-27.json', 'daily')
build('margin_live_hourly_to_2026-11-16.json', 'hourly_2026-10-01_2026-11-27.json', 'margin_live_hourly_to_2026-11-27.json', 'hourly')
