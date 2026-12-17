import unittest

from structured_signal_evaluator import evaluate_approved_window


class StructuredSignalEvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.snapshots = ({
            "candles": [
                {"open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1},
                {"open": 1.1, "high": 1.4, "low": 1.0, "close": 1.3},
            ]
        },)
        self.strategy = {
            "expiry_seconds": 60,
            "signal_logic": {
                "version": 1,
                "direction": "CALL",
                "conditions": [
                    {"left": "latest.close", "operator": "gt",
                     "right": {"field": "previous.close"}},
                    {"left": "latest.high", "operator": "gte", "right": 1.4},
                ],
            },
        }

    def test_all_approved_conditions_produce_call(self):
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "CALL")
        self.assertEqual(result["entry_price"], 1.3)
        self.assertEqual(result["expiry_seconds"], 60)

    def test_failed_condition_returns_no_trade(self):
        self.strategy["signal_logic"]["conditions"][0]["right"] = 2.0
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_free_text_only_is_never_interpreted(self):
        result = evaluate_approved_window(self.snapshots, {
            "condition": "Buy when price rises",
            "action": "CALL",
            "expiry_seconds": 60,
        })
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_unsupported_operator_fails_closed(self):
        self.strategy["signal_logic"]["conditions"][0]["operator"] = "execute"
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_invalid_field_reference_fails_closed(self):
        self.strategy["signal_logic"]["conditions"][0]["left"] = "latest.account_balance"
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_boolean_numeric_value_is_rejected(self):
        self.strategy["signal_logic"]["conditions"][0]["right"] = True
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_no_candles_returns_no_trade(self):
        result = evaluate_approved_window(({"candles": []},), self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_unknown_logic_version_returns_no_trade(self):
        self.strategy["signal_logic"]["version"] = 2
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_boolean_logic_version_is_rejected(self):
        self.strategy["signal_logic"]["version"] = True
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_malformed_candle_fails_closed_without_exception(self):
        malformed = ({"candles": [None, {"open": 1.1, "high": 1.4,
                                         "low": 1.0, "close": 1.3}]},)
        result = evaluate_approved_window(malformed, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")

    def test_more_than_five_conditions_are_rejected(self):
        self.strategy["signal_logic"]["conditions"] = [
            {"left": "latest.close", "operator": "gt", "right": 0.5}
        ] * 6
        result = evaluate_approved_window(self.snapshots, self.strategy)
        self.assertEqual(result["direction"], "NO_TRADE")


if __name__ == "__main__":
    unittest.main()
