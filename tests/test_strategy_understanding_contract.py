import unittest

from strategy_understanding_contract import (
    evaluate_learning_assessment,
    validate_strategy_dossier,
    StrategyUnderstandingError,
    ASSESSMENT_AXES,
)


def complete_coverage():
    return {
        dimension: {"status": "supported", "claim_ids": ["claim_0001"]}
        for dimension in (
            "identity_and_purpose", "market_context_and_prerequisites",
            "market_behaviour_and_rationale", "chart_setup",
            "direction_and_confirmations", "entry_trigger_and_timing",
            "expiry_and_timeframe", "invalidation_and_failure_conditions",
            "no_trade_conditions", "exceptions_and_variations",
            "positive_examples", "negative_examples",
        )
    }


class StrategyUnderstandingContractTests(unittest.TestCase):
    def _dossier(self):
        return {
            "strategy_id": "teacher_strategy_01",
            "market_type": "binary_options_live",
            "claims": [{
                "dimension": "chart_setup",
                "kind": "teacher_stated",
                "statement": "Wait for the retest before considering entry.",
                "evidence": [{
                    "clip_id": "clip_0001",
                    "source_start_seconds": 125.0,
                    "source_end_seconds": 148.0,
                }],
            }],
        }

    def test_valid_dossier_remains_hypothesis_not_approved(self):
        result = validate_strategy_dossier(self._dossier())
        self.assertTrue(result["valid"])
        self.assertEqual(result["understanding_status"], "evidence_grounded_hypothesis")
        self.assertFalse(result["approved_for_signal_engine"])

    def test_schema_valid_but_incomplete_dossier_is_not_analysis_complete(self):
        result = validate_strategy_dossier(self._dossier())
        self.assertTrue(result["valid"])
        self.assertFalse(result["analysis_complete"])
        self.assertIn("expiry_and_timeframe", result["missing_teacher_supported_dimensions"])
        self.assertEqual(result["teacher_supported_dimensions"], ["chart_setup"])

    def test_model_hypothesis_does_not_count_as_teacher_support(self):
        dossier = self._dossier()
        dossier["claims"][0]["kind"] = "model_hypothesis"
        result = validate_strategy_dossier(dossier)
        self.assertTrue(result["valid"])
        self.assertFalse(result["analysis_complete"])
        self.assertEqual(result["teacher_supported_dimensions"], [])

    def test_rejects_claim_without_clip_timestamps(self):
        dossier = self._dossier()
        dossier["claims"][0]["evidence"] = [{"clip_id": "clip_0001"}]
        with self.assertRaises(StrategyUnderstandingError):
            validate_strategy_dossier(dossier)

    def test_rejects_forex_lesson_relabelled_as_binary_options(self):
        dossier = self._dossier()
        dossier["market_type"] = "forex"
        dossier["signal_scope"] = "binary_options_live"
        with self.assertRaises(StrategyUnderstandingError):
            validate_strategy_dossier(dossier)

    def test_assessment_requires_all_held_out_axes_and_strong_no_trade(self):
        axes = {
            axis: {"held_out_examples": 3, "accuracy": 0.85}
            for axis in ASSESSMENT_AXES
        }
        axes["no_trade"]["accuracy"] = 0.89
        result = evaluate_learning_assessment({
            "uses_held_out_examples": True,
            "examples_used_for_dossier": False,
            "strategy_coverage": complete_coverage(),
            "axes": axes,
        })
        self.assertFalse(result["passed"])
        self.assertIn("below_threshold:no_trade", result["failures"])
        self.assertFalse(result["approved_for_signal_engine"])

    def test_incomplete_or_conflicted_strategy_coverage_blocks_learning_gate(self):
        axes = {
            axis: {"held_out_examples": 5, "accuracy": 0.95}
            for axis in ASSESSMENT_AXES
        }
        for status in ("partial", "missing", "conflicted"):
            coverage = complete_coverage()
            coverage["expiry_and_timeframe"]["status"] = status
            result = evaluate_learning_assessment({
                "uses_held_out_examples": True,
                "examples_used_for_dossier": False,
                "strategy_coverage": coverage,
                "axes": axes,
            })
            self.assertFalse(result["passed"])
            self.assertIn(
                f"incomplete_strategy_coverage:expiry_and_timeframe:{status}",
                result["failures"],
            )

    def test_supported_coverage_without_claim_evidence_does_not_pass(self):
        axes = {
            axis: {"held_out_examples": 5, "accuracy": 0.95}
            for axis in ASSESSMENT_AXES
        }
        coverage = complete_coverage()
        coverage["chart_setup"]["claim_ids"] = []
        result = evaluate_learning_assessment({
            "uses_held_out_examples": True,
            "examples_used_for_dossier": False,
            "strategy_coverage": coverage,
            "axes": axes,
        })
        self.assertFalse(result["passed"])
        self.assertIn(
            "incomplete_strategy_coverage:chart_setup:unsupported_evidence",
            result["failures"],
        )

    def test_complete_assessment_passes_learning_gate_but_not_signal_approval(self):
        axes = {
            axis: {"held_out_examples": 5, "accuracy": 0.9}
            for axis in ASSESSMENT_AXES
        }
        result = evaluate_learning_assessment({
            "uses_held_out_examples": True,
            "examples_used_for_dossier": False,
            "strategy_coverage": complete_coverage(),
            "axes": axes,
        })
        self.assertTrue(result["passed"])
        self.assertEqual(result["learning_status"], "application_assessed")
        self.assertFalse(result["approved_for_signal_engine"])
        self.assertFalse(result["profitability_claim"])


if __name__ == "__main__":
    unittest.main()
