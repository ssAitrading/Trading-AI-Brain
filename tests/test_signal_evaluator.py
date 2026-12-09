import os
import sys
import types
import unittest
from unittest.mock import patch

from signal_evaluator import load_signal_evaluator


class SignalEvaluatorLoaderTests(unittest.TestCase):
    def test_missing_configuration_uses_builtin_structured_evaluator(self):
        with patch.dict(os.environ, {}, clear=True):
            evaluator, message = load_signal_evaluator()
        self.assertTrue(callable(evaluator))
        self.assertEqual(evaluator.__name__, "evaluate_approved_window")
        self.assertIn("structured", message)

    def test_invalid_spec_is_rejected(self):
        for spec in ("", "bad-spec", ":evaluate", "module:", "module:bad-name"):
            with self.subTest(spec=spec):
                evaluator, _ = load_signal_evaluator(spec)
                self.assertIsNone(evaluator)

    def test_loads_callable_without_executing_it(self):
        module = types.ModuleType("test_strategy_evaluator_adapter")
        calls = []
        def evaluate(snapshots, strategy):
            calls.append((snapshots, strategy))
            return {"direction": "CALL"}
        module.evaluate = evaluate
        with patch.dict(sys.modules, {"test_strategy_evaluator_adapter": module}):
            evaluator, message = load_signal_evaluator(
                "test_strategy_evaluator_adapter:evaluate"
            )
        self.assertIs(evaluator, evaluate)
        self.assertIn("output validation", message)
        self.assertEqual(calls, [])

    def test_non_callable_fails_closed(self):
        module = types.ModuleType("test_strategy_evaluator_not_callable")
        module.evaluate = "not callable"
        with patch.dict(sys.modules, {"test_strategy_evaluator_not_callable": module}):
            evaluator, message = load_signal_evaluator(
                "test_strategy_evaluator_not_callable:evaluate"
            )
        self.assertIsNone(evaluator)
        self.assertIn("not callable", message)

    def test_import_failure_fails_closed(self):
        evaluator, message = load_signal_evaluator(
            "module_that_does_not_exist_for_signal_test:evaluate"
        )
        self.assertIsNone(evaluator)
        self.assertIn("could not be loaded", message)


if __name__ == "__main__":
    unittest.main()
