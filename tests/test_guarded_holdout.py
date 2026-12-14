import gzip
import json
import unittest
from unittest.mock import Mock

from research import guarded_holdout as replay


class GuardedHoldoutTest(unittest.TestCase):
    def test_only_closed_data_can_enter_score_and_gap_fails_closed(self):
        candles = [{'t': i * 900} for i in range(237)]
        now = 235 * 900 + 60
        feed = replay.Feed(candles, 900)
        self.assertEqual(feed.frame(now)['candles'][-1]['t'], 234 * 900)
        gapped = replay.Feed([c for c in candles if c['t'] != 200 * 900], 900)
        self.assertEqual(gapped.frame(now), {'status': 'unavailable'})

    def test_gate_blocks_high_score_and_first_tier_breaks_ties(self):
        e = lambda coin, tier, score: {'coin': coin, 'tier': tier, 'score': score,
                                      'risk_reward_validated_levels': 3}
        assessments = [e('XRP', 'tier_1_priority_watch', 97), e('SOL', 'tier_2_conditional_watch', 80),
                       e('ETH', 'tier_1_priority_watch', 80)]
        gates = {c: {'positive_publication_gate': s} for c,s in [('XRP','BLOCK'),('SOL','PASS'),('ETH','PASS')]}
        self.assertEqual(replay.select(assessments, gates)['coin'], 'ETH')
        self.assertIsNone(replay.select(assessments, {}.fromkeys(gates, gates['XRP'])))

    def test_round_trip_cost_and_abstention(self):
        matches = [{'selected': 'ETH', 'outcomes': {'ETH': (100, 100)}},
                   {'selected': None, 'outcomes': {'ETH': (100, 120)}}]
        result = replay.aggregate(matches, (10, 5))
        self.assertAlmostEqual(result['strategy']['compounded_return'], -0.0029955052443807473)
        self.assertEqual(result['equal_weight_same_slots']['observed_slots'], 1)
        self.assertEqual(result['equal_weight_all']['observed_slots'], 2)
        matches[0]['outcomes']['ETH'] = None
        self.assertIsNone(replay.aggregate(matches, (10, 5))['strategy']['compounded_return'])

    def test_entry_is_delayed_and_does_not_use_decision_bar(self):
        feed = replay.Feed([{'t': 0, 'o': 999}, {'t': 900, 'o': 100}, {'t': 15300, 'o': 105}], 900)
        self.assertEqual(replay.outcome(feed, 0), (100, 105))

    def test_archive_pages_must_match_successful_okx_pair_and_timeframe(self):
        valid = 'https://www.okx.com/api/v5/market/history-candles?instId=ETH-USDT&bar=15m&after=900000&limit=300'
        path = Mock()
        path.name = 'ETH-USDT__15m.json.gz'
        path.is_file.return_value = True

        def load(url, response_code):
            doc = {'pair': 'ETH-USDT', 'bar': '15m', 'error': None, 'pages': [
                {'url': url, 'response': {'code': response_code, 'data': [
                    ['0', '100', '101', '99', '100', '10', '0', '0', '1']]}}]}
            path.read_bytes.return_value = gzip.compress(json.dumps(doc).encode())
            return replay.load_feed(path, 'ETH-USDT', '15m')[0]

        self.assertEqual(load(valid, '0').open(0), 100)
        bad_pages = [
            (valid.replace('ETH-USDT', 'BTC-USDT'), '0'),
            (valid.replace('bar=15m', 'bar=4H'), '0'),
            (valid.replace('www.okx.com', 'other.invalid'), '0'),
            (valid + '&instId=BTC-USDT', '0'),
            (valid, '51001'),
        ]
        for url, response_code in bad_pages:
            with self.subTest(url=url, response_code=response_code):
                with self.assertRaisesRegex(ValueError, 'wrong source or unsuccessful'):
                    load(url, response_code)
