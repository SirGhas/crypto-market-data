import unittest
from decimal import Decimal

from engine.alpha_zone_replay_v215 import replay


class ZoneReplayTests(unittest.TestCase):
    def test_future_candle_cannot_revise_geometry(self):
        bars = []
        for index in range(94):
            price = Decimal(100 + index % 7)
            bars.append((index * 14400, price, price + 1, price - 1, price, Decimal(1)))
        original = replay(bars)["windows"]
        self.assertEqual(original[:1], replay(bars[:91])["windows"])
        changed = list(bars)
        epoch, op, hi, lo, close, volume = changed[90]
        changed[90] = epoch, op, hi + 100, lo - 20, close, volume
        revised = replay(changed)["windows"][0]
        self.assertTrue(original[0]["zones"])
        self.assertNotEqual(original[0]["zones"], revised["zones"])
        for a, b in zip(original[0]["zones"], revised["zones"], strict=True):
            self.assertEqual({**a, "touched": b["touched"]}, b)
            self.assertLessEqual(a["confirmed_at_epoch"], epoch)
