# Lab: workflow success versus report publication

## Reproduced on main (read-only)

| Successful scheduled job | Resulting snapshot | Raw source UTC | Screener source UTC | Screen / guard / health UTC |
|---|---|---|---|---|
| [Legacy 49216168699](https://github.com/SirGhas/crypto-market-data/actions/runs/49216168699), workflow 386572258 | `928b8fd` | Dec 14 05:00:58 | Dec 13 17:42:37 | Dec 13 17:43:33 |
| [Full 49239072982](https://github.com/SirGhas/crypto-market-data/actions/runs/49239072982), workflow 386449577 | `7fe5774` | Dec 14 07:53:58 | Dec 14 07:53:58 | Dec 14 07:54:58 |

The Actions run's head SHA is the input SHA, not the snapshot commit the job pushed. Verify the changed files, the three output clocks and the screener source clock before counting a publication. The full example still has 20 unverified feeds; recent output is not complete coverage or a trading signal.

From Dec 7 00:00 through Dec 14 10:07 UTC, 13 full and 13 legacy scheduled runs were recorded, all successful. The 13 delivery-health commits had gaps of 9.30–17.84 hours. Giving each commit 90 minutes of freshness starting at publication (ignoring the earlier source timestamp) would cover at most 10.95% of the entire sampled period. This is an optimistic ceiling on freshness for the observed publications, not measured browser uptime. Both workflows use cron minute 17 and the same concurrency group. This establishes that green runs can mask stale reports, not the cause of missing hourly runs; no cancellations appeared in this bounded run listing.

## Production option to evaluate at the readiness review

At `7fe5774`, `update.yml` runs all five legacy generators in the same relative order and stages all eight paths staged by `update_v521.yml`, including `events_v52.json`, `signal_state.json` and `report_v51.json`. This is static compatibility, not proof of equivalent recovery when a full-only stage fails. The Pages workflow separately publishes static HTML on changes to the dashboard or its workflow, or manual dispatch; neither data workflow stages those paths. No repository-tracked reference to the legacy workflow path or ID was found at this commit; external callers are unverified.

If approved, keep the full workflow scheduled and remove only the legacy schedule, retaining the legacy manual entry point for explicitly coordinated base-only recovery. For full recovery use the full manual entry point. Never run either workflow as a lab smoke test: both push to main. Rollback would revert only the schedule change, not research data. Observe complete publication clocks and missing/late slots for 48–72 hours before treating cadence as stable; report coverage independently. If full runs remain sparse, diagnose scheduling separately rather than weakening the 90-minute requirement. No production change was made.
