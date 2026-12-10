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

## Safe promotion policy
1. Run the combined suite in `lab/market-engine-next`.
2. Review actual output parity, risk veto behavior, data provenance, fees/slippage, and the user-facing UI.
3. Approve a specific immutable candidate SHA; only then promote relevant files to a new stable release branch.
4. Never silently merge PR #5 or PR #4 into main.
