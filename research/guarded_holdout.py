"""Offline v5.3/v5.4.8 diagnostic. No production writes, keys, or orders."""
import argparse
from bisect import bisect_right
from collections import Counter
import datetime as dt
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dual_screen_v53 as screen
import liquidity_guard_v546 as liq
import unified_guard_v548 as guard

START = int(dt.datetime(2026, 11, 22, tzinfo=dt.timezone.utc).timestamp())
END = int(dt.datetime(2026, 12, 7, tzinfo=dt.timezone.utc).timestamp())
STEP = 14400
COSTS = {'gross': (0, 0), 'base_10b_fee_5b_slip': (10, 5), 'high_10b_fee_15b_slip': (10, 15)}
BAR_NAMES = {'15m': '15m', '1h': '1H', '4h': '4H'}


def utc(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()


class Feed:
    def __init__(self, candles, seconds):
        self.by_open = {x['t']: x for x in candles}
        self.ts = sorted(self.by_open)
        self.seconds = seconds

    def frame(self, now):
        end = bisect_right(self.ts, now - self.seconds)
        ts = self.ts[max(0, end - 250):end]
        if (len(ts) < 234 or any(b - a != self.seconds for a, b in zip(ts[-234:], ts[-233:]))
                or not 0 <= now - ts[-1] - self.seconds <= self.seconds + 180):
            return {'status': 'unavailable'}
        return {'status': 'available', 'source': 'OKX Spot',
                'last_closed_at_utc': utc(ts[-1] + self.seconds),
                'candles': [self.by_open[t] for t in ts]}

    def open(self, t):
        return self.by_open.get(t, {}).get('o')


def load_feed(path, inst, tf):
    seconds = screen.FRAMES[tf]
    if not path.is_file():
        return Feed([], seconds), {'error': 'missing archive'}
    raw = gzip.decompress(path.read_bytes())
    doc = json.loads(raw)
    if doc['pair'] != inst or doc['bar'] != BAR_NAMES[tf]:
        raise ValueError(f'wrong feed in {path.name}')
    candles = {}
    for page in doc['pages']:
        url = urlparse(page['url'])
        params = parse_qs(url.query, keep_blank_values=True)
        if ((url.scheme, url.netloc, url.path) != ('https', 'www.okx.com', '/api/v5/market/history-candles')
                or params.get('instId') != [inst] or params.get('bar') != [BAR_NAMES[tf]]
                or page['response'].get('code') != '0'):
            raise ValueError(f'wrong source or unsuccessful OKX response in {path.name}')
        for a in page['response']['data']:
            if a[8] != '1':
                continue
            ms = int(a[0])
            t = ms // 1000
            o, h, low, c, v = map(float, a[1:6])
            if (ms % (1000 * seconds) != 0 or not all(math.isfinite(x) for x in (o,h,low,c,v))
                    or not (0 < low <= min(o,c) <= max(o,c) <= h and v >= 0)):
                raise ValueError(f'invalid candle in {path.name} at {t}')
            candle = dict(t=t, o=o, h=h, l=low, c=c, v=v)
            if candles.setdefault(t, candle) != candle:
                raise ValueError(f'conflicting candles in {path.name} at {t}')
    feed = Feed(candles.values(), seconds)
    # Digest the decompressed bytes, independent of gzip header metadata.
    return feed, {'sha256': hashlib.sha256(raw).hexdigest(),
                  'closed_candles': len(feed.ts), 'first_open': utc(feed.ts[0]) if feed.ts else None,
                  'last_open': utc(feed.ts[-1]) if feed.ts else None, 'error': doc['error']}


def evaluate(feeds, boundary):
    now = boundary + 60
    market = {'pairs': {}}
    for (inst, tf), feed in feeds.items():
        market['pairs'].setdefault(inst.replace('-', ''), {'frames': {}})['frames'][tf] = feed.frame(now)
    dual = {'evaluations': [screen.evaluate(coin, market, None, now) for coin in screen.COINS]}
    liquidity = liq.apply_guard(market, dual, {}, {}, {}, now)
    # No point-in-time cross-exchange parity evidence was collected.
    gate = guard.evaluate(market, dual, liquidity, {}, now)
    return dual['evaluations'], gate['coins']


def select(evaluations, gates):
    eligible = [e for e in evaluations if gates[e['coin']]['positive_publication_gate'] == 'PASS']
    return min(eligible, key=lambda e: (e['tier'] != 'tier_1_priority_watch', -e['score'],
                 -e['risk_reward_validated_levels'], e['coin']), default=None)


def outcome(price_feed, t):
    entry = price_feed.open(t + 900)
    exit_ = price_feed.open(t + STEP + 900)
    return (entry, exit_) if entry and exit_ else None


def after_cost(prices, fee_bp, slip_bp):
    entry, exit_ = prices
    fee, slip = fee_bp / 10000, slip_bp / 10000
    return (exit_ * (1 - slip) * (1 - fee)) / (entry * (1 + slip) * (1 + fee)) - 1


def aggregate(rows, cost):
    total = {'strategy': [], 'equal_weight_all': [], 'equal_weight_same_slots': []}
    for row in rows:
        selected = row['selected']
        selected_price = row['outcomes'].get(selected)
        base = [after_cost(p, *cost) for p in row['outcomes'].values() if p]
        matched = sum(base) / len(base) if base else None
        total['strategy'].append(after_cost(selected_price, *cost) if selected_price else (None if selected else 0))
        total['equal_weight_all'].append(matched)
        if selected:
            total['equal_weight_same_slots'].append(matched)
    results = {}
    for key, series in total.items():
        known = [r for r in series if r is not None]
        results[key] = {'observed_slots': len(known), 'missing_slots': len(series) - len(known),
                        'compounded_return': math.prod(1 + r for r in known) - 1 if known and len(known) == len(series) else None,
                        'mean_observed_slot_return': sum(known) / len(known) if known else None}
    return results


def run(root):
    feeds, manifest = {}, {}
    streams = [(c+'-USDT', tf) for c in screen.COINS for tf in screen.FRAMES]
    streams += [('BTC-USDT', '4h')] + [(c+'-BTC', '4h') for c in screen.COINS]
    for inst, tf in streams:
        name = f'{inst}__{BAR_NAMES[tf]}.json.gz'
        feeds[inst, tf], manifest[name] = load_feed(root / name, inst, tf)
    rows, counts = [], {c: Counter() for c in screen.COINS}
    for t in range(START, END, STEP):
        assessments, gates = evaluate(feeds, t)
        candidate = select(assessments, gates)
        prices = {}
        for e in assessments:
            coin = e['coin']
            gate_entry = gates[coin]
            counts[coin][e['tier']] += 1
            counts[coin]['qualifies_gate'] += gate_entry['positive_publication_gate'] == 'PASS'
            counts[coin].update(gate_entry['reason_codes'])
            if e['score'] is not None:
                counts[coin]['scored'] += 1
                counts[coin]['verified_btc_cross'] += e['relative_strength_btc'] is not None
                prices[coin] = outcome(feeds[coin+'-USDT', '15m'], t)
                counts[coin]['missing_outcome'] += prices[coin] is None
        if candidate:
            counts[candidate['coin']]['selected'] += 1
        rows.append({'boundary_utc': utc(t), 'selected': candidate['coin'] if candidate else None,
                     'selected_score': candidate['score'] if candidate else None,
                     'selected_tier': candidate['tier'] if candidate else None,
                     'gate_pass_count': sum(g['positive_publication_gate'] == 'PASS' for g in gates.values()),
                     'outcomes': prices})
    return {'mode':'OKX-only guard-eligibility pilot; not event or live replay',
            'start': utc(START), 'end_exclusive': utc(END), 'slots': len(rows),
            'active_slots': sum(row['selected'] is not None for row in rows),
            'cash_return': 0, 'coverage': {c: dict(n) for c,n in counts.items()},
            'costs_bp_per_side': COSTS, 'returns': {k: aggregate(rows, v) for k,v in COSTS.items()},
            'archive_manifest': manifest, 'rows': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.archive), indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
