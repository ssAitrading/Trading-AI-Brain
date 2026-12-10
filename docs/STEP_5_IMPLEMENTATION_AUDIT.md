# Step 5 — Demo and Paper Trading

**Status:** Paper-trading core implementation in progress. No real-money or broker execution.

## Scope and safety

- Binary Options only; only explicitly confirmed live, non-OTC instruments.
- No broker login, order placement, account balance access, or real-money funds.
- Paper entries require an upstream validated SIGNAL, explicit source-evidence approval, and explicit strategy approval.
- The paper ledger never generates a signal. It only records and resolves a supplied approved signal.
- Stake is fixed and bounded. No martingale, compounding, or stake escalation.
- Payout rate must be supplied as an explicit decimal from 0 to 1; no default payout is invented.
- Outcomes are resolved only after the approved expiry using an externally supplied settlement quote. Missing settlement data leaves a trade pending.
- A tie at the entry price is recorded as PUSH with zero profit/loss. This is a configurable research convention, not a claim about any platform's settlement policy.

## Implemented core

`paper_trading.py` provides a local SQLite paper ledger, duplicate-signal protection, expiry enforcement, fixed-stake outcomes, UTC daily accounting, and hard stops for maximum trades/day, maximum daily paper loss, and consecutive losses. Performance summaries explicitly identify results as non-real-money.

## Remaining acceptance gates

1. Integrate the ledger into the app UI with clear DEMO/PAPER labels and manual review of settlement quotes.
2. Select one platform and validate a permitted, trustworthy live quote/status provider. Do not use simulated candles as live data.
3. Validate platform-specific expiry and tie/payout rules before interpreting paper results.
4. Add end-to-end tests using a controlled provider fixture, then perform a short owner-observed demo session.
5. Do not enable any real live signal workflow while provider, strategy approval, or delivery dependencies are missing.

## Interpretation

Paper results are operational/research evidence only. They do not demonstrate profitability, future performance, or readiness for real-money trading.
