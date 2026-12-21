"""Reproduce the v214 audit using the two immutable baseline inputs."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from dual_screen_v53 import build_report
from engine.alpha_cluster_audit_v214 import audit

BASE_COMMIT = "e548e1da7d8cfe6efc6c4cdb2f28254bfa0eb113"
FEATURE_SHA = "c376f2d31ce354fb4bc930ed68c458fb1cb9d121aa6a3d045d240f96e78bd9e3"
MARKET_SHA = "e4b62a06b1e2865454e1ae33ba1bf2f6a0dc1dc0c44851ce4a1f439cddd875d2"
# All ten original v53 evaluations on the pinned market input at its creation time.
EVALUATIONS_SHA = "4115bd824856cd249124671f0af2c54a4e0e39b3a8f8f905bb9ecb4a14515b22"


def load_pinned(path, sha):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError(f"BASELINE_INPUT_MISMATCH:{path.name}")
    return json.loads(raw)


def replay(feature_path, market_path):
    result = audit(load_pinned(feature_path, FEATURE_SHA))
    market = load_pinned(market_path, MARKET_SHA)
    now = datetime.fromisoformat(market["generated_at_utc"])
    screen = build_report(market, now)
    raw = json.dumps(screen["evaluations"], sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if hashlib.sha256(raw).hexdigest() != EVALUATIONS_SHA:
        raise ValueError("BASELINE_EVALUATIONS_CHANGED")
    silver = screen["price_only_assets"]["SLVONUSDT"]
    if silver["status"] != "available":
        raise ValueError(f"ARCHIVED_SILVER_PRICE_BLOCKED:{silver['reason']}")
    return {**result, "source_run_id": 50750065185, "baseline_commit": BASE_COMMIT,
            "feature_sha256": FEATURE_SHA, "market_sha256": MARKET_SHA,
            "evaluation_sha256": EVALUATIONS_SHA, "verified_evaluations": len(screen["evaluations"]),
            "silver": silver, "snapshot_at_tehran": now.astimezone(ZoneInfo("Asia/Tehran")).isoformat(),
            "audit_at_tehran": datetime.now(ZoneInfo("Asia/Tehran")).isoformat()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("features", type=Path)
    parser.add_argument("market", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.features, args.market), indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
