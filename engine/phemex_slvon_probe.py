"""Read-only Phemex SLVON spot market probe; fail closed on uncertain metadata."""
import argparse
import datetime as dt
import json
import math
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
import urllib.parse
import urllib.request

BASE = "https://api.phemex.com"
RESOLUTIONS = {"15m": 900, "1h": 3600, "4h": 14400}
CANDIDATES = ("sSLVONUSDT", "SLVONUSDT")


def get_json(path, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "crypto-market-research-read-only/1"})
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def find_spot_product(payload):
    data = payload.get("data", payload)
    products = data.get("products", []) if isinstance(data, dict) else []
    matches = [p for p in products if isinstance(p, dict)
               and p.get("symbol") in CANDIDATES
               and str(p.get("type", "")).lower() == "spot"]
    if len(matches) != 1:
        raise ValueError("SLVON_SPOT_PRODUCT_NOT_UNAMBIGUOUS")
    product = matches[0]
    if (product.get("baseCurrency"), product.get("quoteCurrency")) != ("SLVON", "USDT"):
        raise ValueError("SLVON_SPOT_CURRENCY_MISMATCH")
    if str(product.get("status")).lower() != "listed":
        raise ValueError("SLVON_SPOT_PRODUCT_NOT_ACTIVE")
    return product


def validate_rows(rows, resolution, now):
    if not isinstance(rows, list):
        raise ValueError("INVALID_KLINE_ROWS")
    clean = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 9:
            raise ValueError("MALFORMED_KLINE_ROW")
        timestamp, interval = int(row[0]), int(row[1])
        if interval != resolution or timestamp % resolution:
            raise ValueError("KLINE_ALIGNMENT_MISMATCH")
        # Phemex values are exchange-scaled; no unverified price/volume scaling.
        o, h, l, c, v = (float(row[i]) for i in (3, 4, 5, 6, 7))
        if not all(map(math.isfinite, (o, h, l, c, v))):
            raise ValueError("NONFINITE_KLINE")
        if not (0 < l <= min(o, c) <= max(o, c) <= h and v >= 0):
            raise ValueError("INVALID_KLINE_OHLCV")
        if timestamp + resolution <= now - 2:
            if timestamp in clean and clean[timestamp] != row:
                raise ValueError("CONFLICTING_DUPLICATE_KLINE")
            clean[timestamp] = row
    times = sorted(clean)
    if len(times) < 233:
        raise ValueError("INSUFFICIENT_CLOSED_KLINES")
    recent = times[-233:]
    if any(b - a != resolution for a, b in zip(recent, recent[1:])):
        raise ValueError("KLINE_HISTORY_GAP")
    if now - (recent[-1] + resolution) > resolution + 180:
        raise ValueError("STALE_CLOSED_KLINE")
    if recent[-1] + resolution > now:
        raise ValueError("FUTURE_CLOSED_KLINE")
    volumes = [Decimal(str(clean[t][7])) for t in recent]
    total_volume = sum(volumes)
    largest_volume = max(volumes)
    concentration = (largest_volume / total_volume) if total_volume > 0 else None
    ordered_volumes = sorted(volumes)
    median_volume = ordered_volumes[len(ordered_volumes) // 2]
    latest_volume = volumes[-1]
    # Dimensionless comparisons are valid even before exchange volume scale is verified.
    latest_to_median = (latest_volume / median_volume) if median_volume > 0 else None
    top_ten_share = (sum(ordered_volumes[-10:]) / total_volume) if total_volume > 0 else None
    return {"closed_candles": len(times),
            "last_closed_at_tehran": dt.datetime.fromtimestamp(recent[-1] + resolution, ZoneInfo("Asia/Tehran")).isoformat(),
            "raw_volume_last_233_total": str(total_volume),
            "raw_volume_last_233_max_candle": str(largest_volume),
            "raw_volume_max_candle_share": str(concentration) if concentration is not None else None,
            "raw_volume_top_10_share": str(top_ten_share) if top_ten_share is not None else None,
            "raw_volume_median_candle": str(median_volume),
            "raw_volume_latest_to_median_ratio": str(latest_to_median) if latest_to_median is not None else None,
            "raw_volume_units": "UNVERIFIED_EXCHANGE_SCALED",
            "notional_volume_usdt": None,
            "raw_volume_concentration_flag": concentration is not None and concentration > Decimal("0.25"),
            "raw_volume_last_233_zero_candles": sum(v == 0 for v in volumes),
            "last_closed_at_utc": dt.datetime.fromtimestamp(recent[-1] + resolution, dt.timezone.utc).isoformat(),
            "nonzero_volume_last_233": sum(float(clean[t][7]) > 0 for t in recent),
            "raw_price_fields_are_exchange_scaled": True}


def normalize_price(raw, product):
    scale = product.get("priceScale")
    if type(scale) is not int or not 0 <= scale <= 18:
        raise ValueError("INVALID_PHEMEX_PRICE_SCALE")
    try:
        value = Decimal(str(raw)) / (Decimal(10) ** scale)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("INVALID_SCALED_PRICE") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("INVALID_SCALED_PRICE")
    return str(value)


def verify_cross_frame_closes(frames):
    """Check equal closing boundaries; never treat skipped comparisons as passes."""
    comparisons = []
    for short, long in (("15m", "1h"), ("1h", "4h")):
        a, b = frames[short], frames[long]
        if a["last_closed_at_utc"] != b["last_closed_at_utc"]:
            comparisons.append({"pair": [short, long], "status": "NOT_COMPARABLE_DIFFERENT_CLOSE_TIME"})
            continue
        if Decimal(a["latest_normalized_close_usdt"]) != Decimal(b["latest_normalized_close_usdt"]):
            raise ValueError("CROSS_FRAME_CLOSE_MISMATCH")
        comparisons.append({"pair": [short, long], "status": "MATCHED"})
    return {"status": "VERIFIED" if all(item["status"] == "MATCHED" for item in comparisons)
            else "PARTIALLY_VERIFIED" if any(item["status"] == "MATCHED" for item in comparisons)
            else "NOT_COMPARABLE",
            "comparisons": comparisons}


def audit_volume_aggregation(histories, now):
    """Compare raw volume sums at common closed boundaries without assuming units."""
    checks = []
    for short, long in (("15m", "1h"), ("1h", "4h")):
        s, l = RESOLUTIONS[short], RESOLUTIONS[long]
        fine = {int(r[0]): r for r in histories[short] if int(r[0]) + s <= now - 2}
        coarse = {int(r[0]): r for r in histories[long] if int(r[0]) + l <= now - 2}
        matched = mismatched = 0
        for t, row in coarse.items():
            slots = list(range(t, t + l, s))
            if not all(k in fine for k in slots):
                continue
            total = sum(Decimal(str(fine[k][7])) for k in slots)
            if total == Decimal(str(row[7])):
                matched += 1
            else:
                mismatched += 1
        checks.append({"pair": [short, long], "matched": matched, "mismatched": mismatched,
                       "status": "MISMATCH" if mismatched else "MATCHED" if matched else "NO_OVERLAP"})
    return checks


def volume_reference_evidence(product, histories):
    """Retain candidate scale evidence without inferring units from priceScale."""
    return {"status": "UNVERIFIED" if "qtyScale" not in product else "METADATA_PRESENT_UNVERIFIED",
            "qty_scale": product.get("qtyScale"), "value_scale": product.get("valueScale"),
            "sample_raw_volume_and_turnover": {frame: [row[7:9] for row in rows[-5:]]
                                               for frame, rows in histories.items()},
            "reference_asset": "SLV", "reference_parity_status": "NO_INDEPENDENT_TIMESTAMPED_QUOTE",
            "notional_approved": False}


def probe(now=None):
    if now is None:
        now = int(dt.datetime.now(dt.timezone.utc).timestamp())
    result = {"asset": "SLVON", "venue": "Phemex Spot",
              "research_only": True, "data_enabled": False,
              "analysis_enabled": False, "signals_enabled": False,
              "trading_enabled": False, "trade_authorized": False,
              "status": "BLOCKED", "frames": {}}
    try:
        product = find_spot_product(get_json("/public/products"))
        result["exchange_symbol"] = product["symbol"]
        result["product_scale_metadata"] = {
            key: product[key] for key in (
                "priceScale", "valueScale", "qtyScale", "pricePrecision",
                "baseCurrency", "quoteCurrency", "type", "status"
            ) if key in product
        }
        histories = {}
        for frame, resolution in RESOLUTIONS.items():
            payload = get_json("/exchange/public/md/v2/kline",
                               {"symbol": product["symbol"], "resolution": resolution, "limit": 500})
            if payload.get("code") != 0:
                raise ValueError("PHEMEX_KLINE_API_ERROR")
            rows = payload.get("data", {}).get("rows")
            result["frames"][frame] = validate_rows(rows, resolution, now)
            histories[frame] = rows
            closed = {int(r[0]): r for r in rows if int(r[0]) + resolution <= now - 2}
            result["frames"][frame]["price_candles"] = [dict(t=t, **{k: normalize_price(closed[t][i], product) for k,i in (("o",3),("h",4),("l",5),("c",6))}) for t in sorted(closed)[-233:]]
            latest = max((r for r in rows if int(r[0]) + resolution <= now - 2), key=lambda r: int(r[0]))
            result["frames"][frame]["latest_normalized_close_usdt"] = normalize_price(latest[6], product)
            result["frames"][frame]["normalized_price_ohlc_usdt"] = {
                name: normalize_price(latest[index], product)
                for name, index in (("open", 3), ("high", 4), ("low", 5), ("close", 6))
            }
            result["frames"][frame]["volume_scale_verified"] = False
            result["frames"][frame]["notional_volume_usdt_verified"] = False
            result["frames"][frame]["latest_raw_scaled_ohlcv"] = {
                "timestamp": latest[0], "open": latest[3], "high": latest[4],
                "low": latest[5], "close": latest[6], "volume": latest[7]
            }
        result["volume_reference_evidence"] = volume_reference_evidence(product, histories)
        result["raw_volume_aggregation_audit"] = audit_volume_aggregation(histories, now)
        result["cross_frame_close_validation"] = verify_cross_frame_closes(result["frames"])
        result["status"] = "PRICE_SCALE_VERIFIED_VOLUME_SCALE_AND_REFERENCE_PARITY_PENDING"
        result["tehran_timezone"] = "Asia/Tehran"
        result["liquidity_approved"] = False
        result["reference_parity_approved"] = False
    except Exception as exc:
        result["reason"] = str(exc)[:180]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="artifacts/slvon_phemex_probe.json")
    args = parser.parse_args()
    result = probe()
    from pathlib import Path
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
    if result["status"] == "BLOCKED":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
