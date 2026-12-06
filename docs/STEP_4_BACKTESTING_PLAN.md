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
- **TickDataMarket: strongest paid candidate technically, but the licence/FAQ conflict must be resolved before purchase.** Its current Forex FAQ expressly says data may be stored and processed on PCs and secure private cloud, including with a hosted AI assistant, for internal use by users covered by the licence (Licence 1: one to five users). However, the current Terms of Sale Licence 1 permit internal research, transformations, strategy testing, backtesting and simulations, while separately prohibiting allowing third parties to access the data by download, interface, API or any other means unless prior written authorisation is obtained. The FAQ's hosted-AI wording and the contract's third-party-access restriction are not sufficiently reconciled for this project's exact AI processing workflow. Get written confirmation that our named hosted AI service/workflow is authorised and whether it counts as third-party access; also confirm that the project owner alone may use the data and that no data will be exposed to other users. The terms permit private retention of purchased data/backups without a time limit, but only for the purchased symbols, formats and periods; raw data must remain private, and sharing/publishing derived results requires prior written authorisation. Forex formats include M1 and Minute Bid/Ask; UTC timestamps and begin-of-bar conventions are documented, and gaps may occur. Commercial constraint: minimum order is EUR 100 excluding VAT and at least three months per symbol. Obtain a written quote, exact coverage and licence confirmation before paying or downloading. The older per-month price figures previously reviewed are not relied on here because the minimum order and current catalogue quote govern the actual purchase.
- **OANDA v20 API: technically capable, but not approved as a project dataset source.** OANDA documents historical candles from 2005, M1/M5/M15 granularities, UTC date ranges, and midpoint/bid/ask price selection. Access requires an eligible v20 account and API token; account availability depends on OANDA division. The reviewed API licence limits use to internal purposes and prohibits providing OANDA Rates or API materials to third parties. It does not clearly grant persistent project-database storage or hosted-AI processing for this intended workflow. Do not connect or ingest OANDA data until OANDA confirms those rights in writing. OANDA historical pricing can also differ from account-specific live pricing, so the feed would need to be labelled as OANDA historical data, not a universal Forex market price.
- **GetData (getdata.finance): promising lower-cost candidate, not yet approved.** Its current documentation offers one-time downloadable CSV archives for $49.99 per asset, with a free six-month M1 sample, UTC timestamps, and 11 timeframes from M1 through weekly. Its standard licence is non-exclusive and non-transferable to the purchaser only; personal research, backtesting, own analytical work, and derived charts/model outputs are described as permitted when raw files remain private. It prohibits raw-data redistribution, team/contractor sharing, sublicensing, and embedding raw files in a commercial product/API. EUR/USD is listed from February 2022 with reported 99.96% M1 coverage; GBP/USD from November 2001 with 99.63% M1 coverage. Important technical limitation: the source is collected FXCM/Capital.com broker CFD/cash-style **mid quotes**, not bid/ask or a consolidated spot-FX tape; tick volume is quote-update activity, not centralized traded volume. Therefore, it may support internal historical price-action research but cannot alone validate executable spread-sensitive results. Before purchase or ingestion, obtain written confirmation that the purchaser-only licence permits this project's use of the downloaded files in a private hosted AI-assisted workflow (including evaluation/model development), persistent private storage, and derived internal results; confirm whether uploading/processing the file with a hosted AI assistant is considered third-party sharing. Also confirm that the project's owner is the sole authorised user and that no other collaborator or hosted service can access raw files. Check the selected pair's live coverage report and free sample before any purchase. The displayed $49.99 price is per asset and does not include any separately assessed taxes/fees.

- **London Strategic Edge (LSE Data): strongest no-cost licensing candidate for strictly personal use; technical/data-quality validation still required.** Its current Data Licence expressly permits an individual to use the account/data for personal research, backtesting, training their own machine-learning models, private computer/database/private-cloud storage, and giving data to an AI assistant or AI agent when it works for that individual alone. The free plan is advertised to include Forex access and a free API key, with historical exports in CSV/Parquet, REST candle access at M1/M5/M15 (among other resolutions), and up to ten years of included history subject to plan/market entitlements and export limits. The catalogue advertises around 60 currency pairs; current public pages vary in counts, so verify the actual catalogue and selected pair. **Important restrictions:** account and key are for one person; no sharing raw data; no use by/for a company or other organisation without an Enterprise licence; no product/service that exposes or serves the data to others; a chatbot/AI assistant answering other people with the data requires Enterprise. The user-facing project must therefore remain a personal tool unless a separate licence is obtained before any multi-user/public/commercial rollout. **Critical data-quality limitation:** LSE says its own-market prices are produced using proprietary derivation algorithms from independently sourced inputs, does not publish the source feeds, and does not represent them as official or consolidated market prices; historical values may be corrected/rebuilt and are supplied without warranty. This makes it a possible low-cost source for preliminary personal research, but not automatically representative of the user's broker, a consolidated Forex market, or executable bid/ask prices. Before acceptance, inspect the selected pairs' actual M1/M5/M15 archive start/end dates, row counts, timestamp/session conventions, gaps, quote type (bid/ask/mid/derived), and whether historical corrections are versioned; download only a small authorised sample under the free plan and validate it against an independently known reference. No API key or data has been requested or stored in this repository.

- **Additional LSE API review (6 Dec 2026):** The official Historical API documents (a) a preview endpoint for the newest ten rows or a short window, (b) an export-estimate endpoint that reports expected rows/bytes before download, (c) CSV/Parquet export, and (d) an archive-overview endpoint. The overview endpoint accepts `market`, `symbol`/ `pair_id`, and only `timeframe=1m`; it reports each instrument's first and last stored M1 candle in UTC, row count, and `as_of` timestamp. Its archive bounds are rebuilt every ten minutes, so the latest value may lag by up to ten minutes. The API quick start says access uses an API key in the `X-API-Key` header; `/v3/usage` reports plan entitlements and usage, and `/v3/pairs` lists/searches instruments. The public catalogue currently advertises 60 Forex instruments, while another LSE page advertises 62; this discrepancy reinforces that the exact pair catalogue must be checked using the actual account/API response rather than relying on headline counts. The free dashboard currently states 10 downloads/hour and up to 2,500,000 rows per export; API usage also reports per-day row and weekly byte allowances, so actual limits must be read from the user's own `/v3/usage` response. **Not yet verified:** EUR/USD and GBP/USD archive start/end dates and counts, M5/M15 coverage, actual candle timestamps/session boundaries, gaps, Forex OHLC price construction (bid/ask/mid/derived), and historical revision/version tracking. The public API examples and generic OHLCV schema do not answer these Forex-specific questions. No account has been created, no API key requested, and no endpoint/data has been accessed with user credentials. Thus LSE remains a conditional candidate, not an accepted source.
- **Additional LSE verification (6 Dec 2026):** The current public API quick-start requires an API key in the `X-API-Key` header for `/v3/usage`, pair lookup, preview and historical endpoints. The public archive-overview endpoint documents first/last UTC M1 candle, stored row count and `as_of`, but the documentation's examples are authenticated. An unauthenticated request to the documented download host could not be retrieved in this review, so no real EUR/USD or GBP/USD archive values are claimed. Public LSE pages currently show inconsistent Forex catalogue totals (54, 60 and 62 across pages/versions); only the authenticated `/v3/pairs?market=forex` response can settle the actual symbols available to this key. The free-plan usage endpoint also reports per-key market entitlements and row/byte allowances, so published headline limits are not a substitute for the account response. **Decision unchanged:** do not create an account, request/share a key, or download data without the user's explicit next-step approval.
- **Public catalogue clarification (6 Dec 2026):** LSE's dashboard highlights EUR/USD (about 562.7 million) and GBP/USD (about 638.3 million) under its *tick archives*. These figures are tick-row counts, not M1 candle counts, do not establish the first/last date or continuity, and do not prove that M1/M5/M15 candles are available for every date. The same page says displayed own-market prices are proprietary derivations from independently sourced inputs. Treat these headline counts only as evidence that the pairs appear in the public tick catalogue, not as proof of suitable backtest coverage or executable bid/ask prices.
- **Current decision:** no provider is approved for automated acquisition or persistent project storage yet. Point 1 remains **BLOCKED — written provider permission or a paid-provider decision required**. This is a deliberate safety/legal gate, not a code failure. Do not download, scrape, store, redistribute, or train on provider data until its applicable terms and project scope are confirmed.
- **Questions to obtain in writing from a provider:** (1) private internal research/backtesting use; (2) automated download/API use; (3) local persistent storage/database use; (4) using the data to evaluate or train this project's AI; (5) whether a hosted AI assistant may access/process the data and whether that counts as a third party; (6) whether derived aggregate results may be retained/published; (7) commercial use if the project later becomes commercial; (8) exact symbols, timeframes, coverage dates, data type, and total price including taxes.
- **GetData-specific pre-purchase gate:** request a written yes/no answer on (a) whether a single individual purchaser may use the purchased raw CSV privately in this personal project; (b) whether the file may be stored privately in the project's own environment; (c) whether it may be processed by a named hosted AI assistant for strategy evaluation/model development, and whether that counts as sharing with a third party; (d) whether derived internal metrics/reports may be retained; (e) whether the purchaser may later use derived results in a privately operated product without exposing raw data; (f) current total price including taxes and exact coverage/quality report for chosen Forex pairs.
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
- TickDataMarket current Terms of Sale and Data Licence (Licence 1 scope, third-party access restriction, minimum order): https://www.tickdatamarket.com/cgv.php
- TickDataMarket Forex FAQ (hosted-AI wording, data formats and timestamps): https://www.tickdatamarket.com/faq.php?lang=en&section=forex
- TickDataMarket sales contact for written clarification and quote: sales@tickdatamarket.com
- London Strategic Edge official Data Licence (personal model training, private storage, AI assistant use, and restrictions on organisational/product distribution): https://londonstrategicedge.com/licence/
- London Strategic Edge official market-data catalogue (Forex pairs, resolutions, free plan/export limits): https://londonstrategicedge.com/data/
- London Strategic Edge official API quick start (REST access, plan entitlements, historical candle examples): https://londonstrategicedge.com/docs/quick-start/
- London Strategic Edge official API documentation index and market/data conventions: https://londonstrategicedge.com/docs/
- London Strategic Edge official Forex overview: https://londonstrategicedge.com/forex/
- GetData official EUR/USD dataset page (Feb 2022 start, 99.96% M1 coverage, $49.99, mid-price, free sample): https://getdata.finance/datasets/eurusd
- GetData official GBP/USD dataset page (Nov 2001 start, 99.63% M1 coverage, $49.99, mid-price, free sample): https://getdata.finance/datasets/gbpusd
- GetData documentation (purchaser-only licence, personal research/backtesting, model outputs with raw files private, $49.99, formats and data origin): https://www.getdata.finance/documentation
- GetData methodology (FXCM/Capital.com mid-quote provenance, coverage method and limitations): https://getdata.finance/methodology
- OANDA v20 API historical candle guide (granularity, UTC range and bid/ask/midpoint): https://help.oanda.com/us/en/faqs/api-user-guide.htm
- OANDA v20 API access requirements and historical pricing coverage: https://developer.oanda.com/rest-live-v20/introduction/
- OANDA API License Agreement (internal-use and third-party restrictions; regional agreement must be checked for the user's account division): https://docs.oanda.com/6817bbf2-068b-4000-bc1c-86b13d60b2de/API_License_Agreement_-_February_2023.pdf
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
