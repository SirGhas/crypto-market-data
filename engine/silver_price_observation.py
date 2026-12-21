"""Consume closed SLVON spot prices in the research report, outside rankings."""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from engine.phemex_slvon_probe import RESOLUTIONS
from engine.price_history import has_history


def _frame_prices(frame, step, now):
    candles = frame["candles"]
    if not has_history(candles, step, 233):
        raise ValueError("INSUFFICIENT_CONTIGUOUS_PRICE_HISTORY")
    closed_at = candles[-1]["t"] + step
    stamp = datetime.fromisoformat(frame["last_closed_at_tehran"])
    if stamp.utcoffset() is None or stamp.timestamp() != closed_at:
        raise ValueError("PRICE_TIME_MISMATCH")
    if not 0 <= now - closed_at <= step + 180:
        raise ValueError("STALE_OR_FUTURE_PRICE")
    prices = {}
    for c in candles[-233:]:
        if set(c) != {"t", "o", "h", "l", "c"}:
            raise ValueError("UNEXPECTED_PRICE_FIELDS")
        values = tuple(Decimal(str(c[k])) for k in ("o", "h", "l", "c"))
        if not all(v.is_finite() and v > 0 for v in values):
            raise ValueError("INVALID_PRICE")
        o, h, low, close = values
        if not low <= min(o, close) <= max(o, close) <= h:
            raise ValueError("INVALID_OHLC")
        prices[c["t"]] = values
    return prices


def _compare(fine, coarse, step, long_step):
    matched = mismatched = 0
    for t, expected in coarse.items():
        slots = range(t, t + long_step, step)
        if all(slot in fine for slot in slots):
            rows = [fine[slot] for slot in slots]
            actual = (rows[0][0], max(r[1] for r in rows),
                      min(r[2] for r in rows), rows[-1][3])
            if actual == expected:
                matched += 1
            else:
                mismatched += 1
    return {"matched": matched, "mismatched": mismatched,
            "without_full_overlap": len(coarse) - matched - mismatched}


def observe(market, now):
    report = {"status": "blocked", "price_only": True, "analysis_enabled": False,
              "volume_enabled": False, "reference_parity_enabled": False,
              "signals_enabled": False, "trading_enabled": False, "trade_authorized": False}
    try:
        feed = market["price_only_assets"]["SLVONUSDT"]
        if (feed["status"], feed["symbol"], feed["source"]) != ("available", "SLVONUSDT", "Phemex Spot"):
            raise ValueError("MISSING_VERIFIED_PRICE_FEED")
        if feed["price_only"] is not True or any(feed[k] is not False for k in
                ("volume_enabled", "reference_parity_enabled", "signals_enabled", "trading_enabled")):
            raise ValueError("INVALID_PRICE_ONLY_CONTRACT")
        frames = feed["frames"]
        series = {tf: _frame_prices(frames[tf], step, now) for tf, step in RESOLUTIONS.items()}
        checks = {f"{a}/{b}": _compare(series[a], series[b], RESOLUTIONS[a], RESOLUTIONS[b])
                  for a, b in (("15m", "1h"), ("1h", "4h"))}
        report["cross_frame_ohlc"] = checks
        if any(c["mismatched"] or not c["matched"] for c in checks.values()):
            raise ValueError("HISTORICAL_OHLC_UNVERIFIED")
        report.update(status="available", source=feed["source"], frames={
            tf: {"last_close_usdt": str(series[tf][max(series[tf])][3]),
                 "last_closed_at_tehran": frames[tf]["last_closed_at_tehran"]}
            for tf in series})
    except (KeyError, TypeError, ValueError, OverflowError, InvalidOperation) as exc:
        report["reason"] = str(exc)
    return report
