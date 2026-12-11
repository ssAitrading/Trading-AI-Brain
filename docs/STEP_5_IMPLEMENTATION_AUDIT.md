# Step 5 — Demo and Paper Trading

**Status (December 11, 2026):** Paper-trading core and read-only status panel are implemented. PR #9, “Harden Step 5 Forex paper-trading safeguards,” was merged in commit `69e033f93c8c9a00a055d4734a3c64a41e67f1c6`. GitHub Actions run #1268 passed compilation and all **471 unit tests**. Step 5 is **not operationally complete**: no compliant, trusted platform-compatible live-data path is available for activation, and the Quotex adapter remains deliberately disabled. No real-money or broker execution.

## Scope and safety

- Binary Options only; only explicitly confirmed live, non-OTC Forex currency pairs. Other assets and malformed pairs are rejected.
- No broker login, order placement, account balance access, or real-money funds.
- Paper entries require an upstream validated SIGNAL, explicit source-evidence approval, and explicit strategy approval.
- The paper ledger never generates a signal. It only records and resolves a supplied approved signal.
- Stake is fixed and bounded. No martingale, compounding, or stake escalation.
- Payout rate must be supplied as an explicit decimal from 0 to 1; no default payout is invented.
- Outcomes are resolved only after the approved expiry using an externally supplied settlement quote. Missing settlement data leaves a trade pending.
- A tie at the entry price is recorded as PUSH with zero profit/loss. This is a configurable research convention, not a claim about any platform's settlement policy.

## Independent Forex reference adapter (implemented; not a Quotex connector)

`twelve_data_reference.py` adds an optional Twelve Data REST adapter for timestamped 1-, 5-, and 15-minute Forex reference candles. It requires `TWELVE_DATA_API_KEY` in the private runtime environment, rejects OTC-labelled symbols, validates returned symbol/OHLC/timestamps/freshness, and never returns the Binary Options snapshot shape accepted by the signal engine. The Streamlit panel is user-triggered and read-only. It explicitly states that this source cannot confirm Quotex prices, Quotex instrument availability, platform open status, or binary OTC status. It is not connected to signal generation or paper-trade intake.

The Basic plan currently advertises real-time Forex data and limited API credits; Twelve Data's individual plans are licensed for personal/internal use, not public redistribution. Verify current plan limits and terms before use. No subscription or paid upgrade is authorized by this code change.

## Implemented core

`paper_trading.py` provides a local SQLite paper ledger, duplicate-signal protection, expiry enforcement, fixed-stake outcomes, UTC daily accounting, and hard stops for maximum trades/day, maximum daily paper loss, and consecutive losses. PR #9 adds atomic admission under a SQLite write lock, strict Forex-pair and signal identity checks, auditable settlement source/reference/verification fields, and migration of existing ledgers. Performance summaries explicitly identify results as non-real-money.

## Quotex decision and compliance gate

Quotex is the selected first platform for project research. This is a platform-selection decision only; it does **not** authorize a technical connection or imply that Quotex is safe or approved for use in Pakistan.

- Quotex's own platform guide says use of automated trading software or bots is prohibited and may lead to account restrictions or suspension. The project will not use reverse-engineered WebSockets, browser automation, scraping, broker credentials, session cookies, or SSIDs to access Quotex.
- Pakistan's SECP April 9, 2025 public warning explicitly names Qxbroker (Quotex) as not authorized to operate in Pakistan and advises the public not to open accounts, deposit funds, or share personal/financial information with it.
- Therefore, no Quotex connector, live feed, signal delivery, or paper-ledger intake will be enabled. The hardening branch blocks Quotex provider loading and the live-market validation boundary rejects Quotex snapshots. This is a deliberate fail-closed safety decision, not an unfinished coding task that can responsibly be bypassed.

Official references:
- Quotex platform guide, Security and Account Restrictions: https://blog.quotex.com/qx-academy/quotex-platform-guide/
- SECP press release, April 9, 2025: https://www.secp.gov.pk/wp-content/uploads/2025/04/Press-Release-SECP-Cautions-Public-Against-Illegal-Offshore-Trading-and-Investment-Platforms-002.pdf

## Remaining acceptance gates

1. Add the user's Twelve Data API key to the private runtime environment (never commit or paste it into chat), then verify that the optional reference panel retrieves fresh non-OTC Forex candles.
2. Compare independent reference prices with the teacher/platform screen manually over a representative window, recording differences and timestamps. This does not authorize use of Quotex or establish that the sources match.
3. Do not connect to Quotex unless its current written terms explicitly permit the exact read-only integration and the applicable Pakistan regulatory position is independently cleared.
4. Validate expiry, settlement, tie, and payout rules before interpreting paper results. No provider or payout value may be invented.
5. Add controlled end-to-end tests and a short owner-observed paper session only after a compliant Binary Options data source, explicit platform status, and separately approved signal-ready teacher strategy exist.
6. Keep live signals, market-open notifications, and any broker integration disabled while provider, legal, strategy, and delivery gates are missing.

## Interpretation

Paper results are operational/research evidence only. They do not demonstrate profitability, future performance, or readiness for real-money trading.

## Step 1 code-audit updates — December 11, 2026

PR #10 adds the following reviewed code-side corrections on the development branch:

- The primary Streamlit app now calls the existing timed signal-session workflow instead of presenting a permanently disabled Generate Signal button. The control remains disabled unless the selected market is verified open, a provider and evaluator are callable, and a signal-ready teacher strategy is selected.
- The signal session still validates each live sample throughout the full selected 5/10/15-minute window. Any stale, OTC, changed-instrument, or disconnected feed returns NO_SIGNAL.
- The app displays a generated CALL/PUT as a manual decision only; it does not place orders or automatically submit trades.
- Removed the obsolete duplicate, permanently disabled Generate Signal panel.
- Paper-trade settlement now rejects future-dated settlement timestamps.
- Regression coverage added for future settlement rejection and the primary signal UI readiness gates.

GitHub Actions run #1272 passed compilation and all **472 unit tests**. This verifies code and mocked test paths only; it does not activate Quotex, approve a data provider, approve teacher strategies, or establish trading performance. PR #10 remains open pending the wider project audit; do not merge it separately before the agreed integration review.
