# Step 4 — Binary Options Backtest Engine Specification

**Status:** Design only; not an executable trading system.
**Scope:** Historical live Binary Options research only. OTC is prohibited.

## Purpose

Replay historical platform-compatible Binary Options data chronologically and evaluate only a versioned, human-approved teacher strategy. The engine must not invent missing rules or execution assumptions.

## Required input

Each dataset must preserve:
- platform, exact instrument, and explicit non-OTC status;
- timestamp, timezone, timeframe, and quote source;
- OHLC/tick data and data-quality metadata;
- contract expiry and payout/return terms for the tested trade;
- source licence and permitted-use record.

A generic Forex feed is not a substitute for the broker/platform quote stream.

## Required strategy specification

A testable strategy must explicitly define:
- setup/context and timeframe;
- CALL/PUT decision condition;
- entry timing and reference price;
- expiry duration and its source;
- confirmations and invalidation;
- platform/instrument applicability;
- any payout assumptions used in the result.

Missing fields remain pending; the engine must not fill them by inference.

## Non-goals

The engine will not:
- ingest OTC data;
- connect to broker accounts or private sessions;
- place orders or execute trades;
- treat teacher commentary or unreviewed observations as approved rules;
- infer intrabar paths from OHLC bars;
- claim profitability from a small or selected sample.

## Validation

Use chronological splits, prevent look-ahead leakage, model platform-specific expiry/payout mechanics, report sample size and uncertainty, and preserve the exact rule/data version used for each result. Historical data acquisition is deferred until the backtesting stage and requires an explicit owner handoff.
