# Independent support-reclaim validation

**Status:** research tooling added; no strategy approval granted.  
**Strategy:** `teacher-quotex-failed-breakdown-support-reclaim-call-001`  
**Scope:** live-market Forex pairs only; OTC excluded; no broker orders.

## Why this route

The teacher's 31:15–32:20 example remains training evidence only. It must not be reused as a held-out test. The repository does not contain independent examples of the same complete sequence.

Dukascopy publishes free historical Forex tick data and 1-minute candles. Its candles are useful for discovering independent underlying-Forex chart candidates, but they are **not Quotex quotes**. See the data format and BID/ASK caveats in the [Dukascopy data guide](https://www.dukascopy-node.app/download-free-forex-tick-data).

## Download independent 1-minute Forex data

In Cloud Shell, from the repository root:

```bash
npx dukascopy-node -i eurusd -from 2025-01-01 -to 2026-01-01 -t m1 -f csv -v
npx dukascopy-node -i gbpusd -from 2025-01-01 -to 2026-01-01 -t m1 -f csv -v
npx dukascopy-node -i usdjpy -from 2025-01-01 -to 2026-01-01 -t m1 -f csv -v
```

Start with a shorter date range if storage is limited. Keep the source CSVs outside Git. Dukascopy timestamps are UTC; candles default to BID prices. BID/ASK choice and spread must be retained in any later execution-sensitive test.

## Discover independent candidate examples

```bash
python3 scripts/scan_support_reclaim_candidates.py download/eurusd-m1-bid-2025-01-01-2026-01-01.csv --symbol EURUSD --output /tmp/eurusd_support_reclaim.json
```

The scanner looks for:
1. A previously confirmed swing-low support estimate.
2. A seller candle closing below that support zone.
3. A buyer candle closing above the same zone.
4. The following seller candle closing back inside the zone.

It then records a next-minute-open entry proxy and the close one minute later. Gaps are excluded rather than filled. The zone-width and swing-low method are explicit research heuristics, not confirmed teacher rules.

## Required review and scoring

- Every scanner result is a **candidate**, not a verified strategy example. Review its chart and the exact preceding candles; reject cases where the automatically estimated support does not match a defensible visible level.
- Keep the 31:15 teacher example out of the held-out dataset.
- Label both matching examples and visually similar failures / no-trade examples.
- Split by time, not randomly: earlier data for rule development; later unseen data for the held-out evaluation.
- Report candidate count, reviewed count, rejected count, win/loss/tie proxy counts, and results by pair and date range. Preserve rejected candidates and reasons.
- Do not tune zone width or lookback on the held-out period.

## What this dataset cannot prove

The scanner's outcome is a one-minute underlying-Forex OHLC proxy. It cannot establish:
- Quotex's displayed quote or settlement price at the entry/expiry instant;
- Quotex payout percentage, tie/refund handling, or platform execution timing;
- a Quotex win rate, profitability, or expected value.

For a real Quotex 1-minute binary-options backtest, collect timestamped **live non-OTC Quotex** entry and expiry prices plus payout/settlement terms. If that evidence is unavailable, keep the result labelled as a Forex proxy and keep `signal_engine_approval=false`.

## Exit gates

1. **Candidate discovery:** scanner runs on independent Forex history and emits timestamped candidates.
2. **Chart validation:** each candidate is visually reviewed; positive and negative examples are retained.
3. **Held-out strategy test:** unseen time period evaluated with frozen rules and documented results.
4. **Platform validation:** Quotex live non-OTC quotes and payout/settlement terms captured for the same signal/expiry timing.
5. **Approval:** only after all required gates pass may a separate reviewer approve the strategy for signal-engine use.

This tooling intentionally does not auto-approve, create a signal, or place a trade.
