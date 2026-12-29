import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from gemini_strategy_assessor import predict_held_out_cases
from strategy_understanding_contract import StrategyUnderstandingError


class FakeModels:
    def __init__(self):
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=json.dumps({
            "case_id": "case-1",
            "answers": {
                "setup_recognition": False,
                "entry_timing": "unknown",
                "direction": "uncertain",
                "invalidation": "unknown",
                "no_trade": True,
            },
            "rationale": "The chart does not show the required confirmation clearly.",
            "evidence_refs": ["claim_0001"],
        }))


class FakeClient:
    def __init__(self):
        self.models = FakeModels()


class GeminiStrategyAssessorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.request_gate_db_path = self.root / "request-gate.sqlite3"
        from gemini_request_gate import call_gemini as real_call_gemini
        self._gate_patch = patch(
            "gemini_strategy_assessor.call_gemini",
            side_effect=lambda operation, **kwargs: real_call_gemini(
                operation, **{**kwargs, "db_path": self.request_gate_db_path}
            ),
        )
        self._gate_patch.start()
        (self.root / "chart.jpg").write_bytes(b"fake chart image")
        self.episode = {
            "strategy_episode_id": "episode-1",
            "market_type": "binary_options_live",
            "approved_for_signal_engine": False,
            "understanding_status": "episode_synthesis_hypothesis",
            "source_video_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "clip_ids": ["teaching-clip"],
            "source_clip_spans": [{
                "clip_id": "teaching-clip",
                "source_video_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "source_start_seconds": 0.0,
                "source_end_seconds": 60.0,
            }],
            "claims": [{
                "claim_id": "claim_0001",
                "statement": "Wait for candle confirmation.",
                "evidence": [{
                    "clip_id": "teaching-clip",
                    "source_start_seconds": 0.0,
                    "source_end_seconds": 20.0,
                }],
            }],
        }
        self.case = {
            "case_id": "case-1",
            "split": "held_out",
            "answer_key_reviewed": True,
            "market_type": "binary_options_live",
            "chart_evidence": ["chart.jpg"],
            "source_video_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "source_start_seconds": 100.0,
            "source_end_seconds": 105.0,
            "allowed_evidence_refs": ["claim_0001"],
            "expected": {
                "setup_recognition": True,
                "entry_timing": "SECRET_TIMING_LABEL",
                "direction": "SECRET_DIRECTION_LABEL",
                "invalidation": "SECRET_INVALIDATION_LABEL",
                "no_trade": False,
                "evidence_grounded_reasoning": ["claim_0001"],
            },
        }

    def tearDown(self):
        self._gate_patch.stop()
        self.temp.cleanup()

    def test_blind_prediction_does_not_send_expected_answer_key(self):
        client = FakeClient()
        with patch("google.genai.types.Part.from_bytes", return_value="IMAGE_PART"), \
             patch("google.genai.types.GenerateContentConfig"):
            result = predict_held_out_cases(
                self.episode, [self.case], self.root, self.root / "predictions.json",
                client=client,
            )
        self.assertEqual(len(result), 1)
        self.assertNotIn("rationale_reviewed", result[0])
        self.assertNotIn("rationale_accepted", result[0])
        prompt = client.models.calls[0]["contents"][0]
        self.assertNotIn("expected", prompt)
        self.assertNotIn("SECRET_TIMING_LABEL", prompt)
        self.assertNotIn("SECRET_DIRECTION_LABEL", prompt)
        self.assertNotIn("SECRET_INVALIDATION_LABEL", prompt)
        self.assertTrue((self.root / "predictions.json").is_file())

    def test_missing_api_key_fails_before_reading_chart_images(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                predict_held_out_cases(
                    self.episode, [self.case], self.root, self.root / "out.json",
                )

    def test_rejects_chart_path_outside_chart_root(self):
        case = dict(self.case, chart_evidence=["../outside.jpg"])
        with patch("google.genai.types.Part.from_bytes", return_value="IMAGE_PART"), \
             patch("google.genai.types.GenerateContentConfig"):
            with self.assertRaises(StrategyUnderstandingError):
                predict_held_out_cases(
                    self.episode, [case], self.root, self.root / "out.json",
                    client=FakeClient(),
                )

    def test_rejects_non_held_out_case(self):
        case = dict(self.case, split="training")
        with patch("google.genai.types.Part.from_bytes", return_value="IMAGE_PART"), \
             patch("google.genai.types.GenerateContentConfig"):
            with self.assertRaises(StrategyUnderstandingError):
                predict_held_out_cases(
                    self.episode, [case], self.root, self.root / "out.json",
                    client=FakeClient(),
                )

    def test_rejects_model_citation_not_in_episode(self):
        client = FakeClient()
        client.models.generate_content = lambda **kwargs: SimpleNamespace(text=json.dumps({
            "case_id": "case-1",
            "answers": {
                "setup_recognition": False, "entry_timing": "unknown",
                "direction": "uncertain", "invalidation": "unknown", "no_trade": True,
            },
            "rationale": "No valid confirmation is visible.",
            "evidence_refs": ["invented-claim"],
        }))
        with patch("google.genai.types.Part.from_bytes", return_value="IMAGE_PART"), \
             patch("google.genai.types.GenerateContentConfig"):
            with self.assertRaises(StrategyUnderstandingError):
                predict_held_out_cases(
                    self.episode, [self.case], self.root, self.root / "out.json",
                    client=client,
                )


if __name__ == "__main__":
    unittest.main()
