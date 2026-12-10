"""Manifest must be reproducible and fail closed on report/guard divergence."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from engine_manifest import build_manifest, FILES, ROOT


class ManifestContract(unittest.TestCase):
    def test_snapshot_is_auditable(self):
        result = build_manifest()
        self.assertEqual(result["status"], "PASS", result["findings"])
        self.assertEqual(set(result["files"]), set(FILES))
        self.assertEqual(len(result["files"]["screen"]["sha256"]), 64)
        self.assertIn("not_trade_authorization", result["purpose"])

    def test_repeated_generation_is_identical(self):
        self.assertEqual(build_manifest(), build_manifest())

    def test_guard_score_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for relative in FILES.values():
                dest = base / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes((ROOT / relative).read_bytes())
            path = base / FILES["guard"]
            guard = json.loads(path.read_text())
            first = next(iter(guard["coins"]))
            guard["coins"][first]["score"] = -999
            path.write_text(json.dumps(guard))
            result = build_manifest(base)
            self.assertEqual(result["status"], "FAIL")
            self.assertIn("SCORE_GUARD_MISMATCH:" + first, result["findings"])

    def test_duplicate_asset_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for relative in FILES.values():
                dest = base / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes((ROOT / relative).read_bytes())
            path = base / FILES["screen"]
            payload = json.loads(path.read_text())
            payload["evaluations"].append(dict(payload["evaluations"][0]))
            path.write_text(json.dumps(payload))
            result = build_manifest(base)
            self.assertEqual(result["status"], "FAIL")
            self.assertIn("DUPLICATE_SCREEN_ASSET", result["findings"])

    def test_invalid_report_timestamp_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for relative in FILES.values():
                dest = base / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes((ROOT / relative).read_bytes())
            path = base / FILES["screen"]
            payload = json.loads(path.read_text())
            payload["generated_at_utc"] = "invalid"
            path.write_text(json.dumps(payload))
            self.assertIn("INVALID_TIMESTAMP:screen", build_manifest(base)["findings"])


    def copy_fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for relative in FILES.values():
            dest = base / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((ROOT / relative).read_bytes())
        return base

    def test_hash_and_validation_share_single_read(self):
        original_read = Path.read_bytes
        calls = []

        def capture(path):
            calls.append(path)
            return original_read(path)

        with patch.object(Path, "read_bytes", capture), patch.object(Path, "read_text", side_effect=AssertionError):
            result = build_manifest()
        self.assertEqual(calls, [ROOT / path for path in FILES.values()])
        for name, path in FILES.items():
            self.assertEqual(result["files"][name]["sha256"], hashlib.sha256((ROOT / path).read_bytes()).hexdigest())

    def test_corrupt_missing_and_nonobject_reports_fail_closed(self):
        base = self.copy_fixture()
        (base / FILES["screen"]).write_text('{"coin":1,"coin":2}')
        (base / FILES["guard"]).write_text('[]')
        (base / FILES["delivery"]).unlink()
        result = build_manifest(base)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue({"INVALID_REPORT_JSON:screen", "INVALID_REPORT_OBJECT:guard",
                         "REPORT_UNAVAILABLE:delivery"} <= set(result["findings"]))

    def test_wrong_schema_and_mode_are_rejected(self):
        base = self.copy_fixture()
        path = base / FILES["delivery"]
        report = json.loads(path.read_text())
        report.update(schema_version="future", mode="unknown")
        path.write_text(json.dumps(report))
        result = build_manifest(base)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue({"UNEXPECTED_REPORT_SCHEMA:delivery", "UNEXPECTED_REPORT_MODE:delivery"}
                        <= set(result["findings"]))

    def test_malformed_asset_records_do_not_raise(self):
        base = self.copy_fixture()
        screen = base / FILES["screen"]
        guard = base / FILES["guard"]
        payload = json.loads(screen.read_text())
        coin = payload["evaluations"][0]["coin"]
        payload["evaluations"].append({"coin": ["unhashable"]})
        screen.write_text(json.dumps(payload))
        guards = json.loads(guard.read_text())
        guards["coins"][coin] = 17
        guard.write_text(json.dumps(guards))
        result = build_manifest(base)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue({"INVALID_SCREEN_ASSET_ENTRY", "INVALID_GUARD_ASSET_ENTRY:" + coin}
                        <= set(result["findings"]))


if __name__ == "__main__":
    unittest.main()
