# Step 4 — Backtesting Engine Specification

**Status:** Design specification — not an executable strategy or trading system  
**Branch:** `step-4-historical-backtesting`  
**Scope:** Historical non-OTC Forex research only. No live orders, broker connection, or real-money execution.

## 1. Purpose and non-goals

The engine will replay historical candles in chronological order and evaluate only a versioned rule specification that has been explicitly reviewed and approved by the project owner.

It will not:
- invent missing entry, exit, expiry/holding-period, stop, target, position-size, or payout rules;
- turn Step 3 learning observations or teacher statements into executable rules automatically;
- infer an intrabar price path from OHLC candles;
- download market data, connect to a broker, submit orders, or use real money;
- treat a historical simulation as proof of future profitability.

Until the rule and trade model are complete, the engine must return a clear blocked/not-testable result rather than fabricate trades.

## 2. Time and information contract

Every candle must have a documented timestamp convention and timezone before it can be used. The engine must distinguish:
- **bar start time** — when the interval begins;
- **bar end / availability time** — when the complete OHLC values become knowable;
- **decision time** — when the rule evaluates the information;
- **earliest eligible execution time** — the first time permitted by the approved execution model.

A candle's final High, Low, Close, and derived properties are unavailable before that candle has closed. A rule evaluated on a candle close must not be filled at that same close by default. Any same-close execution requires an explicitly justified and approved model; otherwise the earliest eligible execution is after the close.

Incomplete/latest candles are excluded from close-based decisions. The engine must never use future candles, future-confirmed patterns, later corrections, or future-derived values when evaluating an earlier decision.

## 3. Multi-timeframe alignment

The teacher's described workflow may use a 15-minute (sometimes 5-minute) context and a 1-minute setup. This requires strict availability alignment:
- A 15-minute candle can inform a decision only after its full 15-minute interval has ended and its close is available.
- A 5-minute candle follows the same rule.
- A 1-minute decision may use only higher-timeframe candles whose availability time is at or before that decision time.
- Do not forward-fill a still-forming higher-timeframe candle's final OHLC values into earlier 1-minute rows.
- Record the source timeframe and exact source candle timestamps for every context value used.

The engine must reject ambiguous timezone, bar-boundary, or timestamp conventions rather than silently guessing.

## 4. Deterministic replay model

The eventual implementation should process events in ascending timestamp order. For each event it should:
1. expose only candles whose availability time has passed;
2. evaluate the frozen, approved rule version using that information only;
3. record the decision, including an explicit no-signal outcome;
4. if and only if a complete approved trade model exists, simulate the permitted next action;
5. record all inputs, assumptions, and resulting events in an auditable ledger.

Identical input data, rule version, configuration, and engine version must produce identical output. No random sampling or hidden state is permitted in the core replay path.

## 5. OHLC ambiguity and execution assumptions

OHLC bars do not reveal the order in which High and Low occurred inside a candle. If a hypothetical trade's stop and target are both touched within the same bar, the engine must not choose the favourable sequence. It must either:
- use finer-grained, licensed data that establishes the sequence; or
- apply a pre-approved conservative ambiguity policy and label the result accordingly; or
- mark the outcome unresolved and exclude it from definitive performance totals.

A price touch alone does not prove a limit order was filled. Spread, slippage, fees, latency, and market/session availability must be sourced or explicitly configured and disclosed. If the dataset is mid/derived price only and no defensible bid/ask or execution model exists, the output is pattern-research evidence only—not executable profitability.

## 6. Data integrity requirements

The engine consumes a validated, immutable input snapshot. It must not repair the raw file in place. Duplicate timestamps, non-monotonic rows, malformed OHLC, non-finite values, impossible candle relationships, and unexplained gaps must be rejected or quarantined by the upstream validation layer.

Market closures must not be treated as missing tradable candles. Missing observations must never be silently interpolated or filled with future data. Each run records dataset identity/hash, provider, symbol, timeframe, timezone, price basis, date range, validation report, and any excluded intervals.

## 7. Rule eligibility contract

A rule is eligible only when its approved, versioned specification contains, as applicable:
- source lesson/evidence and review status;
- market and symbol scope (OTC explicitly excluded);
- required timeframe(s) and candle-close conditions;
- measurable setup and confirmation conditions;
- direction and decision timestamp;
- invalidation condition;
- entry and exit semantics;
- holding period/expiry, stop/target, and risk assumptions required by the chosen instrument model;
- explicit handling of ambiguous or missing information.

Unknown fields remain unknown. The engine must return `NOT_TESTABLE_INCOMPLETE_RULE` when required semantics are absent. It must not convert natural-language observations into thresholds by guesswork.

## 8. Required audit record

For every evaluated decision, retain:
- run ID, engine version, rule ID/version, dataset ID/hash;
- symbol, timeframe, decision timestamp and timezone;
- IDs/timestamps of every candle used, including higher-timeframe context;
- signal or no-signal result and concise reason;
- earliest eligible action time and execution assumptions, if applicable;
- costs, outcome, ambiguity/exclusion status, and warnings;
- whether the record is research-only or part of a valid trade simulation.

The run summary must disclose skipped/incomplete candles, data gaps, unresolved outcomes, unsupported assumptions, and all rule/data versions.

## 9. Minimum test fixtures before implementation is accepted

Tests must use small synthetic candles with hand-calculated expected outcomes and cover:
1. A signal cannot see the current candle's final Close before its end time.
2. A signal cannot access the next candle or any future-derived value.
3. A higher-timeframe candle is unavailable until that full interval closes.
4. An incomplete final candle is ignored for close-based rules.
5. Identical inputs/configuration produce identical event ledgers.
6. Duplicate, unordered, malformed, and impossible OHLC rows are rejected or quarantined.
7. A gap is not silently filled and a market closure is not misclassified as a missing bar.
8. Same-bar stop/target ambiguity is not resolved in the favourable direction by assumption.
9. Missing rule semantics block simulation with a stable reason code.
10. The backtest path cannot call broker/live-order functions.

## 10. Implementation gate

This specification is design-only. Coding the executable engine begins only after:
- Point 1 provides a lawful, approved data source and a validated sample;
- Point 2 defines and verifies the normalized candle schema;
- Point 3 supplies at least one complete, human-approved, testable rule and an explicitly chosen trade model.

Until then, the safe deliverable is a reviewed specification and synthetic tests—not a performance report or simulated profitability claim.

## References

- CFA Institute Research Foundation, *Investment Model Validation*: chronological out-of-sample evaluation and limitations of backtests. https://rpc.cfainstitute.org/-/media/documents/article/rf-brief/investment-model-validation.pdf
- SaCaaa, *Backtesting, Forward Testing and Strategy Validation*: information availability, execution assumptions, OHLC ambiguity, and separation of development/validation/test periods. https://www.sacaaa.org/trading/testing-strategies/
