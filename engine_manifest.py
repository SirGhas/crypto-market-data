"""Generate an auditable, read-only manifest for the current engine reports.

No market data is fetched; timestamps are report timestamps, not execution time.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = {
    "screen": "data/dual_screen_v53.json",
    "guard": "data/unified_guard_v548.json",
    "delivery": "data/delivery_health_v550.json",
}


REPORT_CONTRACTS = {
    "screen": (53, "two_tier_research_only_no_orders_no_push_notifications"),
    "guard": ("5.4.8", "research_only_no_orders_no_push"),
    "delivery": ("5.5.0", "research_only_no_transport_no_orders"),
}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError(f"non-JSON constant: {value}")


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def build_manifest(root=ROOT):
    records, payloads, findings = {}, {}, []
    for name, relpath in FILES.items():
        try:
            raw = (root / relpath).read_bytes()
        except OSError:
            findings.append("REPORT_UNAVAILABLE:" + name)
            continue
        # The hash and all checks must describe the very same bytes.
        records[name] = {"path": relpath, "sha256": hashlib.sha256(raw).hexdigest()}
        try:
            payload = json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant)
        except (ValueError, RecursionError):
            findings.append("INVALID_REPORT_JSON:" + name)
            continue
        if not isinstance(payload, dict):
            findings.append("INVALID_REPORT_OBJECT:" + name)
            continue
        payloads[name] = payload
        records[name].update({key: payload.get(key) for key in ("schema_version", "generated_at_utc", "mode")})
        schema, mode = REPORT_CONTRACTS[name]
        if type(payload.get("schema_version")) is not type(schema) or payload["schema_version"] != schema:
            findings.append("UNEXPECTED_REPORT_SCHEMA:" + name)
        if payload.get("mode") != mode:
            findings.append("UNEXPECTED_REPORT_MODE:" + name)
    screen = payloads.get("screen", {})
    guard = payloads.get("guard", {})
    health = payloads.get("delivery", {})
    screen_at = timestamp(screen.get("generated_at_utc"))
    source_at = timestamp(screen.get("source_generated_at_utc"))
    guard_at = timestamp(guard.get("generated_at_utc"))
    delivery_at = timestamp(health.get("generated_at_utc"))
    for name, dt in [("screen", screen_at), ("source", source_at), ("guard", guard_at), ("delivery", delivery_at)]:
        if dt is None:
            findings.append("INVALID_TIMESTAMP:" + name)
    if screen_at and source_at and source_at > screen_at:
        findings.append("SOURCE_NEWER_THAN_REPORT")
    if screen_at and guard_at and abs((guard_at-screen_at).total_seconds()) > 300:
        findings.append("GUARD_REPORT_TIME_MISMATCH_GT_5M")
    if screen_at and delivery_at and abs((delivery_at-screen_at).total_seconds()) > 300:
        findings.append("DELIVERY_REPORT_TIME_MISMATCH_GT_5M")
    evaluations = screen.get("evaluations")
    coins = guard.get("coins")
    if not isinstance(evaluations, list) or not evaluations or not isinstance(coins, dict) or not coins:
        findings.append("MISSING_EVALUATIONS_OR_GUARD")
    else:
        entries = {}
        for entry in evaluations:
            coin = entry.get("coin") if isinstance(entry, dict) else None
            if not isinstance(coin, str) or not coin.strip():
                findings.append("INVALID_SCREEN_ASSET_ENTRY")
                continue
            if coin in entries:
                findings.append("DUPLICATE_SCREEN_ASSET")
                continue
            entries[coin] = entry
        if set(entries) != set(coins):
            findings.append("COIN_COVERAGE_MISMATCH")
        for coin, entry in entries.items():
            gate = coins.get(coin)
            if not isinstance(gate, dict) or not {"score", "original_tier"} <= gate.keys():
                findings.append("INVALID_GUARD_ASSET_ENTRY:" + coin)
                continue
            if not {"score", "tier"} <= entry.keys():
                findings.append("INVALID_SCREEN_ASSET_ENTRY:" + coin)
                continue
            if gate["score"] != entry["score"] or gate["original_tier"] != entry["tier"]:
                findings.append("SCORE_GUARD_MISMATCH:" + coin)
    return {
        "manifest_schema": 1,
        "purpose": "research_report_provenance_not_trade_authorization",
        "status": "PASS" if not findings else "FAIL",
        "findings": findings,
        "files": records,
        "screen_source_generated_at_utc": screen.get("source_generated_at_utc"),
        "asset_count": len(evaluations) if isinstance(evaluations, list) else None,
        "warning": "Frozen report files are not live prices. CI success does not imply fresh market data or profitable signals.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="dashboard/engine-manifest.json")
    args = parser.parse_args()
    result = build_manifest()
    target = ROOT / args.output
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "findings": result["findings"], "output": str(target)}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
