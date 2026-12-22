import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from bilingual_transcription import translate_audio_segments


class FakeWhisperModel:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def transcribe(self, audio_path, **kwargs):
        self.calls.append((audio_path, kwargs))
        return iter([SimpleNamespace(text=self.text)] if self.text else []), SimpleNamespace(language="ur")


class LocalAudioTranslationTests(unittest.TestCase):
    def test_translates_audio_interval_and_preserves_source_text_and_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / "clip.wav"
            audio.write_bytes(b"audio")
            model = FakeWhisperModel("Price returns above support.")
            with patch("transcription._load_model", return_value=model):
                result = translate_audio_segments(str(audio), [{
                    "start": 10.0, "end": 12.0,
                    "clip_start": 1.0, "clip_end": 3.0,
                    "text": "قیمت سپورٹ کے اوپر واپس آتی ہے"
                }])
        segment = result["segments"][0]
        self.assertEqual(segment["text"], "قیمت سپورٹ کے اوپر واپس آتی ہے")
        self.assertEqual(segment["start"], 10.0)
        self.assertEqual(segment["end"], 12.0)
        self.assertEqual(segment["english_translation"], "Price returns above support.")
        self.assertEqual(segment["translation_status"], "machine_translated_unverified")
        self.assertEqual(model.calls[0][1]["task"], "translate")
        self.assertEqual(model.calls[0][1]["clip_timestamps"], [1.0, 3.0])
        self.assertTrue(result["original_transcript_preserved"])

    def test_empty_translation_is_marked_uncertain_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            audio = Path(directory) / "clip.wav"
            audio.write_bytes(b"audio")
            with patch("transcription._load_model", return_value=FakeWhisperModel("")):
                result = translate_audio_segments(str(audio), [{
                    "start": 0.0, "end": 1.0, "text": "غیر واضح"
                }])
        self.assertEqual(result["segments"][0]["translation_status"], "uncertain")
        self.assertIn("manual audio review", result["segments"][0]["translation_uncertain_terms"][0])


if __name__ == "__main__":
    unittest.main()
