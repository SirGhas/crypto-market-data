"""Frozen Alpha 2.1.2 BTC forward observation; no trading or score changes."""
from collections import Counter
import datetime as dt
from decimal import Decimal
import hashlib
import json
import time
from urllib.parse import urlencode
from urllib.request import urlopen

from engine.alpha_body_levels_v212 import extract, parse
from engine.alpha_belts_v178 import observe_zone
from engine.alpha_importance_v179 import score_level

STEP = 14400
HORIZON = 12
WARMUP = 90
START = int(dt.datetime(2026, 12, 16, tzinfo=dt.timezone.utc).timestamp())
END = int(dt.datetime(2027, 2, 10, tzinfo=dt.timezone.utc).timestamp())
THRESHOLD = 54
SIDES = ('support', 'resistance')
ENDPOINT = 'https://www.okx.com/api/v5/market/history-candles'


def require_complete(now):
    if now < END + 60:
        raise ValueError('PROSPECTIVE_WINDOW_NOT_COMPLETE')


def read_page(url):
    with urlopen(url, timeout=20) as reply:
        if reply.geturl() != url:
            raise ValueError('UNEXPECTED_OKX_REDIRECT')
        return json.load(reply)


def fetch(now, transport=read_page):
    require_complete(now)
    after = END * 1000
    needed = (START - WARMUP * STEP) * 1000
    raw = {}
    pages = []
    for _ in range(10):
        q = urlencode({'instId': 'BTC-USDT', 'bar': '4H', 'limit': '100', 'after': str(after)})
        url = ENDPOINT + '?' + q
        response = transport(url)
        rows = response.get('data')
        if response.get('code') != '0' or not isinstance(rows, list) or not rows:
            raise ValueError('INVALID_OR_EMPTY_OKX_PAGE')
        pages.append({'url': url, 'response': response})
        older = min(int(row[0]) for row in rows)
        if any(len(row) < 9 or int(row[0]) >= after for row in rows):
            raise ValueError('INVALID_OKX_PAGINATION')
        for row in rows:
            ts = int(row[0])
            if needed <= ts < END * 1000:
                if ts % (STEP * 1000) or row[8] != '1' or ts in raw:
                    raise ValueError('UNCONFIRMED_MISALIGNED_OR_DUPLICATED_BAR')
                raw[ts] = row
        after = older
        if after <= needed:
            break
    return parse(list(raw.values()), '4h', now), pages


def slot_records(past, future):
    snap = extract('4h', past)
    close = Decimal(snap['last_close'])
    out = {}
    for side in SIDES:
        valid = [z for z in snap['candidates'] if z['type'] == side]
        if not valid:
            out[side] = {'outcome': 'NO_CANDIDATE'}
            continue
        z = min(valid, key=lambda a: (abs(Decimal(a['body_level']) - close), Decimal(a['body_level'])))
        level = Decimal(z['body_level'])
        score = score_level('4h', z['body_pivot_count'], z['confirmed_approach_rejections'])
        out[side] = {'level': str(level), 'legacy_score': score,
                     'band': '54_or_higher' if score >= THRESHOLD else 'below_54',
                     'outcome': observe_zone(side, level, level, future)}
    return out


def evaluate(bars, now):
    require_complete(now)
    stamps = list(range(START - WARMUP * STEP, END, STEP))
    if [b[0] for b in bars] != stamps:
        raise ValueError('INCOMPLETE_OR_NONCONTIGUOUS_FIXED_HISTORY')
    records = [{'epoch': bars[i][0], 'block': (i - WARMUP) // (4 * HORIZON) + 1,
                'sides': slot_records(bars[i-WARMUP:i], bars[i:i+HORIZON])}
               for i in range(WARMUP, len(bars), HORIZON)]
    def summarize(rows):
        totals = {}
        for side in SIDES:
            levels = [x['sides'][side] for x in rows]
            totals[side] = {'all_windows': dict(Counter(x['outcome'] for x in levels)),
                            'by_score_band': {band: dict(Counter(x['outcome'] for x in levels if x.get('band') == band))
                                              for band in ('54_or_higher', 'below_54')}}
        return totals
    return {'version': 'alpha-v212-prospective-btc-v1', 'research_only': True,
            'signals_enabled': False, 'trading_enabled': False,
            'start_epoch': START, 'end_exclusive_epoch': END, 'windows': len(records),
            'summary': summarize(records), 'blocks': {block: summarize([r for r in records if r['block'] == block])
                    for block in sorted({r['block'] for r in records})},
            'records': records, 'limitations': ['ONE_ASSET_AND_ONE_VENUE', 'PRICE_LEVELS_CAN_RECUR_ACROSS_WINDOWS',
                'COUNTS_NOT_PROBABILITY_OR_SIGNIFICANCE', 'NO_RETURNS_OR_EXECUTION']}


def main():
    now = int(time.time())
    bars, pages = fetch(now)
    result = evaluate(bars, now)
    payload = json.dumps(pages, sort_keys=True, separators=(',', ':')).encode()
    result['input_sha256'] = hashlib.sha256(payload).hexdigest()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
