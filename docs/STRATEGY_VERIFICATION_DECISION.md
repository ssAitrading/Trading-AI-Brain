# Failed-support-breakdown / reclaim CALL — verification decision

## Decision

**Strategy-definition status: VERIFIED.**  
**Historical performance status: NOT VERIFIED.**  
**Live signal-engine approval: NO.**

These statuses are deliberately separate. The teacher's setup has been captured as a reusable learning rule; this does not claim that it is profitable or safe to issue live binary-options signals.

## Teacher rule recorded

1. A visible support zone is identified.
2. A seller candle closes below that zone.
3. A buyer candle reclaims upward through the same zone.
4. The next seller candle closes back inside the original zone.
5. The teacher takes CALL after that confirmation candle closes. The first available platform quote after the close is the execution point. The exact tick/price is not established by the source clip.
6. The demonstrated chart timeframe and expiry are both one minute.

The source example is at 00:31:15–00:32:20 in the teacher video. The user's review of the original audio, transcript and chart, and the user's review of all 24 lesson candidate clips, are recorded as user-reported evidence.

## Independent historical scan

GitHub Actions downloaded 2025 one-minute Dukascopy Forex OHLC history (OTC excluded) and ran the frozen three-candle scanner on three pairs.

| Pair | One-minute bars | Candidates | Up-close proxies | Down-close proxies |
|---|---:|---:|---:|---:|
| EURUSD | 442,318 | 14 | 7 | 7 |
| GBPUSD | 442,315 | 13 | 4 | 9 |
| USDJPY | 442,319 | 25 | 13 | 12 |
| **Total** | **1,326,952** | **52** | **24** | **28** |

The aggregate upward-close proxy rate is 46.15%. This is not a Quotex win rate and not a profitability estimate. The scanner approximates support with confirmed historical swing lows; those may differ from a teacher-drawn zone. Outcomes use the next one-minute candle's OHLC, not broker ticks or binary-option settlement.

## What passed

- Scanner unit tests passed in GitHub Actions.
- Independent one-minute history downloaded and scanned successfully.
- Candidate chart windows were generated for all 52 candidates.
- The source pattern, direction, chart timeframe and expiry are recorded separately from unproven execution-price details.

## What remains blocked

- Quotex-compatible historical ticks and actual binary-option settlement prices.
- Actual payout/return data for the relevant asset and time.
- Validation that the swing-low support approximation matches the teacher's discretionary support-zone selection.
- Quotex live quote integration; the project currently keeps Quotex live signals disabled.

## Operating rule

The strategy may be retained as a **verified teacher-learning rule**. It must remain **disabled for live signal generation** until platform-compatible quote/settlement and payout validation is completed. Do not relabel the 46.15% Forex OHLC proxy as a Quotex win rate.
