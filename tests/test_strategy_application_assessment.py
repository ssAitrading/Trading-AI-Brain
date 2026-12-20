import unittest

from strategy_application_assessment import score_held_out_cases
from strategy_understanding_contract import StrategyUnderstandingError, LEARNING_COVERAGE_DIMENSIONS


def episode():
    return {
        "strategy_episode_id": "episode-1",
        "market_type": "binary_options_live",
        "source_video_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "clip_ids": ["teaching-clip"],
        "source_clip_spans": [{
            "clip_id": "teaching-clip",
            "source_video_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "source_start_seconds": 0.0,
            "source_end_seconds": 60.0,
        }],
        "understanding_status": "episode_synthesis_hypothesis",
        "coverage": {
            dimension: {"status": "supported", "claim_ids": ["claim_0001"]}
            for dimension in LEARNING_COVERAGE_DIMENSIONS
        },
        "approved_for_signal_engine": False,
        "claims": [{
            "claim_id": "claim_0001",
            "evidence": [{
                "clip_id": "teaching-clip",
                "source_start_seconds": 0.0,
                "source_end_seconds": 20.0,
            }],
        }],
    }


def cases(count=5):
    result = []
    for i in range(count):
        result.append({
            "case_id": f"heldout-{i}",
            "split": "held_out",
            "answer_key_reviewed": True,
            "market_type": "binary_options_live",
            "chart_evidence": [f"chart-{i}.jpg"],
            "source_video_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "source_start_seconds": 100.0 + i * 10,
            "source_end_seconds": 105.0 + i * 10,
            "allowed_evidence_refs": ["claim_0001"],
            "expected": {
                "setup_recognition": True,
                "entry_timing": "after_confirmation",
                "direction": "CALL",
                "invalidation": "level_broken",
                "no_trade": False,
                "evidence_grounded_reasoning": ["claim_0001"],
            },
        })
    return result


def predictions(items):
    return [{
        "case_id": item["case_id"],
        "answers": {
            "setup_recognition": True,
            "entry_timing": "after_confirmation",
            "direction": "call",
            "invalidation": "level_broken",
            "no_trade": False,
        },
        "rationale": "The chart meets the stated confirmation and level conditions.",
        "evidence_refs": ["claim_0001"],
        "rationale_reviewed": True,
        "rationale_accepted": True,
    } for item in items]


class StrategyApplicationAssessmentTests(unittest.TestCase):
    def test_case_level_scoring_passes_but_never_approves_signals(self):
        items = cases()
        result = score_held_out_cases(episode(), items, predictions(items))
        self.assertTrue(result["learning_gate"]["passed"])
        self.assertEqual(result["learning_gate"]["learning_status"], "application_assessed")
        self.assertFalse(result["approved_for_signal_engine"])
        self.assertFalse(result["profitability_claim"])
        self.assertEqual(result["axes"]["no_trade"]["accuracy"], 1.0)
        self.assertTrue(result["assessment_sha256"])

    def test_incomplete_strategy_coverage_blocks_learning_gate_even_with_high_axis_scores(self):
        items = cases()
        incomplete = episode()
        incomplete["coverage"]["expiry_and_timeframe"]["status"] = "missing"
        result = score_held_out_cases(incomplete, items, predictions(items))
        self.assertFalse(result["learning_gate"]["passed"])
        self.assertIn(
            "incomplete_strategy_coverage:expiry_and_timeframe:missing",
            result["learning_gate"]["failures"],
        )

    def test_no_trade_errors_fail_the_stricter_threshold(self):
        items = cases(10)
        predicted = predictions(items)
        for item in predicted:
            item["answers"]["no_trade"] = True
        result = score_held_out_cases(episode(), items, predicted)
        self.assertFalse(result["learning_gate"]["passed"])
        self.assertIn("below_threshold:no_trade", result["learning_gate"]["failures"])

    def test_rejects_training_cases_or_missing_human_labels(self):
        items = cases()
        items[0]["split"] = "training"
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, predictions(items))
        items = cases()
        del items[0]["expected"]["direction"]
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, predictions(items))

    def test_rejects_overlapping_source_intervals(self):
        items = cases()
        items[0]["source_start_seconds"] = 10.0
        items[0]["source_end_seconds"] = 15.0
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, predictions(items))

    def test_rejects_boolean_source_timestamps(self):
        items = cases()
        items[0]["source_start_seconds"] = True
        with self.assertRaisesRegex(StrategyUnderstandingError, "invalid source timestamps"):
            score_held_out_cases(episode(), items, predictions(items))
        malformed_episode = episode()
        malformed_episode["source_clip_spans"][0]["source_start_seconds"] = True
        items = cases()
        with self.assertRaisesRegex(StrategyUnderstandingError, "invalid timestamps"):
            score_held_out_cases(malformed_episode, items, predictions(items))

    def test_rejects_episode_missing_full_clip_boundaries(self):
        incomplete = episode()
        incomplete.pop("source_clip_spans")
        items = cases()
        with self.assertRaisesRegex(StrategyUnderstandingError, "complete source clip boundaries"):
            score_held_out_cases(incomplete, items, predictions(items))

    def test_rejects_case_inside_teaching_clip_but_outside_claim_excerpt(self):
        items = cases()
        items[0]["source_start_seconds"] = 30.0
        items[0]["source_end_seconds"] = 35.0
        with self.assertRaisesRegex(StrategyUnderstandingError, "complete teaching clip"):
            score_held_out_cases(episode(), items, predictions(items))

    def test_rejects_overlapping_held_out_cases_from_same_source(self):
        items = cases()
        items[1]["source_start_seconds"] = 102.0
        items[1]["source_end_seconds"] = 104.0
        with self.assertRaisesRegex(StrategyUnderstandingError, "another held-out case"):
            score_held_out_cases(episode(), items, predictions(items))

    def test_rejects_reused_chart_reference_across_cases(self):
        items = cases()
        items[1]["chart_evidence"] = items[0]["chart_evidence"]
        with self.assertRaisesRegex(StrategyUnderstandingError, "reuses chart evidence"):
            score_held_out_cases(episode(), items, predictions(items))

    def test_rejects_missing_or_extra_predictions(self):
        items = cases()
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, predictions(items[:-1]))
        extra = predictions(items) + [{"case_id": "extra", "answers": {}}]
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, extra)

    def test_requires_cited_episode_claims_for_reasoning(self):
        items = cases()
        predicted = predictions(items)
        predicted[0]["evidence_refs"] = ["invented-claim"]
        result = score_held_out_cases(episode(), items, predicted)
        self.assertFalse(result["case_results"][0]["axis_results"]["evidence_grounded_reasoning"])

    def test_rejects_answer_key_not_marked_human_reviewed(self):
        items = cases()
        items[0]["answer_key_reviewed"] = False
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, predictions(items))

    def test_reasoning_axis_requires_human_approval_of_model_explanation(self):
        items = cases()
        predicted = predictions(items)
        predicted[0]["rationale_accepted"] = False
        result = score_held_out_cases(episode(), items, predicted)
        self.assertFalse(result["case_results"][0]["axis_results"]["evidence_grounded_reasoning"])

    def test_model_rationale_review_is_recorded_after_prediction(self):
        items = cases()
        predicted = predictions(items)
        predicted[0].pop("rationale_reviewed")
        result = score_held_out_cases(episode(), items, predicted)
        self.assertFalse(result["case_results"][0]["axis_results"]["evidence_grounded_reasoning"])

    def test_case_does_not_need_model_rationale_review_before_prediction(self):
        items = cases()
        self.assertNotIn("rationale_reviewed", items[0])
        self.assertNotIn("rationale_accepted", items[0])
        result = score_held_out_cases(episode(), items, predictions(items))
        self.assertTrue(result["case_results"][0]["axis_results"]["evidence_grounded_reasoning"])

    def test_rejects_case_without_source_fingerprint(self):
        items = cases()
        del items[0]["source_video_sha256"]
        with self.assertRaises(StrategyUnderstandingError):
            score_held_out_cases(episode(), items, predictions(items))


if __name__ == "__main__":
    unittest.main()
