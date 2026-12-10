# Guarded v5.3 forward-return pilot (research only)

Protocol fixed before computing outcomes. Score weights, tier boundaries, and the
v5.4.8 eligibility guard stay frozen. Decision sampling: every 4 hours in
[2026-11-22 00:00 UTC, 2026-12-07 00:00 UTC), evaluated 60 seconds after the
boundary. This starts after the Nov 21 lab baseline commit. It is a chronological
retrospective slice, not proof nobody ever inspected these dates.

Use completed native OKX Spot OHLCV; warmup before the start is allowed. No
invented alternate-source verification: absent cross, Gate liquidity, or
point-in-time cross-exchange parity remains unverified. Missing or gapped
mandatory candle coverage fails closed. Preserve every asset and each rejection;
do not infer the result of missing cross feeds. The endpoint permits querying
older-than timestamps; paginate backwards and preserve source and raw responses.
Use canonical pairs only; do not aggregate or splice providers.

Diagnostic simulation, not production trade policy: per 4h slot select at most
one positive publication **gate** PASS (tier 1 first, then higher score, then
higher validated R/R, then symbol alphabetically). Do not simulate actual event
delivery; gate pass does not mean production would emit a new event. Enter at
the open 15 minutes after the slot, exit at the corresponding open four hours
later. Prices are illustrative, not order-book fills. Going to cash on abstention
prevents overlapping positions. Compare with cash and equal-weight covered
USDT assets using the same delayed opens; show this latter baseline both over all
slots and matched to active slots (selection rather than market timing).
An asset is covered for the baseline when its mandatory prices and score are
observable. Missing outcome prices are counted explicitly; do not replace a
missing winning candidate with another or convert its outcome into a zero.
Transaction costs per side: zero; 10 bp fee + 5 bp slippage; and 10 bp fee +
15 bp slippage. Debit fees on notional and model slippage in adverse directions.
Turnover model resets at every slot, even if an asset repeats. No sizing,
leverage, live alerts, orders, or trading conclusions. Publish sample counts,
coverage and limitations even if there are no eligible slots; no parameter
tuning or significance claim on this slice.

## Reproduce

From repository root (Python standard library only):

```sh
python research/fetch_guarded_holdout_okx.py /tmp/market-holdout-archive
python research/guarded_holdout.py /tmp/market-holdout-archive > /tmp/market-holdout-result.json
python -m unittest discover -s tests -p test_guarded_holdout.py
```

[Official OKX history API documentation](https://www.okx.com/docs-v5/en/#public-data-rest-api-get-candlesticks-history).
The JSON result includes UTC slot-level choices and prices, plus source digests.
Compare those digests if OKX revises data or pagination. The published summary
does not redistribute raw market files. The baseline uses observed prices only;
missing rows and prices are counted and must be reviewed before comparisons.

## Observed result

All 900 asset-slot scores and delayed prices were observable; 50 asset-slots
passed the guard, yielding 31 of 90 active slots. 59 slots held cash. Only
ETH/BTC, SOL/BTC and LTC/BTC were directly observable for the scorer; OKX
returned instrument-not-found for the other seven BTC crosses. BNB, XRP and
ZEC never passed the guard, and this result says nothing about restoring their
missing evidence.

| Compounded return | No costs | Base costs | High costs |
| --- | ---: | ---: | ---: |
| Guarded selection, cash on abstention | −19.93% | −27.04% | −31.43% |
| Equal-weight, same 31 active slots | −21.35% | −28.34% | −32.65% |
| Equal-weight, all 90 slots | −11.02% | −32.08% | −43.26% |
| Cash | 0% | 0% | 0% |

Relative advantage in the matched slots does not offset the absolute loss.
The all-slots baseline intentionally turns over 90 times; its deterioration
under costs is not evidence that the score predicts returns. Four-hour exits
are diagnostic, not model-derived stop/target exits. This short retrospective
slice is not independent proof of strategy performance, and says nothing
about BTC, XAUT, or SLVON as traded instruments. Do not promote the strategy
on this evidence. A broader test would need independently captured cross-market
evidence and a separately locked longer interval and exit policy.

[Machine-readable summary and source digests](../research/guarded_holdout_results.json).
