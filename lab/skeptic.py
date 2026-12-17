"""The skeptic: tries to break a backtest result. Pure code, fixed checks, fixed thresholds.

Each check returns {'pass': bool, 'detail': ...}. A setup goes forward only if ALL pass.
Thresholds come from the pre-registration's "pass" block, never from the result.
"""
import math, random, statistics
from statistics import NormalDist

import harness as H

N01 = NormalDist()
GAMMA = 0.5772156649


def check_regimes(results, rule):
    """Positive in at least `min_windows_positive` of the three 2026 markets, no window below the floor."""
    rs = [results[w]['return_pct'] for w in ('rising', 'choppy', 'falling')]
    pos = sum(r > 0 for r in rs)
    ok = pos >= rule['min_windows_positive'] and min(rs) >= rule['max_loss_in_any']
    return {'pass': ok, 'detail': f'{pos}/3 positive, worst {min(rs):+.2f}% (floor {rule["max_loss_in_any"]}%)'}


def check_double_costs(prereg):
    """Still makes money over the full 2026 span with costs doubled."""
    lo, hi = H.WINDOWS['rising'][0], H.WINDOWS['falling'][1]
    dates, rets = H.daily_returns(prereg['setup'], 2 * prereg.get('cost_bps', 5.0))
    s = H.window_stats(dates, rets, lo, hi)
    return {'pass': s['return_pct'] > 0, 'detail': f'Mar 13 - Dec 4 at {2 * prereg.get("cost_bps", 5.0):.0f} bps/side: {s["return_pct"]:+.2f}%'}


def check_history(results):
    """Out-of-sample: 2008-2025, data this project never tuned on. Must make money, Sharpe > 0.3."""
    h = results['history']
    return {'pass': h['return_pct'] > 0 and h['sharpe'] > 0.3,
            'detail': f'2008-2025: {h["return_pct"]:+.1f}%, Sharpe {h["sharpe"]}, worst drop {h["max_dd_pct"]}%'}


def check_bootstrap(prereg, n=2000, block=20, seed=7):
    """Block bootstrap of daily returns, Mar 13 2026 - Dec 4 2026: P(mean > 0) must be >= 0.95."""
    lo, hi = H.WINDOWS['rising'][0], H.WINDOWS['falling'][1]
    dates, rets = H.daily_returns(prereg['setup'], prereg.get('cost_bps', 5.0))
    r = [x for d, x in zip(dates, rets) if lo <= d <= hi]
    rng = random.Random(seed); wins = 0
    for _ in range(n):
        s = []
        while len(s) < len(r):
            i = rng.randrange(0, len(r) - block); s.extend(r[i:i + block])
        wins += statistics.mean(s[:len(r)]) > 0
    p = wins / n
    return {'pass': p >= 0.95, 'detail': f'P(mean daily return > 0) = {p:.3f}'}


def deflated_sharpe(prereg, n_trials, sr_spread):
    """Bailey & Lopez de Prado: probability the 2008-2025 Sharpe beats the best of n_trials noise runs."""
    lo, hi = H.WINDOWS['history']
    dates, rets = H.daily_returns(prereg['setup'], prereg.get('cost_bps', 5.0))
    r = [x for d, x in zip(dates, rets) if lo <= d <= hi]
    T = len(r); mu = statistics.mean(r); sd = statistics.pstdev(r)
    if sd == 0:
        return {'pass': False, 'detail': 'no variance'}
    sr = mu / sd
    g3 = sum(((x - mu) / sd) ** 3 for x in r) / T
    g4 = sum(((x - mu) / sd) ** 4 for x in r) / T
    n = max(n_trials, 2)
    sr0 = sr_spread * ((1 - GAMMA) * N01.inv_cdf(1 - 1 / n) + GAMMA * N01.inv_cdf(1 - 1 / (n * math.e)))
    denom = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    dsr = N01.cdf((sr - sr0) * math.sqrt(T - 1) / denom)
    return {'pass': dsr >= prereg['pass']['dsr_min'],
            'detail': f'DSR {dsr:.3f} (daily SR {sr:.4f} vs noise bar {sr0:.4f}, {n} trials counted)'}


def review(prereg, results, n_trials, sr_spread):
    rule = prereg['pass']
    checks = {
        'regimes': check_regimes(results, rule),
        'double_costs': check_double_costs(prereg),
        'history_2008_2025': check_history(results),
        'bootstrap_2026': check_bootstrap(prereg),
        'deflated_sharpe': deflated_sharpe(prereg, n_trials, sr_spread),
    }
    return {'passed': all(c['pass'] for c in checks.values()),
            'score': f"{sum(c['pass'] for c in checks.values())}/{len(checks)}", 'checks': checks}
