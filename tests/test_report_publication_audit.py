import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from research import report_publication_audit as lab


class PublicationAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "data").mkdir()
        self.git("init", "--quiet")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")

    def git(self, *args, env=None):
        return subprocess.check_output(
            ("git", *args), cwd=self.root, env=env, text=True,
        ).strip()

    def commit(self, date, data):
        for path, obj in data.items():
            (self.root / path).write_text(json.dumps(obj))
        self.git("add", "data")
        env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        self.git("commit", "--quiet", "-m", "fixture", env=env)
        return self.git("rev-parse", "HEAD")

    def cli(self, ref):
        folder = Path(__file__).resolve().parents[1]
        return subprocess.run(
            (sys.executable, "-B", "-m", "research.report_publication_audit",
             "--head", ref, "--since", "2026-12-14T00:00:00Z",
             "--until", "2026-12-14T08:00:00Z"),
            cwd=self.root, env=dict(os.environ, PYTHONPATH=str(folder)),
            text=True, capture_output=True,
        )

    @staticmethod
    def snapshot(source, registered):
        return {
            lab.RAW: {"generated_at_utc": source},
            lab.SCREEN: {"generated_at_utc": registered, "source_generated_at_utc": source},
            lab.GUARD: {"generated_at_utc": registered},
            lab.HEALTH: {"generated_at_utc": registered},
        }

    def test_pinned_history_counts_raw_and_partial_separately_and_caps_freshness(self):
        self.commit("2026-12-14T00:06:00Z", self.snapshot(
            "2026-12-14T00:00:00Z", "2026-12-14T00:05:00Z"))
        self.commit("2026-12-14T00:16:00Z", {
            lab.RAW: {"generated_at_utc": "2026-12-14T00:15:00Z"}})
        self.commit("2026-12-14T00:21:00Z", {
            lab.HEALTH: {"generated_at_utc": "2026-12-14T00:20:00Z"}})
        self.commit("2026-12-14T02:06:00Z", self.snapshot(
            "2026-12-14T02:00:00Z", "2026-12-14T02:05:00Z"))
        sha = self.commit("2026-12-14T04:06:00Z", self.snapshot(
            "2026-12-14T04:00:00Z", "2026-12-14T04:05:00Z"))
        self.commit("2026-12-14T05:06:00Z", self.snapshot(
            "2026-12-14T05:00:00Z", "2026-12-14T05:05:00Z"))
        result = self.cli(sha)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["head"], sha)
        self.assertEqual(report["counts"], {"full": 3, "partial_reports": 1, "raw_only": 1})
        self.assertEqual(report["longest_full_gap_seconds"], 7200)
        self.assertEqual(report["linked_fresh_seconds_in_window"], (10 + 84 + 84) * 60)

    def test_invalid_source_and_no_raw_change_never_count_as_full(self):
        broken = self.snapshot("2026-12-14T02:02:00Z", "2026-12-14T02:04:00Z")
        broken[lab.SCREEN]["source_generated_at_utc"] = "2026-12-14T02:00:00Z"
        self.commit("2026-12-14T02:06:00Z", broken)
        fixed = self.snapshot("2026-12-14T02:02:00Z", "2026-12-14T02:10:00Z")
        sha = self.commit("2026-12-14T02:11:00Z", fixed)
        result = self.cli(sha)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"], {
            "incoherent_reports": 1, "reports_without_raw_change": 1,
        })


    def test_dashboard_skew_limit_matches_publication_audit(self):
        snapshot = self.snapshot("2026-12-14T02:00:00Z", "2026-12-14T02:05:00Z")
        snapshot[lab.HEALTH]["generated_at_utc"] = "2026-12-14T02:11:00Z"
        sha = self.commit("2026-12-14T02:12:00Z", snapshot)
        result = self.cli(sha)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["counts"], {"incoherent_reports": 1})

    def test_symbolic_ref_refused(self):
        result = self.cli("main")
        self.assertEqual(result.returncode, 2)
        self.assertIn("pinned", result.stderr)
