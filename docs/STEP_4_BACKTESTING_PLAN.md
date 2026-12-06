# Step 4 — Historical Backtesting Plan

**Status:** Started — planning and baseline inspection  
**Working branch:** `step-4-historical-backtesting`  
**Base:** `step-2-lesson-learning` at `09dc38b855d466193ded7e8ef72719b7b7086ced`  
**Scope:** Historical, non-executing validation of reviewed Forex strategy evidence. OTC is excluded. No live orders, broker credentials, or real-money execution.

## Objective

Build a reproducible backtesting workflow that can evaluate only explicitly approved, sufficiently specified strategy rules against historical non-OTC Forex data. The system must report uncertainty and limitations; it must not manufacture missing entry, exit, expiry, stop, target, or risk rules.

## Work packages (8 points, in dependency order)

### 1. Historical Forex data source and acquisition
- Select a documented source/provider and supported symbols/timeframes.
- Confirm licensing/usage limits, timezone, timestamp convention, candle boundaries, and whether prices are bid, ask, midpoint, or broker-specific.
- Acquire a small, reproducible sample first; expand only after validation.
- Forex instruments only; reject OTC-labelled data.
- **Acceptance:** source and provenance recorded; sample has consistent OHLC timestamps and supported symbol/timeframe metadata; no claim that the existing five-day Yahoo Finance 1-minute prototype is sufficient for robust testing.

### Point 1 — preliminary provider evaluation (not yet accepted)

- **Preferred candidate for the first sample:** Dukascopy historical feed, accessed through the open-source `dukascopy-node` downloader. Its documentation describes historical tick data with both bid and ask, and candle intervals including M1, M5, and M15; timestamps are UTC. This matches the project's multi-timeframe needs better than the current five-day Yahoo Finance prototype. See the source references below.
- **Fallback candidate:** HistData.com provides downloadable Forex M1 bars and tick data in generic CSV formats, but the reviewed documentation describes M1 as its candle-bar offering. It may be useful as an independent cross-check, not as the default source for all required timeframes.
- **Important limitation:** `dukascopy-node` is a third-party open-source downloader and explicitly says it is not affiliated with or endorsed by Dukascopy. Dukascopy feed prices are not guaranteed to match any future broker/account feed. Record provider/feed identity on every dataset and never present this data as a universal market truth.
- **Decision:** Dukascopy is the preferred candidate for a small EUR/USD M1/M5/M15 sample. Point 1 remains **in progress** until the sample is actually downloaded, inspected, checked for timestamps/price fields/gaps, and the applicable data-use terms are reviewed. No large download and no new dependency yet.

References:
- Dukascopy-node historical tick/candle formats, bid/ask, UTC timestamps, supported intervals, and disclaimer: https://www.dukascopy-node.app/download-free-forex-tick-data
- HistData downloadable M1/tick formats: https://www.histdata.com/download-free-forex-historical-data/
- HistData file field specification: https://www.histdata.com/f-a-q/data-files-detailed-specification/

### 2. Data validation and preparation
- Validate required columns, numeric finite OHLC values, positive prices, and OHLC consistency.
- Detect duplicate/out-of-order timestamps, missing intervals, malformed candles, timezone/DST issues, and suspicious gaps.
- Preserve raw data; produce a separate normalized dataset and validation report.
- Never silently fill missing candles or treat market closures as missing tradable bars.
- **Acceptance:** deterministic validation report; invalid data is rejected or explicitly quarantined; raw input remains unchanged.

### 3. Strategy specification and eligibility
- Review Step 3 evidence and distinguish teacher statements, reviewed observations, interpretations, and approved executable rules.
- Convert only complete, human-approved rules into versioned machine-readable specifications.
- Keep unknowns unknown. Do not invent thresholds, entry direction, confirmation, expiry/holding period, stop, target, or invalidation.
- **Acceptance:** each testable rule has source/evidence, version, explicit conditions, timeframe, entry/exit semantics, invalidation, and human approval; incomplete observations remain ineligible.

### 4. Backtesting engine
- Implement chronological candle-by-candle simulation with deterministic results.
- Prevent look-ahead bias, future-candle leakage, and accidental use of incomplete candles.
- Define signal timing, execution price assumptions, spread/slippage treatment, and session/market-closure handling.
- **Acceptance:** reproducible tests prove signals can use only information available at decision time; no broker/live execution code is called.

### 5. Trade and cost simulation
- Simulate only the trade model explicitly defined by the approved strategy (for example, spot/CFD position or fixed-expiry contract); do not assume one.
- Model entry/exit, spread, slippage, fees, and payout only where the selected instrument/provider supplies defensible values.
- Keep hypothetical results clearly labelled as simulations.
- **Acceptance:** each simulated trade has an auditable reason, timestamps, inputs, costs, outcome, and rule version; unsupported trade models are blocked rather than guessed.

### 6. Performance and risk analysis
- Report trade count, wins/losses, win rate, net return or payout-adjusted result as appropriate, drawdown, consecutive losses, and exposure.
- Include sample size and uncertainty; separate gross from net results.
- Do not treat win rate alone as profitability or evidence of future performance.
- **Acceptance:** metrics are independently testable against hand-calculated fixtures and clearly disclose assumptions.

### 7. Robustness and out-of-sample testing
- Separate development and untouched holdout periods chronologically.
- Test multiple supported Forex pairs, timeframes, and market regimes only where sufficient clean data exists.
- Check sensitivity to realistic costs and avoid tuning repeatedly on the holdout set.
- **Acceptance:** report includes in-sample/out-of-sample separation, per-symbol/timeframe results, cost sensitivity, and known limitations; no unsupported generalization from a tiny sample.

### 8. Final report and Step 4 acceptance
- Produce a reproducible report with dataset provenance, rule versions, assumptions, tests, results, limitations, and unresolved issues.
- Require all critical tests and safety gates to pass.
- **Acceptance:** no OTC data; no live/real-money execution; no look-ahead leakage; only approved rules tested; results reproducible; limitations documented. Passing backtests does not authorize real-money trading.

## Current baseline findings

- Existing `market_data.py` is only a small Yahoo Finance download prototype (`EURUSD=X`, five days, one-minute interval). It is not yet a validated historical-data pipeline and is not enough by itself for robust conclusions.
- Existing `signal_engine.py` deliberately returns `NO TRADE`; teacher rules have not been implemented there.
- `docs/teacher_strategy_reference.md` explicitly says the current lesson material lacks a complete, consistently specified entry/exit, expiry/holding period, stop-loss, target, and invalidation framework.
- Step 3 observations are learning evidence, not automatically executable rules. Preserve that distinction.
- Existing `yfinance` dependency is already present; no new provider or dependency is approved by this plan.

## Execution order and change control

Complete and verify one point before marking the next point active. Keep implementation on `step-4-historical-backtesting`; do not merge to `step-2-lesson-learning` or `main` without review and explicit approval. Do not commit or upload user-provided lesson media. Preserve all existing files and datasets.

## Current progress

- [x] Baseline branch and Step 3 acceptance record inspected.
- [x] Dedicated Step 4 working branch created from the accepted Step 3 base.
- [x] Existing market-data and signal-engine prototypes inspected.
- [ ] Point 1: select and validate the historical Forex data source.
- [ ] Points 2–8: not started.
