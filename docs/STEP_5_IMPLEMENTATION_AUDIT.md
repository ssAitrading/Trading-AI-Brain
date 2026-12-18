# Step 5 — Demo and Paper Trading

**Current status (December 17, 2026):** The local paper-trading ledger and
read-only app status panels exist, and the repository's lesson-learning test
workflow passes on PR #12. Step 5 is **not operationally complete**. No trusted
platform-compatible live quote/status provider is configured, no teacher
strategy is currently approved for signal generation, and the Generate Signal
button remains disabled. No real-money trading or broker execution exists.

## Product scope and safety

- Trading AI Brain is a **Binary Options signal system**, not a Forex-trading
  bot. Normal live Forex currency pairs are the underlying instruments only.
- OTC and non-Forex instruments are prohibited.
- No broker login, private session token, account balance access, order
  placement, or real-money execution is implemented.
- Only an upstream validated live Binary Options SIGNAL with explicit
  source-evidence and strategy approval can enter the paper ledger.
- The paper ledger records and settles supplied signals; it does not create
  signals or approve strategies.
- Stake is fixed and bounded. No martingale, compounding, or stake escalation.
- Payout rate must be explicitly supplied as a decimal from 0 to 1; no default
  payout is invented.
- Outcomes are resolved only after the approved expiry using an externally
  supplied settlement quote with source/reference provenance and explicit
  verification. Missing settlement data leaves a trade pending.
- A tie at the entry price is recorded as PUSH with zero profit/loss. This is a
  research convention, not a claim about any platform's settlement policy.

## Implemented paper ledger

`paper_trading.py` provides a local SQLite paper ledger, duplicate-signal
protection, expiry enforcement, fixed-stake outcomes, UTC daily accounting,
and hard stops for maximum trades/day, maximum daily paper loss, and
consecutive losses. Admission is atomic under a SQLite write lock. The ledger
validates platform/instrument identity and Forex pairs, records settlement
source/reference/verification fields, and migrates older ledger schemas.
Performance summaries explicitly identify results as non-real-money.

These unit-tested mechanics do not prove that a live provider, strategy, or
end-to-end signal workflow is operational.

## Provider status

No platform-compatible live Binary Options quote/status provider is currently
configured or approved. The optional `twelve_data_reference.py` integration is
an independent Forex reference feed only. It does not prove a Binary Options
platform's exact price, instrument availability, open status, or OTC status,
and it is not connected to signal generation or paper-trade intake. Do not
substitute generic Forex candles, demo data, inferred market status, or OTC
quotes for a platform-compatible live source.

## Platform selection and Quotex compliance gate

The current code supports selection of Pocket Option, Binomo, Olymp Trade,
and IQ Option identifiers, but a selectable identifier does not mean a working
provider exists for that platform.

Quotex is **disabled and excluded from provider loading, live-market
validation, signal generation, and paper-ledger intake**. The repository's
compliance review records that Quotex's platform guide prohibits automated
trading software or bots and that Pakistan's SECP public warning names QXBroker
(Quotex) as not authorized to operate in Pakistan. The project must not use
reverse-engineered WebSockets, browser automation, scraping, broker
credentials, session cookies, SSIDs, or unofficial connectors as workarounds.
Reconsideration requires current written permission for the exact intended
read-only use and independent clearance of the applicable regulatory position.

Official references recorded for this review:
- Quotex platform guide, Security and Account Restrictions:
  https://blog.quotex.com/qx-academy/quotex-platform-guide/
- SECP press release, April 9, 2025:
  https://www.secp.gov.pk/wp-content/uploads/2025/04/Press-Release-SECP-Cautions-Public-Against-Illegal-Offshore-Trading-and-Investment-Platforms-002.pdf

## Remaining acceptance gates

1. Confirm a permitted platform and a trusted, compatible live quote/status
   provider for that platform. The provider must explicitly identify normal
   Forex pairs, non-OTC status, current quote timestamps, and instrument open
   status.
2. Complete a Binary Options-source teacher-video acceptance run and inspect
   the original audio/transcript and linked chart evidence. Processing a
   Forex-source video is not acceptance of a Binary Options lesson.
3. Complete explicit strategy approval and end-to-end tests connecting the
   approved rule, provider snapshot, timed analysis session, evaluator, signal
   gate, and paper ledger.
4. Validate the selected platform's expiry, settlement, tie, and payout rules
   before interpreting paper results. Never invent provider or payout values.
5. Run the planned 15-day demo/paper practice, record every signal and outcome,
   review losing streaks and failure cases, and improve only with traceable
   evidence. Consider any later real-market evaluation only if the paper
   results and risk controls are satisfactory; profit is not guaranteed.
6. Keep live signals, market-open notifications, and broker integration
   disabled while provider, compliance, strategy, and delivery gates are
   missing.

## Interpretation

Passing unit tests proves only the tested software behaviors. Paper results
are operational/research evidence only; they do not demonstrate profitability,
future performance, tournament readiness, or suitability for real-money use.
