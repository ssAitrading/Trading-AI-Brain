"""Deterministic evaluator for explicitly human-approved structured rules.

This evaluator deliberately ignores natural-language condition/action text. A
strategy must carry a reviewed signal_logic object using this narrow schema.
Unsupported or ambiguous logic always produces no signal.
"""


def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value == value and abs(value) != float("inf"))


def _resolve(reference, candles):
    if not isinstance(reference, str) or "." not in reference:
        raise ValueError("Condition references must use candle.field notation.")
    candle_name, field = reference.split(".", 1)
    if candle_name not in ("latest", "previous") or field not in (
        "open", "high", "low", "close"
    ):
        raise ValueError("Unsupported candle field reference.")
    index = -1 if candle_name == "latest" else -2
    if len(candles) < abs(index):
        raise ValueError("Not enough candles for the approved condition.")
    value = candles[index].get(field)
    if not _number(value):
        raise ValueError("Candle condition contains a non-numeric value.")
    return value


def evaluate_approved_window(snapshots, strategy):
    """Evaluate only explicit, reviewed OHLC comparisons; never infer free text.

    Required strategy.signal_logic:
      {
        "version": 1,
        "direction": "CALL" | "PUT",
        "conditions": [
          {"left": "latest.close", "operator": "gt",
           "right": {"field": "previous.high"}}
        ]
      }
    All conditions must pass. The direction and conditions must have been
    separately reviewed and stored in the approved strategy record.
    """
    if not isinstance(snapshots, (tuple, list)) or not snapshots:
        return {"direction": "NO_TRADE", "reason": "No analysis snapshots."}
    strategy = strategy if isinstance(strategy, dict) else {}
    logic = strategy.get("signal_logic")
    if (not isinstance(logic, dict) or type(logic.get("version")) is not int
            or logic.get("version") != 1):
        return {"direction": "NO_TRADE",
                "reason": "No supported, human-approved structured signal logic."}
    direction = logic.get("direction")
    conditions = logic.get("conditions")
    if (direction not in ("CALL", "PUT") or not isinstance(conditions, list)
            or not 1 <= len(conditions) <= 5):
        return {"direction": "NO_TRADE",
                "reason": "Structured rule direction or conditions are missing."}

    candles = snapshots[-1].get("candles") if isinstance(snapshots[-1], dict) else None
    if (not isinstance(candles, list) or len(candles) < 2
            or any(not isinstance(candle, dict) for candle in candles)):
        return {"direction": "NO_TRADE", "reason": "At least two validated candles are required."}

    comparisons = {"gt": lambda a, b: a > b,
                   "gte": lambda a, b: a >= b,
                   "lt": lambda a, b: a < b,
                   "lte": lambda a, b: a <= b,
                   "eq": lambda a, b: a == b}
    passed = []
    try:
        for condition in conditions:
            if not isinstance(condition, dict):
                raise ValueError("Malformed structured condition.")
            operator = condition.get("operator")
            compare = comparisons.get(operator)
            if compare is None:
                raise ValueError("Unsupported structured comparison operator.")
            left = _resolve(condition.get("left"), candles)
            right_spec = condition.get("right")
            if isinstance(right_spec, dict) and set(right_spec) == {"field"}:
                right = _resolve(right_spec["field"], candles)
            elif _number(right_spec) and right_spec > 0:
                right = right_spec
            else:
                raise ValueError("Condition right side must be a number or candle field.")
            passed.append(compare(left, right))
    except (ValueError, TypeError, IndexError, AttributeError) as error:
        return {"direction": "NO_TRADE", "reason": str(error)}

    if not all(passed):
        return {"direction": "NO_TRADE",
                "reason": "One or more explicitly approved candle conditions were not met."}
    entry_price = candles[-1].get("close")
    if not _number(entry_price) or entry_price <= 0:
        return {"direction": "NO_TRADE", "reason": "Latest close is not a valid entry price."}
    expiry = strategy.get("expiry_seconds")
    if type(expiry) is not int or expiry <= 0:
        return {"direction": "NO_TRADE", "reason": "Approved strategy expiry is invalid."}
    return {
        "direction": direction,
        "entry_price": entry_price,
        "expiry_seconds": expiry,
        "reason": f"All {len(passed)} explicitly approved OHLC conditions passed.",
    }
