"""Summarize an existing v213 artifact. No exchange fetch or weight fitting."""
from collections import Counter, defaultdict

from engine.alpha_decision_clusters_v192 import OUTCOMES
from engine.alpha_importance_v179 import score_level

SIDES = ("support", "resistance")
PARTITIONS = ("earlier", "holdout")


def audit(report):
    if (report.get("version") != "alpha-2.1.3" or report.get("research_only") is not True
            or any(report.get(k) is not False for k in
                   ("signals_enabled", "trading_enabled", "trade_authorized", "backtest_completed"))):
        raise ValueError("INVALID_RESEARCH_ARTIFACT")
    clusters = defaultdict(list)
    partitions = {}
    for e in report["events"]:
        epoch, part, side = e["decision_epoch"], e["partition"], e["side"]
        if (type(epoch) is not int or epoch % 14400 or part not in PARTITIONS
                or side not in SIDES or e["outcome"] not in OUTCOMES
                or partitions.setdefault(epoch, part) != part):
            raise ValueError("INVALID_DECISION_EVENT")
        if e["legacy_score"] != score_level("4h", e["structural_pivots"], e["confirmed_rejections"]):
            raise ValueError("INCONSISTENT_STRUCTURAL_SCORE")
        clusters[epoch].append(e)
    epochs = sorted(clusters)
    if (len(epochs) != report["decision_windows"]
            or any(b - a < 12 * 14400 or PARTITIONS.index(partitions[b]) < PARTITIONS.index(partitions[a])
                   for a, b in zip(epochs, epochs[1:]))):
        raise ValueError("INVALID_CLUSTER_TIMELINE")
    result = {}
    for part in PARTITIONS:
        selected = [epoch for epoch in epochs if partitions[epoch] == part]
        sides = {}
        for side in SIDES:
            counts = Counter()
            windows = Counter()
            occupancy = 0
            for epoch in selected:
                outcomes = [e["outcome"] for e in clusters[epoch] if e["side"] == side]
                counts.update(outcomes)
                windows.update(set(outcomes))
                occupancy += bool(outcomes)
            sides[side] = {"level_observations": sum(counts.values()), "windows_with_side": occupancy,
                           "level_outcomes": {k: counts[k] for k in OUTCOMES},
                           "windows_with_each_outcome": {k: windows[k] for k in OUTCOMES}}
        result[part] = {"windows_with_any_candidate": len(selected), "sides": sides}
    return {"version": "alpha-2.1.4", "partitions": result, "research_only": True,
            "signals_enabled": False, "trading_enabled": False, "trade_authorized": False,
            "release_6_0_0_approved": False, "backtest_completed": False,
            "structural_score_max_4h": score_level("4h", 3, 2), "reversal_probability": None,
            "limitations_fa": ["فقط پنجره‌های دارای سطح در فایل مبنا موجودند.",
                               "چند سطح یا پیامد در یک پنجره ممکن است. شمارش پنجره‌ها جمع‌پذیر نیست.",
                               "سطح‌ها می‌توانند تکرار شوند. این داده‌ها شاهد مستقل یا برآورد احتمال نیستند."]}
