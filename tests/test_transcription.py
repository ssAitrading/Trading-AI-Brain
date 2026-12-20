import os
import sys
import types
import unittest
from types import SimpleNamespace
from unittest.mock import patch


# The model is replaced in each test; no Whisper weights or native runtime
# are downloaded in the unit-test job.
whisper_stub = types.ModuleType("faster_whisper")
whisper_stub.WhisperModel = object
sys.modules.setdefault("faster_whisper", whisper_stub)

import transcription


class FakeWhisperModel:
    def __init__(self, segments):
        self.segments = segments
        self.call_args = None

    def transcribe(self, audio_path, **kwargs):
        self.call_args = (audio_path, kwargs)
        return iter(self.segments), SimpleNamespace(language="hi")


class TranscriptionTests(unittest.TestCase):
    def test_returns_timestamped_transcript_segments(self):
        model = FakeWhisperModel([
            SimpleNamespace(start=1.25, end=2.5, text="  Price support پر ہے  "),
            SimpleNamespace(start=3, end=4, text="Wait for confirmation.")
        ])

        with patch.dict(os.environ, {}, clear=True), patch.object(
            transcription, "_load_model", return_value=model
        ):
            result = transcription.transcribe_audio("lesson.wav")

        self.assertEqual(result, [
            {
                "start": 1.25, "end": 2.5, "text": "Price support پر ہے",
                "detected_language": "hi"
            },
            {
                "start": 3.0, "end": 4.0, "text": "Wait for confirmation.",
                "detected_language": "hi"
            }
        ])

    def test_passes_urdu_default_and_trading_prompt_to_model(self):
        model = FakeWhisperModel([])
        with patch.dict(os.environ, {}, clear=True), patch.object(
            transcription, "_load_model", return_value=model
        ):
            transcription.transcribe_audio("lesson.wav")

        audio_path, options = model.call_args
        self.assertEqual(audio_path, "lesson.wav")
        self.assertEqual(options["language"], "ur")
        self.assertNotIn("initial_prompt", options)
        self.assertEqual(options["beam_size"], 5)
        self.assertIsNone(options["no_speech_threshold"])

    def test_allows_language_auto_detection_when_requested(self):
        model = FakeWhisperModel([])
        with patch.dict(os.environ, {}, clear=True), patch.object(
            transcription, "_load_model", return_value=model
        ):
            transcription.transcribe_audio("lesson.wav", language=None)

        self.assertIsNone(model.call_args[1]["language"])

    def test_environment_can_select_auto_language_medium_model_and_beam(self):
        model = FakeWhisperModel([])
        settings = {
            "TRADING_AI_WHISPER_LANGUAGE": "auto",
            "TRADING_AI_WHISPER_MODEL": "medium",
            "TRADING_AI_WHISPER_BEAM_SIZE": "7",
        }
        with patch.dict(os.environ, settings, clear=True), patch.object(
            transcription, "_load_model", return_value=model
        ) as load_model:
            transcription.transcribe_audio("lesson.wav")

        load_model.assert_called_once_with("medium", "cpu", "int8")
        self.assertIsNone(model.call_args[1]["language"])
        self.assertEqual(model.call_args[1]["beam_size"], 7)

    def test_preserves_optional_whisper_quality_diagnostics(self):
        segment = SimpleNamespace(
            start=2,
            end=4,
            text="  Wait for confirmation  ",
            avg_logprob=-0.25,
            no_speech_prob=0.02,
            compression_ratio=1.1
        )
        model = FakeWhisperModel([segment])
        with patch.dict(os.environ, {}, clear=True), patch.object(
            transcription, "_load_model", return_value=model
        ):
            result = transcription.transcribe_audio("lesson.wav")

        self.assertEqual(result[0]["detected_language"], "hi")
        self.assertEqual(result[0]["avg_logprob"], -0.25)
        self.assertEqual(result[0]["no_speech_prob"], 0.02)
        self.assertEqual(result[0]["compression_ratio"], 1.1)


    def test_trading_prompt_uses_binary_options_not_forex_scope(self):
        self.assertIn("بائنری آپشنز", transcription.TRADING_TERMS_PROMPT)
        self.assertNotIn("فاریکس", transcription.TRADING_TERMS_PROMPT)

    def test_trading_prompt_is_opt_in(self):
        model = FakeWhisperModel([])
        with patch.dict(
            os.environ, {"TRADING_AI_WHISPER_USE_PROMPT": "1"}, clear=True
        ), patch.object(transcription, "_load_model", return_value=model):
            transcription.transcribe_audio("lesson.wav")

        self.assertIn("Support, Resistance", model.call_args[1]["initial_prompt"])

    def test_rejects_invalid_prompt_environment_value(self):
        with patch.dict(
            os.environ, {"TRADING_AI_WHISPER_USE_PROMPT": "sometimes"}, clear=True
        ), patch.object(
            transcription, "_load_model", return_value=FakeWhisperModel([])
        ) as load_model:
            with self.assertRaisesRegex(ValueError, "TRADING_AI_WHISPER_USE_PROMPT"):
                transcription.transcribe_audio("lesson.wav")
        load_model.assert_not_called()

    def test_rejects_invalid_beam_size_environment_value(self):
        with patch.dict(
            os.environ,
            {"TRADING_AI_WHISPER_BEAM_SIZE": "not-a-number"},
            clear=True
        ):
            with self.assertRaisesRegex(ValueError, "must be an integer"):
                transcription.transcribe_audio("lesson.wav")

    def test_rejects_non_integer_or_non_positive_beam_size(self):
        for beam_size in (0, -1, 1.5, "3", True):
            with self.subTest(beam_size=beam_size):
                with patch.dict(os.environ, {}, clear=True), patch.object(
                    transcription, "_load_model", return_value=FakeWhisperModel([])
                ) as load_model:
                    with self.assertRaisesRegex(ValueError, "positive integer"):
                        transcription.transcribe_audio("lesson.wav", beam_size=beam_size)
                load_model.assert_not_called()

    def test_rejects_missing_audio_path(self):
        with self.assertRaises(ValueError):
            transcription.transcribe_audio("")


    def test_malformed_whisper_segment_values_are_sanitized_without_shifting_indexes(self):
        model = FakeWhisperModel([
            SimpleNamespace(
                start=float("nan"),
                end=float("inf"),
                text=None,
                avg_logprob=float("nan"),
                no_speech_prob="invalid",
                compression_ratio=1.2
            ),
            SimpleNamespace(
                start=4.0,
                end=3.0,
                text="  Wait for confirmation.  "
            )
        ])
        model_info = SimpleNamespace(
            language="hi",
            language_probability=float("nan")
        )
        model.transcribe = lambda audio_path, **kwargs: (iter(model.segments), model_info)

        with patch.dict(os.environ, {}, clear=True), patch.object(
            transcription, "_load_model", return_value=model
        ):
            result = transcription.transcribe_audio("lesson.wav")

        self.assertEqual(len(result), 2)
        self.assertEqual(
            result[0],
            {
                "start": 0.0,
                "end": 0.0,
                "text": "",
                "detected_language": "hi",
                "compression_ratio": 1.2
            }
        )
        self.assertEqual(
            result[1],
            {
                "start": 4.0,
                "end": 4.0,
                "text": "Wait for confirmation.",
                "detected_language": "hi"
            }
        )


if __name__ == "__main__":
    unittest.main()
