import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from gemini_strategy_episode_synthesizer import (
    main as synthesizer_main,
    synthesize_episode,
    validate_episode_synthesis,
)
from strategy_understanding_contract import StrategyUnderstandingError


DIMENSIONS = {
    "identity_and_purpose", "market_context_and_prerequisites",
    "market_behaviour_and_rationale", "chart_setup", "direction_and_confirmations",
    "entry_trigger_and_timing", "expiry_and_timeframe",
    "invalidation_and_failure_conditions", "no_trade_conditions",
    "exceptions_and_variations", "positive_examples", "negative_examples",
}


def episode():
    a = {
        "claim_id": "claim_0001", "kind": "teacher_stated", "dimension": "identity_and_purpose",
        "statement": "Wait for bullish candle confirmation.",
        "evidence": [{"clip_id": "clip_a", "source_start_seconds": 10, "source_end_seconds": 12}],
    }
    b = {
        "claim_id": "claim_0002", "kind": "teacher_stated", "dimension": "identity_and_purpose",
        "statement": "Do not enter before candle confirmation.",
        "evidence": [{"clip_id": "clip_b", "source_start_seconds": 90, "source_end_seconds": 92}],
    }
    return {
        "strategy_episode_id": "episode-1",
        "market_type": "binary_options_live",
        "approved_for_signal_engine": False,
        "claims": [a, b],
        "conflicts": [{
            "claim_a": a, "claim_b": b, "status": "unresolved_conflict_requires_human_review",
        }],
    }


def valid_synthesis():
    missing = {"status": "missing", "claim_ids": []}
    return {
        "strategy_episode_id": "episode-1",
        "strategy_name": "Candle confirmation at a level",
        "purpose": {
            "statement": "The teacher uses candle confirmation before entry.",
            "evidence_status": "teacher_stated",
            "claim_ids": ["claim_0001"],
        },
        "mechanism": {
            "statement": "The rationale is not fully established.",
            "evidence_status": "unknown",
            "claim_ids": [],
        },
        "market_context": {
            "statement": "Required market context remains unknown.",
            "evidence_status": "unknown",
            "claim_ids": [],
        },
        "recognition_sequence": [],
        "direction_rules": [],
        "entry_rules": [],
        "expiry_timeframe": [],
        "invalidation_rules": [],
        "no_trade_rules": [],
        "exceptions": [],
        "examples": [],
        "conflicts": [{
            "topic": "Whether entry is permitted before confirmation",
            "competing_statements": [
                "Wait for bullish candle confirmation.",
                "Do not enter before candle confirmation.",
            ],
            "claim_ids": ["claim_0001", "claim_0002"],
            "resolution": "unresolved",
        }],
        "unknowns": [
            {"question": f"What evidence establishes {dimension}?", "dimension": dimension}
            for dimension in sorted(DIMENSIONS)
        ],
        "coverage": {dimension: dict(missing) for dimension in DIMENSIONS},
    }


class GeminiEpisodeSynthesizerTests(unittest.TestCase):
    def test_valid_synthesis_preserves_unresolved_conflicts_and_is_unapproved(self):
        result = validate_episode_synthesis(valid_synthesis(), episode())
        self.assertEqual(result["understanding_status"], "episode_synthesis_hypothesis")
        self.assertTrue(result["needs_human_review"])
        self.assertFalse(result["human_verified"])
        self.assertFalse(result["approved_for_signal_engine"])
        self.assertEqual(result["source_conflict_count"], 1)

    def test_rejects_statement_citing_claim_from_wrong_dimension(self):
        data = valid_synthesis()
        other = episode()
        other["claims"][0]["dimension"] = "chart_setup"
        with self.assertRaisesRegex(StrategyUnderstandingError, "outside its identity_and_purpose"):
            validate_episode_synthesis(data, other)

    def test_rejects_coverage_citing_claim_from_wrong_dimension(self):
        data = valid_synthesis()
        data["coverage"]["entry_trigger_and_timing"] = {
            "status": "supported", "claim_ids": ["claim_0001"]
        }
        with self.assertRaisesRegex(StrategyUnderstandingError, "outside its entry_trigger_and_timing"):
            validate_episode_synthesis(data, episode())

    def test_accepts_correct_dimension_for_statement_and_coverage(self):
        data = valid_synthesis()
        other = episode()
        other["claims"][0]["dimension"] = "entry_trigger_and_timing"
        other["claims"][1]["dimension"] = "entry_trigger_and_timing"
        data["purpose"] = {
            "statement": "Purpose is not established.",
            "evidence_status": "unknown",
            "claim_ids": [],
        }
        data["entry_rules"] = [{
            "rule": "Wait for confirmation.", "evidence_status": "teacher_stated",
            "claim_ids": ["claim_0001"],
        }]
        data["coverage"]["entry_trigger_and_timing"] = {
            "status": "supported", "claim_ids": ["claim_0001"]
        }
        result = validate_episode_synthesis(data, other)
        self.assertFalse(result["approved_for_signal_engine"])

    def test_unclear_example_can_reference_non_positive_dimension(self):
        data = valid_synthesis()
        other = episode()
        other["claims"].append({
            "claim_id": "claim_0003", "kind": "visual_observation",
            "dimension": "chart_setup",
            "statement": "The chart structure is partly obscured.",
            "evidence": [{"clip_id": "clip_c", "source_start_seconds": 30, "source_end_seconds": 32}],
        })
        data["examples"] = [{
            "description": "The chart example is unclear.",
            "example_type": "unclear",
            "evidence_status": "visual_observation",
            "claim_ids": ["claim_0003"],
        }]
        self.assertFalse(validate_episode_synthesis(data, other)["approved_for_signal_engine"])

    def test_missing_or_partial_coverage_requires_matching_unknown_question(self):
        data = valid_synthesis()
        data["unknowns"] = [
            item for item in data["unknowns"]
            if item["dimension"] != "entry_trigger_and_timing"
        ]
        with self.assertRaisesRegex(
            StrategyUnderstandingError,
            "entry_trigger_and_timing is missing but has no matching unresolved question",
        ):
            validate_episode_synthesis(data, episode())

    def test_rejects_unclear_example_spanning_multiple_dimensions(self):
        data = valid_synthesis()
        other = episode()
        other["claims"].append({
            "claim_id": "claim_0003", "kind": "visual_observation",
            "dimension": "chart_setup",
            "statement": "The chart structure is partly obscured.",
            "evidence": [{"clip_id": "clip_c", "source_start_seconds": 30, "source_end_seconds": 32}],
        })
        data["examples"] = [{
            "description": "Two aspects are unclear.",
            "example_type": "unclear",
            "evidence_status": "evidence_inferred",
            "claim_ids": ["claim_0001", "claim_0003"],
        }]
        with self.assertRaisesRegex(StrategyUnderstandingError, "exactly one evidence dimension"):
            validate_episode_synthesis(data, other)

    def test_rejects_unknown_claim_citations(self):
        data = valid_synthesis()
        data["purpose"]["claim_ids"] = ["invented-claim"]
        with self.assertRaises(StrategyUnderstandingError):
            validate_episode_synthesis(data, episode())

    def test_rejects_synthesis_that_resolves_teacher_conflict(self):
        data = valid_synthesis()
        data["conflicts"][0]["resolution"] = "resolved"
        with self.assertRaises(StrategyUnderstandingError):
            validate_episode_synthesis(data, episode())

    def test_rejects_reworded_or_omitted_original_conflict_statement(self):
        data = valid_synthesis()
        data["conflicts"][0]["competing_statements"][0] = "A different paraphrase."
        with self.assertRaises(StrategyUnderstandingError):
            validate_episode_synthesis(data, episode())

    def test_rejects_omitted_pre_detected_conflict(self):
        data = valid_synthesis()
        data["conflicts"] = []
        with self.assertRaises(StrategyUnderstandingError):
            validate_episode_synthesis(data, episode())

    def test_rejects_teacher_stated_claim_citing_visual_or_inferred_claim(self):
        data = valid_synthesis()
        data["purpose"]["claim_ids"] = ["claim_0002"]
        other = episode()
        other["claims"][1]["kind"] = "visual_observation"
        with self.assertRaises(StrategyUnderstandingError):
            validate_episode_synthesis(data, other)

    def test_missing_key_fails_before_gemini_call(self):
        class Client:
            class Models:
                def generate_content(self, **kwargs):
                    raise AssertionError("Gemini must not be called without a key")
            models = Models()
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                synthesize_episode(episode(), client=None)

    def test_cli_reuses_completed_checkpoint_but_reanalyzes_changed_episode(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            episodes_path = root / "episodes.json"
            output_dir = root / "syntheses"
            original = {
                "strategy_episode_id": "episode-1",
                "source_video_sha256": "f" * 64,
                "market_type": "binary_options_live",
                "approved_for_signal_engine": False,
                "claims": [{"claim_id": "claim-1", "statement": "first"}],
            }
            episodes_path.write_text(json.dumps({"episodes": [original]}), encoding="utf-8")
            fake = {
                "strategy_episode_id": "episode-1",
                "approved_for_signal_engine": False,
                "human_verified": False,
                "needs_human_review": True,
            }
            with (
                patch("sys.argv", ["synthesizer", str(episodes_path), "--output-dir", str(output_dir)]),
                patch("gemini_strategy_episode_synthesizer.synthesize_episode", return_value=fake) as synthesize,
            ):
                self.assertEqual(synthesizer_main(), 0)
                self.assertEqual(synthesizer_main(), 0)
                changed = dict(original)
                changed["claims"] = [{"claim_id": "claim-1", "statement": "changed"}]
                episodes_path.write_text(json.dumps({"episodes": [changed]}), encoding="utf-8")
                self.assertEqual(synthesizer_main(), 0)
            self.assertEqual(synthesize.call_count, 2)

    def test_calls_gemini_and_saves_only_valid_hypothesis(self):
        class Models:
            def generate_content(self, **kwargs):
                return SimpleNamespace(text=json.dumps(valid_synthesis()))
        class Client:
            models = Models()
        with patch("google.genai.types.GenerateContentConfig"):
            result = synthesize_episode(episode(), client=Client())
        self.assertFalse(result["approved_for_signal_engine"])
        self.assertEqual(result["source_claim_count"], 2)


if __name__ == "__main__":
    unittest.main()
