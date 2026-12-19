import json
import unittest
from types import SimpleNamespace

from bilingual_transcription import translate_transcript_segments


class FakeModels:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=next(self.responses))


class FakeClient:
    def __init__(self, responses):
        self.models = FakeModels(responses)


class BilingualTranscriptionTests(unittest.TestCase):
    def test_adds_parallel_translation_and_preserves_original_text_and_timestamps(self):
        source = [
            {"start": 1.0, "end": 2.5, "text": "Support ke paas rukna hai"},
            {"start": 3.0, "end": 4.0, "text": "Wait for candle close"},
        ]
        client = FakeClient([
            json.dumps({"translations": [
                {"id": 0, "english_translation": "Wait near support.", "uncertain_terms": []},
                {"id": 1, "english_translation": "Wait for the candle to close.", "uncertain_terms": ["close"]},
            ]})
        ])
        result = translate_transcript_segments(source, client=client)
        self.assertEqual([s["text"] for s in result["segments"]], [s["text"] for s in source])
        self.assertEqual([s["start"] for s in result["segments"]], [1.0, 3.0])
        self.assertEqual(result["segments"][0]["english_translation"], "Wait near support.")
        self.assertEqual(result["segments"][1]["translation_status"], "uncertain")
        self.assertTrue(result["original_transcript_preserved"])

    def test_batches_and_rejects_missing_ids(self):
        source = [{"start": i, "end": i + 1, "text": f"segment {i}"} for i in range(3)]
        client = FakeClient([
            json.dumps({"translations": [
                {"id": 0, "english_translation": "one", "uncertain_terms": []},
                {"id": 1, "english_translation": "two", "uncertain_terms": []},
            ]}),
            json.dumps({"translations": []}),
        ])
        with self.assertRaisesRegex(ValueError, "omitted or added"):
            translate_transcript_segments(source, client=client, batch_size=2)

    def test_rejects_empty_source_text_and_bad_timestamps(self):
        with self.assertRaisesRegex(ValueError, "source text"):
            translate_transcript_segments([{"start": 0, "end": 1}])
        with self.assertRaisesRegex(ValueError, "timestamps"):
            translate_transcript_segments([{"start": 2, "end": 1, "text": "x"}])

    def test_rejects_empty_or_invalid_model_response(self):
        client = FakeClient(["not json"])
        with self.assertRaises(json.JSONDecodeError):
            translate_transcript_segments(
                [{"start": 0, "end": 1, "text": "hello"}], client=client
            )


if __name__ == "__main__":
    unittest.main()
