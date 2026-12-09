# Step 4 — Backtesting Plan (Re-scoped)

**Scope:** Binary Options strategy validation using historical data from the relevant platform/instrument only. OTC is excluded. No live orders, broker connection, or real-money execution.

## Priority order

1. Finish and validate the teacher-video learning pipeline.
2. Complete the live-market safety gate and platform/source design.
3. Run one representative full teacher-video acceptance test.
4. Review extracted observations against original Urdu/English audio and chart frames.
5. Only when the project reaches the backtesting stage, acquire historical Binary Options data.

Historical market data is deliberately **not a blocker** for the current video-learning and bot-safety work.

## Backtesting data requirements

A future dataset must identify:
- platform and exact instrument/symbol;
- confirmation that the instrument is live/non-OTC;
- timeframe and candle/tick granularity;
- UTC timestamps and source timezone;
- OHLC/quote values and source freshness/quality;
- Binary Options contract details, including expiry and payout where applicable;
- source licensing and permission for private storage and analysis.

Generic Forex spot data must not be presented as the platform's executable Binary Options quote history. Broker/platform quote differences must be measured and documented.

## Owner data-acquisition handoff

When backtesting is ready, specify the exact instruments, timeframes, date range, and trusted source first. The owner will arrange the data step by step. Do not request or download historical data before that handoff.

## Acceptance rules

- No OTC data.
- No guessed entry, direction, expiry, payout, or execution assumptions.
- Only source-evidenced, human-approved Binary Options strategies may be tested.
- Use chronological train/validation/test separation and document sample size, data gaps, quote source, payout assumptions, and limitations.
- A backtest is not proof of future profitability and does not authorize live-money trading.
