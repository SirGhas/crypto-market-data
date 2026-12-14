from decimal import Decimal as D
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

from research import alpha_v212_prospective as p


class ProspectiveTest(unittest.TestCase):
    def bars(self):
        rows = []
        for i, t in enumerate(range(p.START-p.WARMUP*p.STEP, p.END, p.STEP)):
            n = D(96 + (0, 3, 5, 2, 1, 0, -2, -4, -1)[i % 9])
            rows.append((t, n, n+1, n-1, n, D(10)))
        return rows

    def test_refuses_early_and_refuses_gap(self):
        reader = Mock()
        with self.assertRaisesRegex(ValueError, 'NOT_COMPLETE'):
            p.fetch(p.END, reader)
        reader.assert_not_called()
        rows = self.bars()
        with self.assertRaisesRegex(ValueError, 'FIXED_HISTORY'):
            p.evaluate(rows[:-2]+rows[-1:], p.END+60)

    def test_paged_archive_and_real_engine_smoke(self):
        rows = self.bars()
        def service(url):
            q = parse_qs(urlparse(url).query)
            self.assertEqual(q['instId'], ['BTC-USDT'])
            self.assertEqual(q['bar'], ['4H'])
            cursor = int(q['after'][0])
            return {'code': '0', 'data': [
                [str(t*1000), str(o), str(h), str(l), str(c), str(v), '0', '0', '1']
                for t,o,h,l,c,v in [b for b in rows if b[0]*1000 < cursor][-100:][::-1]]}
        bars, pages = p.fetch(p.END+60, service)
        self.assertGreater(len(pages), 1)
        self.assertEqual(bars, rows)
        report = p.evaluate(bars, p.END+60)
        self.assertEqual(report['windows'], 28)
        self.assertEqual(len(report['blocks']), 7)
        self.assertTrue(any(x['sides']['support']['outcome'] != 'NO_CANDIDATE' for x in report['records']))
        self.assertTrue(any(x['sides']['resistance']['outcome'] != 'NO_CANDIDATE' for x in report['records']))
        for side in p.SIDES:
            self.assertEqual(sum(report['summary'][side]['all_windows'].values()), 28)
        self.assertFalse(report['signals_enabled'])
        self.assertFalse(report['trading_enabled'])

    def test_only_completed_past_is_available_to_engine(self):
        rows = self.bars()
        clock = iter(range(p.START, p.END, p.HORIZON*p.STEP))
        def one_slot(past, future):
            t = next(clock)
            self.assertEqual(past[-1][0]+p.STEP, t)
            self.assertEqual(future[0][0], t)
            self.assertEqual(future[-1][0]+p.STEP, t+p.HORIZON*p.STEP)
            return {side: {'outcome': 'NO_CANDIDATE'} for side in p.SIDES}
        with patch.object(p, 'slot_records', side_effect=one_slot):
            p.evaluate(rows, p.END+60)

    def test_unconfirmed_api_row_rejected(self):
        t = p.END - p.STEP
        bad = {'code': '0', 'data': [[str(t*1000),'1','1','1','1','0','0','0','0']]}
        with self.assertRaisesRegex(ValueError, 'UNCONFIRMED'):
            p.fetch(p.END+60, lambda _: bad)
