import json
import tempfile
import unittest
from pathlib import Path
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
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.request_gate_db_path = Path(self.temp.name) / "request-gate.sqlite3"
        from unittest.mock import patch
        from gemini_request_gate import call_gemini as real_call_gemini
        self._gate_patch = patch(
            "bilingual_transcription.call_gemini",
            side_effect=lambda operation, **kwargs: real_call_gemini(
                operation, **{**kwargs, "db_path": self.request_gate_db_path}
            ),
        )
        self._gate_patch.start()

    def tearDown(self):
        self._gate_patch.stop()
        self.temp.cleanup()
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

    def test_completed_batch_checkpoint_is_reused_without_second_api_call(self):
        source = [{"start": 0, "end": 1, "text": "support"}]
        client = FakeClient([json.dumps({"translations": [
            {"id": 0, "english_translation": "support", "uncertain_terms": []}
        ]})])
        with tempfile.TemporaryDirectory() as directory:
            db_path = str(Path(directory) / "jobs.sqlite3")
            kwargs = {
                "client": client,
                "checkpoint_job_id": "a" * 64,
                "checkpoint_item_prefix": "clip-001",
                "checkpoint_db_path": db_path,
            }
            first = translate_transcript_segments(source, **kwargs)
            second = translate_transcript_segments(source, **kwargs)
        self.assertEqual(first["segments"], second["segments"])
        self.assertEqual(len(client.models.calls), 1)
    def test_overlapping_segments_reuse_cached_translation_across_clips(self):
        first_source = [
            {"start": 0, "end": 1, "text": "first"},
            {"start": 1, "end": 2, "text": "overlap-a"},
            {"start": 2, "end": 3, "text": "overlap-b"},
        ]
        client = FakeClient([
            json.dumps({"translations": [
                {"id": 0, "english_translation": "first", "uncertain_terms": []},
                {"id": 1, "english_translation": "overlap a", "uncertain_terms": []},
            ]}),
            json.dumps({"translations": [
                {"id": 2, "english_translation": "overlap b", "uncertain_terms": []},
            ]}),
        ])
        with tempfile.TemporaryDirectory() as directory:
            db_path = str(Path(directory) / "jobs.sqlite3")
            common = {
                "client": client,
                "checkpoint_job_id": "b" * 64,
                "checkpoint_db_path": db_path,
                "request_gate_db_path": db_path,
                "requests_per_minute": 100000,
                "batch_size": 2,
            }
            first = translate_transcript_segments(
                first_source, checkpoint_item_prefix="clip-a", **common
            )
            second = translate_transcript_segments(
                first_source[1:], checkpoint_item_prefix="clip-b", **common
            )
        self.assertEqual(
            [item["english_translation"] for item in second["segments"]],
            ["overlap a", "overlap b"],
        )
        self.assertEqual(len(client.models.calls), 2)

    def test_accepts_json_followed_by_explanatory_text(self):
        source = [{"start": 0, "end": 1, "text": "hello"}]
        response = json.dumps({"translations": [
            {"id": 0, "english_translation": "hello", "uncertain_terms": []}
        ]}) + "\\nTranslation complete."
        result = translate_transcript_segments(source, client=FakeClient([response]))
        self.assertEqual(result["segments"][0]["english_translation"], "hello")

    def test_parser_ignores_unrelated_json_object_before_translations(self):
        from bilingual_transcription import _response_json
        response = SimpleNamespace(text='{"meta": {"ok": true}}\\n{"translations": []}')
        self.assertEqual(_response_json(response), {"translations": []})
    def test_rejects_empty_source_text_and_bad_timestamps(self):
        with self.assertRaisesRegex(ValueError, "source text"):
            translate_transcript_segments([{"start": 0, "end": 1}])
        with self.assertRaisesRegex(ValueError, "timestamps"):
            translate_transcript_segments([{"start": 2, "end": 1, "text": "x"}])

    def test_rejects_empty_or_invalid_model_response(self):
        client = FakeClient(["not json"])
        with self.assertRaisesRegex(ValueError, "translations JSON object"):
            translate_transcript_segments(
                [{"start": 0, "end": 1, "text": "hello"}], client=client
            )


if __name__ == "__main__":
    unittest.main()
