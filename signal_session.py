"""Timed, fail-closed signal analysis sessions for live Binary Options.

A selected 5/10/15-minute window is fully observed before the window evaluator
can emit CALL/PUT. This module never connects to a broker or places an order.
"""
import math

from market_data import LiveMarketUnavailable, validate_live_snapshot
from signal_engine import generate_signal

ALLOWED_ANALYSIS_MINUTES = (5, 10, 15)


def generate_signal_over_window(
    provider,
    *,
    approved_strategy=None,
    evaluator=None,
    analysis_minutes=5,
    poll_interval_seconds=5,
    monotonic=None,
    sleep=None,
):
    """Collect fresh live snapshots for the chosen window, then evaluate once.

    The evaluator receives (tuple_of_snapshots, approved_strategy). A signal is
    returned only after the entire selected window has elapsed and the existing
    evidence/approval/expiry gates in signal_engine.generate_signal pass.
    """
    import time

    clock = monotonic or time.monotonic
    pause = sleep or time.sleep

    if type(analysis_minutes) is not int or analysis_minutes not in ALLOWED_ANALYSIS_MINUTES:
        return {"status": "NO_SIGNAL", "reason": "Analysis window must be 5, 10, or 15 minutes.",
                "market_type": "binary_options_live"}
    if not callable(provider):
        return {"status": "NO_SIGNAL", "reason": "No trusted live market-data provider is configured.",
                "market_type": "binary_options_live"}
    if not callable(evaluator):
        return {"status": "NO_SIGNAL", "reason": "A tested window evaluator is not configured.",
                "market_type": "binary_options_live"}
    if (isinstance(poll_interval_seconds, bool)
            or not isinstance(poll_interval_seconds, (int, float))
            or not math.isfinite(poll_interval_seconds)
            or poll_interval_seconds <= 0):
        return {"status": "NO_SIGNAL", "reason": "Polling interval must be a positive finite number.",
                "market_type": "binary_options_live"}

    start = clock()
    if isinstance(start, bool) or not isinstance(start, (int, float)) or not math.isfinite(start):
        return {"status": "NO_SIGNAL", "reason": "Monotonic clock returned an invalid value.",
                "market_type": "binary_options_live"}
    deadline = start + analysis_minutes * 60
    snapshots = []
    session_identity = None
    previous_quote_timestamp = None
    while True:
        try:
            snapshot = validate_live_snapshot(provider())
            identity = (
                snapshot["provider"],
                snapshot["platform"].casefold().strip(),
                snapshot["instrument"].casefold().strip(),
                snapshot["candle_interval_seconds"],
            )
            if session_identity is None:
                session_identity = identity
            elif identity != session_identity:
                raise LiveMarketUnavailable(
                    "Market-data source, platform, instrument, or candle interval changed during analysis."
                )
            if (previous_quote_timestamp is not None
                    and snapshot["timestamp"] <= previous_quote_timestamp):
                raise LiveMarketUnavailable(
                    "Live quote timestamps did not advance during analysis."
                )
            previous_quote_timestamp = snapshot["timestamp"]
        except Exception as error:
            return {"status": "NO_SIGNAL", "reason": str(error),
                    "market_type": "binary_options_live",
                    "analysis_window_minutes": analysis_minutes,
                    "samples_collected": len(snapshots)}
        snapshots.append(snapshot)
        current = clock()
        if isinstance(current, bool) or not isinstance(current, (int, float)) or not math.isfinite(current):
            return {"status": "NO_SIGNAL", "reason": "Monotonic clock returned an invalid value.",
                    "market_type": "binary_options_live",
                    "analysis_window_minutes": analysis_minutes,
                    "samples_collected": len(snapshots)}
        remaining = deadline - current
        if remaining <= 0:
            break
        pause(min(float(poll_interval_seconds), remaining))

    result = generate_signal(
        snapshots[-1],
        approved_strategy=approved_strategy,
        evaluator=lambda _latest, strategy: evaluator(tuple(snapshots), strategy),
    )
    result["analysis_window_minutes"] = analysis_minutes
    result["samples_collected"] = len(snapshots)
    return result
