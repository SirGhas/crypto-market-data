from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo
from decimal import Decimal

from dual_screen_v53 import build_report, fresh
from engine.alpha_sma_v04 import sma_audit
from engine.phemex_slvon_probe import RESOLUTIONS, find_spot_product
from engine.silver_price_observation import observe
from multisource_collector import collect_silver_price_only, validate


class PriceHistoryTests(unittest.TestCase):
    def test_boundaries_and_preceding_gap(self):
        step = 14400
        now = 240 * step + 3
        all_rows = [dict(t=i*step, o=1, h=1, l=1, c=1, v=1) for i in range(240)]
        for size in (232, 233, 234):
            tail = all_rows[-size:]
            if size < 233:
                with self.assertRaises(ValueError):
                    validate(tail, "4h", now)
            else:
                self.assertEqual(len(validate(tail, "4h", now)), size)
            self.assertEqual(fresh({"status": "available", "candles": tail}, step, now), size >= 234)
            prices = {r["t"]: {"close": Decimal(1)} for r in tail}
            self.assertEqual(sma_audit(prices, "4h", now)["status"] == "SMA_CLOSE_VALIDATED", size >= 234)
        self.assertEqual(validate([all_rows[0]] + all_rows[-233:], "4h", now), all_rows[-233:])

    def test_conflict_and_nonfinite_data(self):
        rows = [dict(t=i*900, o=1, h=1, l=1, c=1, v=1) for i in range(233)]
        self.assertEqual(validate(rows + [rows[-1]], "15m", 233*900+3), rows)
        for changes in ({"v": 2}, {"v": float("inf")}, {"h": float("nan")}):
            with self.assertRaises(ValueError):
                validate(rows + [dict(rows[-1], **changes)], "15m", 233*900+3)


class SilverReportTests(unittest.TestCase):
    def setUp(self):
        self.end = 234 * 14400
        stamp = datetime.fromtimestamp(self.end, ZoneInfo("Asia/Tehran")).isoformat()
        frames = {tf: {"price_candles": [
            {"t": t, "o": "10", "h": "12", "l": "9", "c": "11"}
            for t in range(self.end-233*step, self.end, step)], "last_closed_at_tehran": stamp}
                  for tf, step in RESOLUTIONS.items()}
        probe = {"status": "PRICE_SCALE_VERIFIED_VOLUME_SCALE_AND_REFERENCE_PARITY_PENDING", "frames": frames}
        with patch("engine.phemex_slvon_probe.probe", return_value=probe):
            self.feed = collect_silver_price_only()
        self.market = {"price_only_assets": {"SLVONUSDT": self.feed}}

    def test_price_path_and_disabled_capabilities(self):
        result = observe(self.market, self.end+3)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["frames"]["4h"]["last_close_usdt"], "11")
        self.assertFalse(any(result[k] for k in ("volume_enabled", "analysis_enabled", "trading_enabled",
                                                 "signals_enabled", "reference_parity_enabled", "trade_authorized")))

    def test_historical_extreme_mismatch_blocks(self):
        self.feed["frames"]["1h"]["candles"][-10]["h"] = "13"
        report = observe(self.market, self.end+3)
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["cross_frame_ohlc"]["15m/1h"]["mismatched"], 1)
        self.assertNotIn("frames", report)

    def test_stale_missing_and_extra_volume_block(self):
        self.assertEqual(observe({}, self.end)["status"], "blocked")
        self.assertEqual(observe(self.market, self.end+14400)["status"], "blocked")
        self.feed["frames"]["15m"]["candles"][-1]["v"] = 0
        self.assertEqual(observe(self.market, self.end+3)["status"], "blocked")

    def test_exact_product_and_active_status(self):
        product = dict(symbol="sSLVONUSDT", type="Spot", status="Listed", baseCurrency="SLVON", quoteCurrency="USDT")
        def select(p):
            return find_spot_product({"data": {"products": [p]}})
        self.assertEqual(select(product), product)
        for changes in ({"quoteCurrency": "USD"}, {"baseCurrency": "SLV"}, {"status": None}):
            with self.assertRaises(ValueError):
                select(dict(product, **changes))


    def test_public_payload_through_collector_and_report(self):
        product = dict(symbol="sSLVONUSDT", type="Spot", status="Listed", baseCurrency="SLVON",
                       quoteCurrency="USDT", priceScale=2)
        def response(path, params=None):
            if path == "/public/products":
                return {"data": {"products": [product]}}
            step = params["resolution"]
            rows = [[t, step, 0, 1000, 1200, 900, 1100, 1, 0]
                    for t in range(self.end-233*step, self.end, step)]
            return {"code": 0, "data": {"rows": rows}}
        from engine.phemex_slvon_probe import probe
        with patch("engine.phemex_slvon_probe.get_json", side_effect=response):
            with patch("engine.phemex_slvon_probe.probe", side_effect=lambda: probe(self.end+3)):
                feed = collect_silver_price_only()
        stamp = datetime.fromtimestamp(self.end+3, timezone.utc)
        market = {"generated_at_utc": stamp.isoformat(), "pairs": {}, "price_only_assets": {"SLVONUSDT": feed}}
        out = build_report(market, stamp)
        silver = out["price_only_assets"]["SLVONUSDT"]
        self.assertEqual(silver["status"], "available")
        self.assertEqual(silver["frames"]["1h"]["last_close_usdt"], "11")
        self.assertTrue(all(x["coin"] != "SLVON" for x in out["evaluations"]))
        market.pop("price_only_assets")
        missing = build_report(market, stamp)
        self.assertEqual(missing["price_only_assets"]["SLVONUSDT"]["status"], "blocked")
        self.assertEqual(out["evaluations"], missing["evaluations"])
