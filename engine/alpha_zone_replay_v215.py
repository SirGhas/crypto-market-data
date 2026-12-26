"""Audit BTC 4h zone touches using only geometry visible before each candle."""
import argparse
import json
from decimal import Decimal

from engine.alpha_body_levels_v212 import extract
from engine.alpha_offline_replay_v207 import load_snapshot


def replay(bars):
    # Match the 90-bar extraction window used by the v213 feature study.
    if len(bars) < 91 or any(b[0] - a[0] != 14400 for a, b in zip(bars, bars[1:])):
        raise ValueError("INVALID_HISTORY")
    windows = []
    for stop in range(90, len(bars)):
        snapshot = extract("4h", bars[stop - 90:stop])
        candle = bars[stop]
        tolerance = Decimal(snapshot["tolerance"])
        zones = []
        for zone in snapshot["candidates"]:
            price = Decimal(zone["body_level"])
            zones.append({
                "side": zone["type"], "body_level": zone["body_level"],
                "zone_low": zone["zone_low"], "zone_high": zone["zone_high"],
                "confirmed_at_epoch": zone["confirmed_at_epoch"],
                "touched": candle[3] <= price + tolerance and candle[2] >= price - tolerance,
            })
        windows.append({"decision_epoch": candle[0], "observed_at_epoch": candle[0] + 14400,
                        "tolerance": str(tolerance), "zones": zones})
    return {"version": "alpha-2.1.5", "asset": "BTC", "timeframe": "4h",
            "research_only": True, "signals_enabled": False, "windows": windows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    bars, _ = load_snapshot(args.snapshot, args.sha256)
    print(json.dumps({**replay(bars), "snapshot_sha256": args.sha256}))
