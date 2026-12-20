# Live provider and strategy evaluator integration contract

This project ships with **no enabled market-data provider**. Trading AI Brain
is a Binary Options signal system, not a Forex-trading bot: normal live Forex
currency pairs are the underlying instruments, and OTC is prohibited. The
built-in deterministic evaluator supports only the narrow structured rule
format in `docs/STRUCTURED_SIGNAL_LOGIC.md`; it never interprets free-text
teacher rules. Do not replace the missing platform-compatible feed with Yahoo
Finance, random candles, demo data, inferred market-open status, or OTC quotes.

## Live quote provider

The application loads only the adapter for the selected platform. Configure
adapters using the plural environment variable
`TRADING_AI_LIVE_PROVIDERS`, whose value is a JSON object mapping exact
supported platform display names to `python.module:callable` paths:

```json
{
  "Pocket Option": "my_feeds.pocket_option:fetch_snapshot",
  "Binomo": "my_feeds.binomo:fetch_snapshot",
  "Olymp Trade": "my_feeds.olymp_trade:fetch_snapshot",
  "IQ Option": "my_feeds.iq_option:fetch_snapshot"
}
```

These are illustrative adapter names only; no adapters are included or enabled
by default. Quotex is disabled and must not be added as a workaround. See
`docs/MULTI_PLATFORM_DAILY_SELECTION.md` for the current platform/compliance
boundary.

Each configured callable takes no arguments and returns one dictionary per
call with:

- `market_type`: exactly `binary_options_live`
- `is_otc`: exactly `False`
- `market_open`: exactly `True` for an open instrument (or `False` only
  when the platform explicitly confirms closure)
- `provider`: non-empty source name
- `platform`: the exact selected supported platform identifier
- `instrument`: exact normal live Forex currency-pair identifier
- `timestamp`: timezone-aware ISO-8601 or Unix timestamp for the latest quote
- `candle_interval_seconds`: 60, 300, or 900
- `candles`: ordered list of timestamped OHLC dictionaries

Every OHLC candle requires positive finite `open`, `high`, `low`, and
`close` values, with consistent high/low bounds. The quote must be fresh.
The session rejects stale/repeated quote timestamps, source/instrument changes,
closed markets, unknown status, and OTC at runtime.

The adapter must use a supported, authorized data interface for the selected
platform. Do not scrape private endpoints, bypass authentication, or claim
that a platform's displayed price is an independently verified quote.

## Teacher strategy evaluator

The built-in evaluator is loaded by default and supports only the structured
OHLC conditions documented in `docs/STRUCTURED_SIGNAL_LOGIC.md`. A different
separately tested evaluator may be configured using:

`TRADING_AI_SIGNAL_EVALUATOR=your_package.your_module:evaluate_window`

The callable signature is `evaluate_window(snapshots, approved_strategy)`.
It receives the complete immutable tuple of live snapshots collected during
the selected 5/10/15-minute analysis window and the approved strategy payload.
It must return a dictionary containing:

- `direction`: exactly `CALL` or `PUT`
- `entry_price`: positive finite price from the observed live data
- `expiry_seconds`: exactly the expiry explicitly approved in the source rule
- `reason`: concise explanation tied to the approved rule and observed candles

It must return no direction when any explicit rule condition is not met,
evidence is ambiguous, confirmations are absent, the source scope is unclear,
or the market data is insufficient. It must not infer conditions from vague
free text or create a new trading rule. The signal engine independently checks
the source lesson approval, human review, chart evidence, market scope, and
expiry before accepting CALL/PUT.

## Current readiness

The platform-specific provider adapters are loader-tested and fail closed when
absent. The built-in evaluator is unit-tested but cannot produce a signal unless
an approved strategy contains reviewed structured logic. This does **not** mean
the full system is operational. The Generate Signal button remains disabled
until a permitted live provider is integrated, approved signal-ready teacher
rules exist, and end-to-end testing is complete. No broker orders are ever
placed by this workflow.
