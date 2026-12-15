"""Read-only, timestamp-based publication audit of first-parent Git history."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import re
import subprocess

RAW = "data/multisource_market.json"
SCREEN = "data/dual_screen_v53.json"
GUARD = "data/unified_guard_v548.json"
HEALTH = "data/delivery_health_v550.json"
REPORTS = (SCREEN, GUARD, HEALTH)
PATHS = (RAW, *REPORTS)
LIMIT = timedelta(minutes=90)
REPORT_SKEW_LIMIT = timedelta(minutes=5)
# Git committer timestamps truncate to whole seconds.
COMMIT_CLOCK_TOLERANCE = timedelta(seconds=1)


def clock(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValueError("expected an ISO timestamp with UTC offset")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("expected an ISO timestamp with UTC offset")
    return parsed.astimezone(timezone.utc)


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8")


def classify(changed, published_at, read):
    if not changed.intersection(REPORTS):
        return ("raw_only" if RAW in changed else "unrelated"), None
    if not set(REPORTS).issubset(changed):
        return "partial_reports", None
    if RAW not in changed:
        return "reports_without_raw_change", None
    try:
        blobs = {path: read(path) for path in PATHS}
        stamps = {path: clock(blob["generated_at_utc"]) for path, blob in blobs.items()}
        source = clock(blobs[SCREEN]["source_generated_at_utc"])
        report_times = [stamps[path] for path in REPORTS]
        if (
            source != stamps[RAW]
            or source > min(report_times)
            or any(abs(t - stamps[SCREEN]) > REPORT_SKEW_LIMIT for t in report_times)
            or max(report_times) > published_at + COMMIT_CLOCK_TOLERANCE
        ):
            return "incoherent_reports", None
    except (ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        return "unreadable_reports", None
    return "full", source


def union_seconds(intervals):
    total = timedelta(0)
    end = None
    for start, stop in sorted(intervals):
        if stop <= start:
            continue
        if end is None or start >= end:
            total += stop - start
            end = stop
        elif stop > end:
            total += stop - end
            end = stop
    return total.total_seconds()


def audit(head, since, until):
    if not re.fullmatch(r"[a-f0-9]{40}", head):
        raise ValueError("pass a pinned 40-character commit SHA")
    if since >= until:
        raise ValueError("since must precede until")
    if git("rev-parse", "--is-shallow-repository").strip() != "false":
        raise ValueError("complete Git history required; a shallow clone can hide publications")
    rows = git(
        "log", "--first-parent", "--format=%H %cI", "--since-as-filter=" + since.isoformat(), head,
    )
    counts, records, deadlines, intervals = Counter(), [], [], []
    for row in reversed(rows.splitlines()):
        sha, stamp = row.split()
        timestamp = clock(stamp)
        if not since <= timestamp < until:
            continue
        changed = set(git(
            "diff-tree", "--root", "--first-parent", "-m", "--no-commit-id",
            "--name-only", "-r", sha, "--", *PATHS,
        ).splitlines())
        state, source = classify(changed, timestamp, lambda p: json.loads(git("show", sha + ":" + p)))
        counts[state] += 1
        if state != "unrelated":
            record = {"commit": sha, "commit_utc": timestamp.isoformat(), "state": state}
            if source is not None:
                record["source_utc"] = source.isoformat()
                record["fresh_until_utc"] = (source + LIMIT).isoformat()
            records.append(record)
            # Every report/input edit supersedes the earlier snapshot. An
            # incoherent or raw-only edit cannot certify a new linked snapshot.
            deadlines.append((timestamp, source))
    # Reject ambiguous Git clocks rather than inventing event order.
    if any(a > b for (a, _), (b, _) in zip(deadlines, deadlines[1:])):
        raise ValueError("snapshot commit timestamps move backwards")
    full = []
    for i, (start, source) in enumerate(deadlines):
        if source is None:
            continue
        full.append(start)
        next_change = deadlines[i + 1][0] if i + 1 < len(deadlines) else until
        intervals.append((start, min(next_change, source + LIMIT, until)))
    gaps = [(b - a).total_seconds() for a, b in zip(full, full[1:])]
    return {
        "head": head, "since_utc": since.isoformat(), "until_utc": until.isoformat(),
        "counts": dict(counts), "longest_full_gap_seconds": max(gaps, default=None),
        "latest_full_commit_utc": full[-1].isoformat() if full else None,
        "linked_fresh_seconds_in_window": union_seconds(intervals),
        "window_seconds": (until - since).total_seconds(), "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", required=True, help="pinned Git commit SHA (local, complete history)")
    parser.add_argument("--since", required=True, help="inclusive timestamp with offset")
    parser.add_argument("--until", required=True, help="exclusive timestamp with offset")
    args = parser.parse_args()
    try:
        report = audit(args.head, clock(args.since), clock(args.until))
    except (ValueError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"audit unavailable: {error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
