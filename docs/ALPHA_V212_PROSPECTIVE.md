# Locked BTC test: Alpha 2.1.2 structural score versus price response

Preregistered on 2026-12-14, before a single outcome bar in the observed
interval had opened. Frozen code baseline: 928b8fd8671dfb4f3492d434707181a6f3fb77cb.
No training or model/weight changes. No promotion or active monitoring change.

- BTC-USDT native OKX Spot closed 4-hour candles only. Fixed UTC interval
  2026-12-16 00:00 to 2027-02-10 00:00 (end exclusive), 28 nonoverlapping
  48-hour decision windows. A preceding 90-bar causal lookback for each slot.
  The command refuses to run until the interval is complete and refuses
  partial, unconfirmed, misaligned, duplicated or gapped input.
- Pick the closest eligible support and closest eligible resistance to the
  last closed price, at most one per side per window, before observing outcomes.
  Use Alpha 2.1.2 extraction and the original structural score, with the
  pre-existing v181 threshold (54) for descriptive comparison only. Resolve
  exact distance ties by lower price. Do not select based on outcomes.
- Label the next 12 closed candles with the existing Alpha observer at the
  point level; use two closes after the first touch. Report close-through and
  rejection separately; do not turn no-candidate, no-touch, ambiguous, or
  unresolved into a win or loss. Compare bands with all-window counts in
  each side; report each block of four consecutive windows separately.
- Side counts are not pooled as independent evidence. Price levels can recur
  even in nonoverlapping horizons. A short/sparse result is useful as a
  limitation, not a basis for a trading signal or calibrated probability.
  No tuning, post-hoc window extension, claim of cross-asset generalization,
  or inference from a significance test. Not a return backtest.

Run from repository root after the interval closes:
`python -m research.alpha_v212_prospective > /tmp/alpha-v212-prospective.json`.
This writes results only to the caller's chosen path; use the immutable
preregistration commit to run. The report includes a digest of the API pages
and decision-level labels for verification. Show denominators and missing
evidence in the summary, even if the score bands are too sparse to compare.
