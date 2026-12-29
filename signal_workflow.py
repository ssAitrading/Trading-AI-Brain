"""Safe orchestration between approved strategies and the signal engine.

This module never promotes learning hypotheses. It evaluates only records that
have already passed the database's separate human approval and evidence gates.
"""
from __future__ import annotations

from signal_session import generate_signals_over_window


def _no_signal(reason: str) -> list[dict]:
    return [{"status": "NO_SIGNAL", "reason": reason, "market_type": "binary_options_live"}]


def generate_ready_signals(
    provider,
    evaluator,
    approved_strategies,
    *,
    analysis_minutes=5,
    poll_interval_seconds=5,
    monotonic=None,
    sleep=None,
) -> list[dict]:
    """Observe one full live window, then evaluate only approved strategies."""
    if not callable(provider):
        return _no_signal("No verified platform live-data provider is configured.")
    if not callable(evaluator):
        return _no_signal("No tested strategy evaluator is configured.")
    if not isinstance(approved_strategies, list) or not approved_strategies:
        return _no_signal("No separately approved, evidence-backed strategy is available.")

    results = generate_signals_over_window(
        provider,
        approved_strategies=approved_strategies,
        evaluator=evaluator,
        analysis_minutes=analysis_minutes,
        poll_interval_seconds=poll_interval_seconds,
        monotonic=monotonic,
        sleep=sleep,
    )
    signals = [item for item in results if item.get("status") == "SIGNAL"]
    directions = {item.get("direction") for item in signals}
    if len(directions) > 1:
        return _no_signal("Approved strategies disagree on CALL versus PUT; abstaining.")
    if signals:
        return signals
    return results or _no_signal("No approved strategy matched the observed live-market window.")
