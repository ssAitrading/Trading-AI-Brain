"""Safe orchestration between approved strategies and the signal engine.

This module never promotes learning hypotheses. It evaluates only records that
have already passed the database's separate human approval and evidence gates.
"""
from __future__ import annotations

from signal_engine import generate_signal


def _no_signal(reason: str) -> list[dict]:
    return [{"status": "NO_SIGNAL", "reason": reason, "market_type": "binary_options_live"}]


def generate_ready_signals(
    provider,
    evaluator,
    approved_strategies,
) -> list[dict]:
    """Fetch one fresh snapshot and evaluate only explicitly signal-ready records."""
    if not callable(provider):
        return _no_signal("No verified platform live-data provider is configured.")
    if not callable(evaluator):
        return _no_signal("No tested strategy evaluator is configured.")
    if not isinstance(approved_strategies, list) or not approved_strategies:
        return _no_signal("No separately approved, evidence-backed strategy is available.")
    try:
        snapshot = provider()
    except Exception as error:
        return _no_signal("Live provider failed safely: " + str(error))
    if not isinstance(snapshot, dict):
        return _no_signal("Live provider returned no valid market snapshot.")
    results = []
    for record in approved_strategies:
        results.append(
            generate_signal(
                snapshot,
                approved_strategy=record,
                # The built-in evaluator contract consumes a window of snapshots.
                evaluator=lambda current, strategy: evaluator((current,), strategy),
            )
        )

    signals = [item for item in results if item.get("status") == "SIGNAL"]
    directions = {item.get("direction") for item in signals}
    if len(directions) > 1:
        return _no_signal("Approved strategies disagree on CALL versus PUT; abstaining.")
    if signals:
        return signals
    return results or _no_signal("No approved strategy matched the current market.")
