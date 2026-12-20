"""Conservative signal gate for live Binary Options.

A live quote alone is not a strategy. Signal generation remains disabled until
teacher rules are explicitly approved and a tested strategy evaluator is wired in.
"""
import os
import math

from market_data import LiveMarketUnavailable, _is_finite_number, validate_live_snapshot


def _has_reviewed_chart_evidence(source_evidence):
    if not isinstance(source_evidence, dict):
        return False
    attestation = source_evidence.get("review_attestation")
    if not isinstance(attestation, dict) or attestation.get("linked_chart_frames_checked") is not True:
        return False
    frame_paths = set()
    frame_lists = [source_evidence.get("related_frames", [])]
    occurrences = source_evidence.get("occurrences", [])
    if isinstance(occurrences, list):
        frame_lists.extend(
            occurrence.get("related_frames", [])
            for occurrence in occurrences if isinstance(occurrence, dict)
        )
    for frames in frame_lists:
        if not isinstance(frames, list):
            continue
        for frame in frames:
            if isinstance(frame, dict):
                path = frame.get("path")
                if isinstance(path, str) and path.strip():
                    frame_paths.add(path)
    return bool(frame_paths) and all(os.path.isfile(path) for path in frame_paths)


def generate_signal(market_data, *, approved_strategy=None, evaluator=None):
    """Return NO_SIGNAL unless live data, eligible evidence, and evaluator exist."""
    try:
        snapshot = validate_live_snapshot(market_data)
    except (LiveMarketUnavailable, TypeError, ValueError) as error:
        return {"status": "NO_SIGNAL", "reason": str(error),
                "market_type": "binary_options_live"}

    if not isinstance(approved_strategy, dict) or not (
        approved_strategy.get("status") == "approved"
        and approved_strategy.get("source_market_type") == "binary_options_live"
        and approved_strategy.get("source_market_confirmed") is True
        and isinstance(approved_strategy.get("strategy"), dict)
    ):
        return {"status": "NO_SIGNAL",
                "reason": "Strategy record is not approved for the confirmed live Binary Options market.",
                "market_type": "binary_options_live"}
    strategy = approved_strategy["strategy"]
    if not isinstance(strategy, dict) or not (
        strategy.get("market_type") == "binary_options_live"
        and strategy.get("eligible_for_strategy_learning") is True
        and strategy.get("human_verified") is True
        and strategy.get("needs_human_review") is False
        and strategy.get("signal_approved") is True
        and isinstance(strategy.get("signal_approval"), dict)
        and strategy["signal_approval"].get("source_excerpt_reviewed") is True
        and strategy["signal_approval"].get("entry_conditions_reviewed") is True
        and strategy["signal_approval"].get("expiry_reviewed") is True
        and strategy["signal_approval"].get("chart_frames_reviewed") is True
        and strategy["signal_approval"].get("structured_logic_reviewed") is True
        and strategy["signal_approval"].get("approved_for_signal_generation") is True
        and strategy.get("parse_status") in ("explicit_conditional", "explicit_until_then")
        and isinstance(strategy.get("condition"), str)
        and bool(strategy["condition"].strip())
        and isinstance(strategy.get("action"), str)
        and bool(strategy["action"].strip())
        and type(strategy.get("expiry_seconds")) is int
        and strategy["expiry_seconds"] > 0
        and type(strategy.get("source_lesson_id")) is int
        and strategy.get("source_lesson_id") > 0
        and isinstance(strategy.get("source_evidence"), dict)
        and _has_reviewed_chart_evidence(strategy["source_evidence"])
        and strategy["source_evidence"].get("evidence_checked") is True
        and isinstance(strategy["source_evidence"].get("source_excerpt"), str)
        and bool(strategy["source_evidence"]["source_excerpt"].strip())
        and isinstance(strategy["source_evidence"].get("start"), (int, float))
        and isinstance(strategy["source_evidence"].get("end"), (int, float))
        and not isinstance(strategy["source_evidence"].get("start"), bool)
        and not isinstance(strategy["source_evidence"].get("end"), bool)
        and _is_finite_number(strategy["source_evidence"]["start"])
        and _is_finite_number(strategy["source_evidence"]["end"])
        and strategy["source_evidence"]["start"] < strategy["source_evidence"]["end"]
    ):
        return {"status": "NO_SIGNAL",
                "reason": "No evidence-backed, human-approved live Binary Options strategy is available.",
                "market_type": "binary_options_live"}
    if not callable(evaluator):
        return {"status": "NO_SIGNAL",
                "reason": "A tested strategy evaluator is not configured.",
                "market_type": "binary_options_live"}
    try:
        result = evaluator(snapshot, strategy)
    except Exception as error:
        return {"status": "NO_SIGNAL",
                "reason": "Strategy evaluation failed safely: " + str(error),
                "market_type": "binary_options_live"}
    if not isinstance(result, dict) or result.get("direction") not in ("CALL", "PUT"):
        return {"status": "NO_SIGNAL",
                "reason": "Strategy evaluator returned no valid CALL/PUT decision.",
                "market_type": "binary_options_live"}
    reviewed_logic = strategy.get("signal_logic")
    conditions = reviewed_logic.get("conditions") if isinstance(reviewed_logic, dict) else None
    allowed_fields = {
        "latest.open", "latest.high", "latest.low", "latest.close",
        "previous.open", "previous.high", "previous.low", "previous.close",
    }
    valid_conditions = isinstance(conditions, list) and 1 <= len(conditions) <= 5
    if valid_conditions:
        for item in conditions:
            if not isinstance(item, dict) or set(item) != {"left", "operator", "right"}:
                valid_conditions = False
                break
            left = item.get("left")
            operator = item.get("operator")
            if (not isinstance(left, str) or left not in allowed_fields
                    or not isinstance(operator, str)
                    or operator not in ("gt", "gte", "lt", "lte", "eq")):
                valid_conditions = False
                break
            right = item.get("right")
            if isinstance(right, dict):
                right_field = right.get("field")
                if (set(right) != {"field"} or not isinstance(right_field, str)
                        or right_field not in allowed_fields):
                    valid_conditions = False
                    break
            elif not (_is_finite_number(right) and right > 0):
                valid_conditions = False
                break
    if (not isinstance(reviewed_logic, dict)
            or type(reviewed_logic.get("version")) is not int
            or reviewed_logic.get("version") != 1
            or reviewed_logic.get("direction") not in ("CALL", "PUT")
            or not valid_conditions
            or result.get("direction") != reviewed_logic.get("direction")):
        return {"status": "NO_SIGNAL",
                "reason": "Evaluator direction does not match the explicitly reviewed structured strategy logic.",
                "market_type": "binary_options_live"}
    expiry = result.get("expiry_seconds")
    entry = result.get("entry_price")
    if (isinstance(expiry, bool) or not isinstance(expiry, int) or expiry <= 0
            or expiry != strategy["expiry_seconds"]):
        return {"status": "NO_SIGNAL",
                "reason": "Signal expiry is missing, invalid, or differs from the human-approved strategy expiry.",
                "market_type": "binary_options_live"}
    if not _is_finite_number(entry) or entry <= 0:
        return {"status": "NO_SIGNAL",
                "reason": "Signal is missing a valid positive finite entry price.",
                "market_type": "binary_options_live"}
    latest_close = snapshot["candles"][-1]["close"]
    if not math.isclose(entry, latest_close, rel_tol=1e-9, abs_tol=1e-12):
        return {"status": "NO_SIGNAL",
                "reason": "Evaluator entry price does not match the latest validated live candle close.",
                "market_type": "binary_options_live"}
    return {
        "status": "SIGNAL",
        "direction": result["direction"],
        "reason": result.get("reason", ""),
        "market_type": "binary_options_live",
        "platform": snapshot["platform"],
        "instrument": snapshot["instrument"],
        "entry_price": entry,
        "expiry_seconds": expiry,
        "timestamp": snapshot["timestamp"].isoformat(),
        "is_otc": False,
        "source_evidence_approved": True,
        "strategy_approved": True,
    }


if __name__ == "__main__":
    print("Signal Engine: fail-closed; no live provider or approved evaluator configured.")
