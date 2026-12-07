# Step 4 — Rule Eligibility Register

**Status:** Initial evidence audit complete; no strategy is currently eligible for executable backtesting.  
**Branch:** `step-4-historical-backtesting`  
**Source baseline:** Accepted Step 3 records and human-review evidence, as recorded in `docs/STEP_3_COMPLETION_READINESS.md`.  
**Scope:** Personal historical non-OTC Forex research only. No OTC, live orders, broker connection, or real-money execution.

## 1. Purpose

This register separates reviewed observations from fully specified, testable trading rules. Step 3 acceptance confirms the learning software and evidence-review workflow; it does not mean that any observation is an executable strategy.

A record may enter a backtest only after the project owner has explicitly approved a complete, versioned rule and its trade model. The engine must not fill gaps by guessing.

## 2. Reviewed observations currently available

The accepted Step 3 evidence records three observations. Their summaries below preserve their limited meaning; they are not entry signals.

| Observation | Human-reviewed meaning | What it does not establish |
|---|---|---|
| Large-wick level | When a notably large wick is observed, mark a corresponding chart level. | A numerical definition of “large”; exact level-placement formula; touch/break rules; direction; entry; exit; holding period; risk. |
| Candle closes within prior wick/range | After a red candle forms a wick, the next candle closes back inside its range. | Whether this is a valid setup in all contexts; exact candle selection; direction; required confirmation; entry timing; expiry/exit; invalidation. |
| Compare two candles | Compare the candles' highs, lows, and bodies separately. | A measurable comparison threshold; how the comparison determines buyer/seller control; required sequence; direction; entry; exit; risk. |

These summaries are human-confirmed semantic observations. They are not verbatim transcript references and do not supply missing strategy parameters. Record 4 remains rejected and is excluded.

## 3. Mandatory eligibility fields

Before a rule can be marked `BACKTEST_ELIGIBLE`, its reviewed specification must define all fields required by the chosen market/trade model:

1. **Evidence and approval:** source lesson, exact evidence span, chart evidence where relevant, reviewer decision, rule ID and immutable version.
2. **Market scope:** normal Forex only; permitted symbols/sessions; OTC explicitly excluded.
3. **Context:** required timeframe(s), candle definitions, level/zone construction, and when each value becomes available.
4. **Setup:** objective, reproducible conditions with measurable thresholds; no subjective terms left undefined.
5. **Confirmation:** exact confirmation event and candle-close requirement, or an explicit statement that no confirmation is required.
6. **Direction and decision time:** how Buy/Sell/No-signal is determined and the timestamp at which the decision is knowable.
7. **Entry model:** instrument/contract model, order type or observation price, earliest eligible entry time, and fill assumptions.
8. **Exit model:** fixed holding/expiry, stop/target, reversal exit, or other explicit exit rule; no assumed default.
9. **Risk and costs:** position sizing if applicable, spread/bid-ask basis, slippage, fees, and any payout/settlement rule required by the selected instrument.
10. **Invalidation and ambiguity:** conditions that cancel the setup, missing-data handling, and intrabar OHLC ambiguity policy.
11. **Validation plan:** symbols/timeframes, chronological development and holdout periods, and criteria fixed before viewing holdout results.

A field that does not apply must be explicitly marked `NOT_APPLICABLE` with a reason. A missing required field remains unknown.

## 4. Stable eligibility outcomes

- `OBSERVATION_ONLY` — reviewed evidence describes a market/candle observation but not a complete trading rule.
- `PENDING_HUMAN_SPECIFICATION` — the owner must clarify a concept, threshold, sequence, or rule condition.
- `NOT_TESTABLE_INCOMPLETE_RULE` — one or more required rule/trade-model fields are missing.
- `BACKTEST_ELIGIBLE` — all required fields are complete, reviewed, approved, versioned, and compatible with the selected dataset and trade model.
- `REJECTED` — the evidence/rule was rejected and must not be evaluated.

The default for uncertain or incomplete records is not testable, never an inferred trade.

## 5. Current eligibility decision

| Record | Current status | Backtest decision |
|---|---|---|
| Large-wick level observation | Approved observation | `OBSERVATION_ONLY` |
| Candle closes within prior wick/range observation | Approved observation | `OBSERVATION_ONLY` |
| Two-candle high/low/body comparison | Approved observation | `OBSERVATION_ONLY` |
| Record 4 | Rejected | `REJECTED` |

**Eligible executable rules: 0.**  
**Eligible trade models: 0.**

Therefore Point 3 is **not complete**. This initial audit is complete, but a rule cannot become eligible until the project owner supplies or confirms the missing strategy semantics and explicitly approves the complete specification. Do not run a performance backtest on these observations.

## 6. Next owner decisions (only when a specific rule is being formalized)

For each candidate, ask focused questions about the teacher's exact meaning rather than presenting guessed defaults. Record the answer, evidence source, and any remaining uncertainty. Do not require the owner to define every strategy concept at once.

If a chosen trade model is not yet established, keep the result at observation/pattern-research level. Do not assume binary-options expiry, payout, spot-Forex execution, or any other instrument model.

## 7. Relationship to engine implementation

This register is a specification and eligibility gate, not a trading engine. Engine implementation remains blocked until:
- Point 1 has a lawful provider and validated sample;
- Point 2 has a verified normalized data schema;
- Point 3 has at least one complete, owner-approved rule and explicit trade model.

The backtest must retain the rule version and source evidence used for every decision. A later edit creates a new version and must not silently rewrite earlier results.
