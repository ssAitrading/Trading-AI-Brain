"""Explicit adapter loader for a teacher-rule window evaluator.

This module does not interpret free-text rules or invent trading conditions.
A configured evaluator must be an independently tested callable implementing
the documented contract. signal_engine rechecks human approval and evidence.
"""
import importlib
import os


def load_signal_evaluator(spec=None):
    """Load 'python.module:callable'; never fall back to a heuristic evaluator."""
    configured = spec if spec is not None else os.environ.get(
        "TRADING_AI_SIGNAL_EVALUATOR", ""
    )
    if spec is None and not configured.strip():
        from structured_signal_evaluator import evaluate_approved_window
        return evaluate_approved_window, (
            "Built-in deterministic evaluator loaded; only explicit structured "
            "human-approved candle conditions are supported."
        )
    if not isinstance(configured, str) or not configured.strip():
        return None, "Evaluator setting must use python.module:callable format."
    configured = configured.strip()
    if configured.count(":") != 1:
        return None, "Evaluator setting must use python.module:callable format."
    module_name, callable_name = (part.strip() for part in configured.split(":", 1))
    if not module_name or not callable_name or not all(
        part.isidentifier() for part in module_name.split(".")
    ) or not callable_name.isidentifier():
        return None, "Evaluator setting contains an invalid module or callable name."
    try:
        module = importlib.import_module(module_name)
        evaluator = getattr(module, callable_name, None)
    except Exception as error:
        return None, "Configured evaluator could not be loaded: " + str(error)
    if not callable(evaluator):
        return None, "Configured evaluator is not callable."
    return evaluator, (
        "Evaluator adapter loaded; it must still pass signal-engine approval "
        "and output validation."
    )
