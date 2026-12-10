"""Reproduce the 2026-11-17 published screen and guard, not predictions or events."""
import datetime as dt
import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import dual_screen_v53 as screen
import liquidity_guard_v546 as liquidity_guard
import unified_guard_v548 as guard

ARCHIVE_COMMIT = "0a026598c2a9c22787ef8348070f53e11b06ea76"
DATA = Path(__file__).resolve().parents[1] / "data"
SHA256 = {
    "multisource_market": "4b8cdac9886c4ec925e80417bf386b02ef99214c07488c2cb67dfa36f6cf3ed8",
    "dual_screen_v53": "792b3733db2839f8cf47c50615af5d4012db571040f05fe5a77837b0f27bfc3c",
    "liquidity_guard_v546": "bc9c4305499e59226a5cf8fa424daef6e36269767fc0cbb0dc1e2561cb18f290",
    "price_parity_guard_v547": "1410fd219e5c49ee3c5b90d1d81b7851d882b96b36c0d75d35c86eafc3fbb30a",
    "unified_guard_v548": "8740e63f0ab59d971640f3c74641a331df005da414ce8eb8a3f448387c4c5603",
    "events_v52": "61c6ffb423c41c8cfbe99b32802cc79fae312e2eca23d7cad0fef5c19bba5529",
}


def archived_time(report):
    return dt.datetime.fromisoformat(report["generated_at_utc"])


def run_at(module, root, stamp):
    class ArchivedClock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return stamp.astimezone(tz) if tz else stamp.replace(tzinfo=None)

    clock = SimpleNamespace(datetime=ArchivedClock, timezone=dt.timezone)
    with patch.object(module, "ROOT", root), patch.object(module, "dt", clock), redirect_stdout(io.StringIO()):
        module.main()


class ArchivedMarketReplay(unittest.TestCase):
    def test_published_screen_and_publication_guard_match_pinned_snapshot(self):
        archive = Path(os.environ.get("MARKET_V55_ARCHIVE_DIR", DATA))
        raw, expected = {}, {}
        for name, fingerprint in SHA256.items():
            path = archive / (name + ".json")
            self.assertTrue(path.is_file(), f"Missing {path}; recover data from {ARCHIVE_COMMIT}")
            raw[name] = path.read_bytes()
            self.assertEqual(hashlib.sha256(raw[name]).hexdigest(), fingerprint,
                             f"{name} does not match the frozen archive at {ARCHIVE_COMMIT}")
            expected[name] = json.loads(raw[name])
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for name in ("multisource_market", "price_parity_guard_v547", "events_v52"):
                (root / (name + ".json")).write_bytes(raw[name])

            expected_screen = expected["dual_screen_v53"]
            screen_path = root / "dual_screen_v53.json"
            run_at(screen, root, archived_time(expected_screen))
            reconstructed = json.loads(screen_path.read_text(encoding="utf-8"))

            # The stored event file is already post-liquidity. Reproduce the
            # screening downgrade but do not claim to regenerate or re-filter events.
            expected_liquidity = expected["liquidity_guard_v546"]
            liquidity_at = archived_time(expected_liquidity)
            liquidity = liquidity_guard.apply_guard(
                expected["multisource_market"], reconstructed, {}, {}, {}, liquidity_at.timestamp()
            )
            computed_fields = {key: value for key, value in expected_liquidity.items()
                               if key not in {"generated_at_utc", "schema_version", "mode"}}
            self.assertEqual(liquidity, computed_fields)
            self.assertEqual(len(reconstructed["evaluations"]), 10)
            for actual, archived in zip(reconstructed["evaluations"], expected_screen["evaluations"]):
                with self.subTest(asset=archived["coin"]):
                    self.assertEqual(actual, archived)
            self.assertEqual(reconstructed, expected_screen)
            screen_path.write_text(json.dumps(reconstructed), encoding="utf-8")
            (root / "liquidity_guard_v546.json").write_bytes(raw["liquidity_guard_v546"])

            # The real CLI builds bands, publication filtering and summary
            # using archived parity evidence and the archived event input.
            expected_guard = expected["unified_guard_v548"]
            run_at(guard, root, archived_time(expected_guard))
            result = json.loads((root / "unified_guard_v548.json").read_text(encoding="utf-8"))
            self.assertEqual(result, expected_guard)
            self.assertEqual(result["eligible_positive_events"], [])
