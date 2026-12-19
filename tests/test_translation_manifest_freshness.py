import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bilingual_transcription import transcript_sha256
from scripts.analyze_strategy_clips import _translate_clip_manifests


class TranslationManifestFreshnessTests(unittest.TestCase):
    def test_current_translation_is_reused_without_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "clip_manifest.json"
            original = [{"start": 0.0, "end": 1.0, "text": "support"}]
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01",
                "source_video_sha256": "d" * 64,
                "transcript_segments": [{
                    **original[0],
                    "english_translation": "support",
                    "translation_status": "translated",
                    "translation_uncertain_terms": [],
                }],
                "transcript_translation": {
                    "source_transcript_sha256": transcript_sha256(original),
                    "translation_output_sha256": transcript_sha256([{
                        "english_translation": "support",
                        "translation_status": "translated",
                        "translation_uncertain_terms": [],
                    }]),
                    "translation_model": "gemini-3.8-flash",
                    "original_transcript_preserved": True,
                },
            }), encoding="utf-8")
            index_path = root / "clip_index.json"
            index = {"clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}]}
            with patch.dict("os.environ", {}, clear=True):
                result = _translate_clip_manifests(index_path, index)
        self.assertEqual(result["translated_clip_count"], 0)

    def test_legacy_current_translation_backfills_integrity_without_gemini(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "clip_manifest.json"
            original = [{"start": 0.0, "end": 1.0, "text": "support"}]
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-legacy",
                "source_video_sha256": "9" * 64,
                "transcript_segments": [{
                    **original[0],
                    "english_translation": "support",
                    "translation_status": "translated",
                    "translation_uncertain_terms": [],
                }],
                "transcript_translation": {
                    "source_transcript_sha256": transcript_sha256(original),
                    "translation_model": "gemini-3.8-flash",
                    "original_transcript_preserved": True,
                },
            }), encoding="utf-8")
            index_path = root / "clip_index.json"
            index = {"clips": [{"clip_id": "clip-legacy", "manifest": str(manifest_path)}]}
            with patch.dict("os.environ", {}, clear=True):
                result = _translate_clip_manifests(index_path, index)
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(result["translated_clip_count"], 0)
        self.assertEqual(
            saved["transcript_translation"]["translation_output_sha256"],
            transcript_sha256([{
                "english_translation": "support",
                "translation_status": "translated",
                "translation_uncertain_terms": [],
            }]),
        )

    def test_tampered_translation_sidecar_is_not_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "clip_manifest.json"
            original = [{"start": 0.0, "end": 1.0, "text": "support"}]
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-tampered",
                "source_video_sha256": "8" * 64,
                "transcript_segments": [{
                    **original[0],
                    "english_translation": "tampered",
                    "translation_status": "translated",
                    "translation_uncertain_terms": [],
                }],
                "transcript_translation": {
                    "source_transcript_sha256": transcript_sha256(original),
                    "translation_output_sha256": transcript_sha256([{
                        "english_translation": "support",
                        "translation_status": "translated",
                        "translation_uncertain_terms": [],
                    }]),
                    "translation_model": "gemini-3.8-flash",
                    "original_transcript_preserved": True,
                },
            }), encoding="utf-8")
            index_path = root / "clip_index.json"
            index = {"clips": [{"clip_id": "clip-tampered", "manifest": str(manifest_path)}]}
            translated = {
                "schema_version": 1,
                "translation_model": "gemini-3.8-flash",
                "segments": [{
                    **original[0],
                    "english_translation": "support",
                    "translation_status": "translated",
                    "translation_uncertain_terms": [],
                }],
            }
            with (
                patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}),
                patch("google.genai.Client"),
                patch("bilingual_transcription.translate_transcript_segments", return_value=translated) as translate,
            ):
                _translate_clip_manifests(index_path, index)
        self.assertEqual(translate.call_count, 1)

    def test_changed_original_transcript_invalidates_old_translation_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "clip_manifest.json"
            old_original = [{"start": 0.0, "end": 1.0, "text": "support"}]
            changed_original = [{"start": 0.0, "end": 1.0, "text": "resistance"}]
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01",
                "source_video_sha256": "e" * 64,
                "transcript_segments": [{
                    **changed_original[0],
                    "english_translation": "support",
                    "translation_status": "translated",
                    "translation_uncertain_terms": [],
                }],
                "transcript_translation": {
                    "source_transcript_sha256": transcript_sha256(old_original),
                    "translation_model": "gemini-3.8-flash",
                    "original_transcript_preserved": True,
                },
            }), encoding="utf-8")
            index_path = root / "clip_index.json"
            index = {"clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}]}
            translated = {
                "schema_version": 1,
                "translation_model": "gemini-3.8-flash",
                "segments": [{
                    **changed_original[0],
                    "english_translation": "resistance",
                    "translation_status": "translated",
                    "translation_uncertain_terms": [],
                }],
            }
            with (
                patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}),
                patch("google.genai.Client"),
                patch("bilingual_transcription.translate_transcript_segments", return_value=translated) as translate,
            ):
                result = _translate_clip_manifests(index_path, index)

            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(translate.call_count, 1)
        self.assertEqual(result["translated_clip_count"], 1)
        self.assertEqual(saved["transcript_segments"][0]["english_translation"], "resistance")
        self.assertEqual(
            saved["transcript_translation"]["source_transcript_sha256"],
            transcript_sha256(changed_original),
        )


if __name__ == "__main__":
    unittest.main()
