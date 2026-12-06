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

### Point 1 — provider and data-rights review (not yet accepted)

- **TrueFX: free registration exists, but access and permitted use are not sufficiently clear for this project.** Its registration page currently advertises a free account, and its Terms & Conditions grant a limited licence for a single download instance for internal viewing and analysis, while prohibiting transmission, distribution, publication, or dissemination of FX prices. However, its current Contact page says TrueFX Market Data is available only to financial institutions, not individuals. The public terms do not expressly settle whether an individual account may access historical downloads, or whether persistent project-database storage, automated ingestion, or AI/model evaluation/training is permitted. Therefore, do not treat TrueFX as an approved individual/free provider and do not automate or ingest its data unless Integral/TrueFX confirms eligibility and the exact intended uses in writing.
- **TrueFX data limitations:** the provider describes historical top-of-book, tick-by-tick FX prices. Its own terms disclaim guarantees of completeness, accuracy, or error-free data. Exact currently downloadable symbols/months must be confirmed directly; do not assume coverage from third-party listings. Tick data requires careful aggregation into M1/M5/M15 candles and validation; it is not a ready-made OHLC candle feed.
- **Dukascopy / dukascopy-node: technically suitable, but blocked for automated project ingestion unless written permission is obtained.** The technical documentation supports M1/M5/M15 candles, bid/ask candle selection, UTC millisecond timestamps, and CSV/JSON output. However, Dukascopy's official website terms limit use to personal, non-commercial purposes, prohibit building databases from website information, and prohibit automated collection tools without prior express written consent. Therefore, do not run `dukascopy-node`, scrape, or automate downloads for this repository unless Dukascopy confirms in writing that the specific intended use is permitted.
- **HistData.com: technically suitable as a possible alternative, but rights are not sufficiently explicit yet.** Its official FAQ offers Forex tick and M1 data, lists supported pairs, describes CSV/FTP/SFTP delivery, and says there is no warranty/certification. The reviewed official FAQ does not clearly grant this project's persistent database storage, automated ingestion, or AI/model evaluation/training. Availability of FTP/SFTP is a delivery method, not by itself permission for automated collection or AI use. Do not automate or ingest a dataset into the project until HistData confirms the intended uses in writing.
- **TickDataMarket: clearest paid candidate, not approved for purchase/acquisition yet.** The current Forex FAQ explicitly says licensed users may store/process data on PCs or secure private cloud and use it with a hosted AI assistant for internal purposes. The current Terms of Sale Licence 1 (updated wording reviewed) permits one to five authorised users under the same licence holder/organisation, on their PCs and in a secure private cloud; purchased data and backups may be retained indefinitely; internal research, analysis, transformations, strategy testing, backtesting and simulations are permitted. Raw data must remain private. The terms prohibit third-party access to data and sharing/publishing data-derived results without prior written authorisation. Because the FAQ mentions a hosted AI assistant while the licence restricts third-party access, obtain written confirmation that this project's specific AI workflow and any data sent to a hosted assistant are covered, and clarify that the assistant/provider is not treated as an unauthorised third-party user. Forex formats include M1 and minute Bid/Ask; the FAQ describes UTC timestamps, begin-of-bar minute timestamps, and warns that gaps/errors can occur. Commercial constraint: minimum order is EUR 100 excluding VAT and at least three months per symbol. The listed one-symbol Minute price is EUR 4.50 for one month / EUR 190 for full history; Minute Bid-Ask is EUR 6.50 for one month / EUR 450 full history. The EUR 100 minimum means a small single-pair trial may still cost more than its listed per-month calculation. Obtain a written quote and licence confirmation before paying or downloading.
- **Current decision:** no provider is approved for automated acquisition or persistent project storage yet. Point 1 remains **BLOCKED — written provider permission or a paid-provider decision required**. This is a deliberate safety/legal gate, not a code failure. Do not download, scrape, store, redistribute, or train on provider data until its applicable terms and project scope are confirmed.
- **Questions to obtain in writing from a provider:** (1) private internal research/backtesting use; (2) automated download/API use; (3) local persistent storage/database use; (4) using the data to evaluate or train this project's AI; (5) whether a hosted AI assistant may access/process the data and whether that counts as a third party; (6) whether derived aggregate results may be retained/published; (7) commercial use if the project later becomes commercial; (8) exact symbols, timeframes, coverage dates, data type, and total price including taxes.
- **No provider package, downloader, or data file has been added.** The current Yahoo Finance prototype is not accepted as a substitute until its own data rights, feed semantics, and coverage are reviewed.

References:
- TrueFX official Terms & Conditions (single-instance download, internal viewing/analysis, no redistribution, no fee at current terms, accuracy disclaimer): https://www.truefx.com/truefx-terms-and-conditions/
- TrueFX official Contact page (states market data is available only to financial institutions, not individuals): https://www.truefx.com/contact-truefx/
- TrueFX official Registration page (currently advertises free registration; this does not override the access limitation stated on the Contact page): https://www.truefx.com/truefx-registration-2/
- TrueFX historical-download landing page: https://www.truefx.com/truefx-historical-downloads/
- Dukascopy technical formats and timeframes: https://www.dukascopy-node.app/quick-start and https://www.dukascopy-node.app/output-formats
- Dukascopy official Terms of Use (non-commercial/personal-use restriction, database restriction, automated collection restriction): https://www.dukascopy.com/swiss/english/legal-pages/terms-of-use/
- HistData official FAQ (tick/M1 availability, pair list, FTP/SFTP delivery, no warranty): https://www.histdata.com/f-a-q/
- HistData official download page (formats and M1/tick options): https://www.histdata.com/download-free-forex-data/
- HistData official Support page (support contact route; the page's email address is not rendered in the reviewed page text): https://www.histdata.com/support/
- TickDataMarket Forex FAQ (private AI use, formats, timestamps, data limitations): https://www.tickdatamarket.com/faq.php?section=forex
- TickDataMarket current Terms of Sale and Data Licence (Licence 1 scope, privacy restrictions, minimum order): https://www.tickdatamarket.com/cgv.php
- TickDataMarket sales contact for written clarification and quote: sales@tickdatamarket.com
- TickDataMarket Forex prices: https://www.tickdatamarket.com/tarifs.php?famille=forex&type=individuel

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
- [ ] Point 1: select and validate the historical Forex data source (blocked pending written provider permission or paid-provider decision).
- [ ] Points 2–8: not started.
