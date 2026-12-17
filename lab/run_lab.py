#!/usr/bin/env python3
"""Orchestrator: one tick of the promotion ladder. Deterministic, idempotent, safe to re-run.

  idea -> backtest -> skeptic -> awaiting_exam (HUMAN GATE) ... or -> rejected

For every pre-registration in lab/prereg/ that is not finished, it runs the tester (all four
windows), then the skeptic, records the trial in lab/ledger.json (every attempt counts toward
the deflated-Sharpe bar) and moves the idea. It never places orders and has no broker access.

Run:   python3 lab/run_lab.py            # one tick
       python3 lab/run_lab.py --status   # ladder + ledger summary
"""
import datetime as dt, glob, json, os, statistics, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H   # noqa: E402
import skeptic as SK  # noqa: E402

PREREG = os.path.join(HERE, 'prereg')
LEDGER = os.path.join(HERE, 'ledger.json')
STATE = os.path.join(HERE, 'state.json')
TERMINAL = {'awaiting_exam', 'rejected', 'paper', 'live'}


def load(p, default):
    return json.load(open(p)) if os.path.exists(p) else default


def commit_of(path):
    """The git commit that first added this pre-registration: proof the rules came before results."""
    out = subprocess.run(['git', 'log', '--diff-filter=A', '--format=%h %cI', '--', path],
                         cwd=HERE, capture_output=True, text=True).stdout.strip().splitlines()
    return out[-1] if out else None


def tick():
    state = load(STATE, {})
    ledger = load(LEDGER, {'trials': []})
    preregs = [json.load(open(p)) | {'_path': p} for p in sorted(glob.glob(os.path.join(PREREG, '*.json')))]
    todo = [p for p in preregs if state.get(p['id'], {}).get('state', 'idea') not in TERMINAL]
    if not todo:
        print('nothing to do'); return
    # tester: all windows for every idea in this batch
    results = {}
    for p in todo:
        if not commit_of(p['_path']):
            print(f"skip {p['id']}: pre-registration not committed to git yet"); continue
        results[p['id']] = {w: H.run(p, w) for w in H.WINDOWS}
        state[p['id']] = {'state': 'skeptic', 'updated': dt.datetime.utcnow().isoformat(timespec='seconds') + 'Z'}
    # the deflated-Sharpe bar uses EVERY trial ever counted, this batch included
    n_trials = len(ledger['trials']) + len(results)
    hist_daily_sr = [r['history']['sharpe'] / (252 ** 0.5) for r in results.values()] + \
                    [t['results']['history']['sharpe'] / (252 ** 0.5) for t in ledger['trials']]
    sr_spread = statistics.pstdev(hist_daily_sr) if len(hist_daily_sr) > 1 else 0.02
    for p in todo:
        if p['id'] not in results:
            continue
        verdict = SK.review(p, results[p['id']], n_trials, sr_spread)
        new = 'awaiting_exam' if verdict['passed'] else 'rejected'
        state[p['id']] = {'state': new, 'skeptic': verdict['score'],
                          'updated': dt.datetime.utcnow().isoformat(timespec='seconds') + 'Z'}
        ledger['trials'].append({'id': p['id'], 'setup': p['setup'], 'prereg_commit': commit_of(p['_path']),
                                 'ran_at': state[p['id']]['updated'], 'results': results[p['id']],
                                 'skeptic': verdict, 'outcome': new})
        print(f"{p['id']:28} {verdict['score']}  -> {new}")
    json.dump(state, open(STATE, 'w'), indent=1)
    json.dump(ledger, open(LEDGER, 'w'), indent=1)


def status():
    state = load(STATE, {}); ledger = load(LEDGER, {'trials': []})
    print(f"{len(ledger['trials'])} trials counted\n")
    print(f"{'idea':28} {'state':14} {'skeptic':7} {'rising':>8} {'choppy':>8} {'falling':>8} {'2008-25':>8}")
    for t in sorted(ledger['trials'], key=lambda t: (t['outcome'] != 'awaiting_exam', t['id'])):
        r = t['results']
        print(f"{t['id']:28} {state[t['id']]['state']:14} {t['skeptic']['score']:7} "
              f"{r['rising']['return_pct']:+7.1f}% {r['choppy']['return_pct']:+7.1f}% {r['falling']['return_pct']:+7.1f}% {r['history']['return_pct']:+7.0f}%")


if __name__ == '__main__':
    status() if '--status' in sys.argv else tick()
