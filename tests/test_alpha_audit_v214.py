import unittest
from copy import deepcopy
from decimal import Decimal as D
from statistics import median

from engine.alpha_body_levels_v212 import extract, parse
from engine.alpha_walkforward_v171 import history_4h
from engine.alpha_cluster_audit_v214 import audit
from engine.alpha_feature_separation_v213 import features
from engine.alpha_risk_v15 import atr14


class StructuralEvidenceTests(unittest.TestCase):
    def test_all_responses_wilder_and_confirmation(self):
        bars = []
        for i in range(90):
            o, c = (D(105), D(105)) if i == 3 else (D(101), D(100))
            high, low = max(o, c) + D(".1"), min(o, c) - 1
            if i >= 6 and (i-6) % 7 == 0:
                high = D(106)
            if i >= 7 and (i-7) % 7 == 0:
                low = D(98) - (i-7)//7
            bars.append((i*14400, o, high, low, c, D(1)))
        snap = extract("4h", bars)
        z, = snap["candidates"]
        atr = atr14([b[:5] for b in bars])
        self.assertAlmostEqual(D(snap["atr14_wilder_research"]), atr, places=7)
        all_responses = [(7 + D(i)) / atr for i in range(12)]
        self.assertEqual(z["confirmed_at_epoch"], 6 * 14400)
        self.assertEqual(z["confirmed_approach_rejections"], 12)
        self.assertEqual(len(z["events"]), 8)
        self.assertAlmostEqual(D(z["median_response_atr_all"]), median(all_responses), places=7)
        self.assertNotEqual(D(z["median_response_atr_all"]), median(D(e["response_atr"]) for e in z["events"]))
        self.assertEqual(features(z, bars, D(snap["tolerance"]))["touch_episodes"], 12)

    def test_chain_of_three_pivots_is_split(self):
        peaks = {10: D("105"), 20: D("105.2"), 30: D("105.4")}
        bars = [(i*14400, D(100), max(D(101), peaks.get(i, D(100))), D(99),
                 peaks.get(i, D(100)), D(1)) for i in range(90)]
        snap = extract("4h", bars)
        tol = D(snap["tolerance"])
        self.assertTrue(D(".2") <= tol < D(".4"))
        zones = [z for z in snap["candidates"] if z["type"] == "resistance"]
        self.assertEqual([z["body_pivot_count"] for z in zones], [2, 1])
        self.assertTrue(all(D(z["zone_high"])-D(z["zone_low"]) <= tol for z in zones))


class WindowAuditTests(unittest.TestCase):
    def setUp(self):
        e = {"partition": "holdout", "decision_epoch": 0, "side": "support", "legacy_score": 45,
             "structural_pivots": 1, "confirmed_rejections": 0, "outcome": "NO_TOUCH"}
        self.report = {"version": "alpha-2.1.3", "events": [e, dict(e)], "research_only": True,
                       "decision_windows": 1, "signals_enabled": False, "trading_enabled": False,
                       "trade_authorized": False, "backtest_completed": False}

    def test_many_levels_one_window_and_empty_side(self):
        s = audit(self.report)
        holdout = s["partitions"]["holdout"]["sides"]
        self.assertEqual(holdout["support"]["level_outcomes"]["NO_TOUCH"], 2)
        self.assertEqual(holdout["support"]["windows_with_each_outcome"]["NO_TOUCH"], 1)
        self.assertEqual(holdout["resistance"]["windows_with_side"], 0)
        self.assertEqual(s["structural_score_max_4h"], 59)
        self.assertIsNone(s["reversal_probability"])

    def test_inconsistent_evidence_rejected(self):
        for changes in ({"partition": "earlier"}, {"outcome": "OTHER"}, {"legacy_score": 60},
                        {"decision_epoch": 14400}):
            with self.subTest(changes=changes):
                report = deepcopy(self.report)
                report["events"][0].update(changes)
                with self.assertRaises(ValueError):
                    audit(report)


class ClosedHistoryTests(unittest.TestCase):
    def test_subsecond_misalignment(self):
        rows = [[str(i*14400000), "1", "2", "1", "2", "1", "", "", "1"] for i in range(60)]
        rows[-1][0] = str(int(rows[-1][0]) + 1)
        with self.assertRaisesRegex(ValueError, "INVALID_CLOSED_CANDLE_TIME"):
            parse(rows, "4h", 60*14400)

    def test_pagination_allows_exact_overlap_rejects_conflict(self):
        rows = [[str(i*14400000), "1", "2", "1", "2", "1", "", "", "1"] for i in range(60)]
        def collect(overlap):
            pages = iter([rows[30:][::-1], [overlap] + rows[:30][::-1]])
            return history_4h(2, transport=lambda _: {"code": "0", "data": next(pages)}, now=60*14400)
        self.assertEqual(len(collect(rows[30])), 60)
        changed = rows[30][:]
        changed[4] = "1"
        with self.assertRaisesRegex(ValueError, "CONFLICTING_HISTORY_OVERLAP"):
            collect(changed)
