# LAB dashboard — operating instructions

## What exists
- `dashboard/index.html`: Persian RTL, read-only web dashboard; defaults to the verified offline lab bundle, with separate GitHub views for frozen stable vs moving main; GitHub Actions public run history; all displayed times converted to Asia/Tehran.
- `.github/workflows/lab-acceptance.yml`: integrated unit tests and downloadable dashboard preview.
- `.github/workflows/lab-dashboard-pages.yml`: manually triggered preview artifact, gated by tests; never deploys to Pages.

## Important limitations
- The dashboard does NOT start a GitHub workflow directly. Its button opens GitHub Actions for authenticated manual execution.
- Download and extract the complete `lab-dashboard-preview` artifact. Open a terminal at the extracted root, run `python -m http.server 8000 --bind 127.0.0.1`, then open `http://localhost:8000/dashboard/`. Opening the HTML directly via `file:` does not reliably let a browser read the report files. The lab reports work without internet; the optional GitHub run history and stable/main views do not.
- The lab view displays reports only when all three files match the bundled manifest. This confirms bundle consistency, not an external signature, live data, or model performance.
- A manual workflow may not appear in Actions unless it exists on the default branch. Do not merge experimental code to main merely to expose it; the same lab preview can be built locally with `python engine_manifest.py`.
- The stable baseline is pinned at original commit 4177179207c48f3c6f13443ce723ba6e77711391; UI/documentation additions do not imply strategy revalidation.
- GitHub public API requests can be rate limited and do not expose private repository data to anonymous browsers.
- A successful GitHub Actions job does NOT prove signals are current, profitable or trade-authorized.
- Historical stable reports do not auto-update; selecting main displays moving research snapshots, not a stable release.
- No credentials or GitHub tokens should be pasted into the dashboard.

## Report recency and feed coverage
- The bundled preview and pinned stable source are marked archival even when generated recently.
- Main resolves one GitHub commit per refresh, then reads all three files at that commit. If the branch cannot be resolved, or report timestamps are invalid/incoherent, no rows are shown.
- A recent main report means source, screen, guard, and health timestamps are all within 90 minutes of the local device time. It does not imply live prices or good feed coverage. A valid but old snapshot remains visible as historical research. An ahead-of-clock timestamp is shown separately.
- Before rendering any view, validate the research report modes, one-to-one asset/guard membership, matching score and tier, and summary counts. A queue recorded in a no-transport report is a research queue, not evidence of failed delivery.
- Feed coverage is evaluated separately. Incomplete counts are reported as unknown, never silently rendered as zero issues.

## Archived replay check
- Run `python -m unittest discover -s tests -p 'test_recovery_v55_archived_replay.py' -v`. The test uses six byte-pinned 17 November 2026 files in the lab checkout and reproduces the screen (including the XRP downgrade) and the publication guard at their original timestamps. It does not regenerate events, estimate prediction quality, or fetch live data.
- If the working snapshots have moved, extract the six files listed in the test from commit `0a026598c2a9c22787ef8348070f53e11b06ea76` into a separate directory and point `MARKET_V55_ARCHIVE_DIR` at its `data` folder. Do not overwrite current reports. Missing files and mismatches fail the test rather than substituting today's market data.

## Safe promotion policy
1. Run the combined suite in `lab/market-engine-next`.
2. Review actual output parity, risk veto behavior, data provenance, fees/slippage, and the user-facing UI.
3. Approve a specific immutable candidate SHA; only then promote relevant files to a new stable release branch.
4. Never silently merge PR #5 or PR #4 into main.
