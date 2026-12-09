# Timed Signal Generation Workflow

## User flow
1. User selects an analysis window: **5, 10, or 15 minutes**.
2. User presses **Generate Signal**.
3. The app shows a live countdown/progress state and samples the selected live
   Binary Options instrument throughout the full window.
4. At the end, a window-level strategy evaluator analyzes the collected candles
   against approved teacher rules and their reviewed evidence.
5. The result is **CALL**, **PUT**, or **NO TRADE** (internally represented as
   `NO_SIGNAL` when no valid decision is justified), with instrument, entry,
   approved expiry, timestamp, and explanation.

## Non-negotiable gates
- Live Binary Options only; OTC and legacy Forex records are rejected.
- Every quote/candle sample must be fresh, timestamped, explicitly open, and
  sourced from a trusted configured provider.
- Only a human-approved, source-evidenced strategy with reviewed chart frames,
  entry conditions, and expiry may reach the evaluator.
- The evaluator must be implemented and tested against approved strategy
  examples before enabling the UI button.
- If data becomes unavailable, stale, closed, or OTC at any point, the session
  ends with **NO TRADE**. Never fill the selected time with simulated data.
- Provider, platform, instrument, and candle interval must remain unchanged;
  every quote timestamp must advance. A repeated quote or feed/instrument switch
  aborts the session rather than being counted as new analysis.
- No automatic broker login, order placement, or real-money execution.

## Implementation status
`signal_session.py` implements the timed collection boundary and accepts only
5/10/15-minute windows. It evaluates only after the full window. It is covered
by unit tests for invalid windows, missing dependencies, OTC rejection,
full-window timing, repeated quotes, feed changes, and provider disconnects.

`get_signal_ready_strategies()` now exposes only records that are separately
approved for signal use, with confirmed live Binary Options source metadata,
human-reviewed entry/expiry/audio/chart evidence, and existing chart files.
The app displays the count of these records.

The real provider and a strategy-specific window evaluator are not configured.
Therefore the app must keep signal generation disabled until both are connected
and validated. The UI should not pretend that a countdown or signal is running
while those dependencies are absent. The current 42-minute lesson observations
remain pending and do not count as signal-ready strategies.
