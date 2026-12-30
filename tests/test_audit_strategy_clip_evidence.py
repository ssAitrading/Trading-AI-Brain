import json
import tempfile
import unittest
from pathlib import Path

from scripts.audit_strategy_clip_evidence import audit_clip_index


class StrategyClipEvidenceAuditTests(unittest.TestCase):
    def test_audits_every_clip_and_reports_translation_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            clips = []
            for index in range(2):
                clip_id = f"clip-{index + 1}"
                folder = root / clip_id
                folder.mkdir()
                video = folder / "video.mp4"
                audio = folder / "audio.wav"
                frame = folder / "frame.jpg"
                manifest = folder / "manifest.json"
                for path in (video, audio, frame):
                    path.write_bytes(b"evidence")
                payload = {
                    "clip_id": clip_id,
                    "market_type": "binary_options_live",
                    "otc_allowed": False,
                    "source_video_sha256": "a" * 64,
                    "source_start_seconds": index * 10,
                    "source_end_seconds": (index + 1) * 10,
                    "approved_for_signal_engine": False,
                    "transcript_segments": [
                        {"text": "اصل متن", "english_translation": "Original text",
                         "translation_status": "complete"},
                        {"text": "دوسرا", "english_translation": "" if index else "Second",
                         "translation_status": "uncertain" if index else "complete"},
                    ],
                    "transcript_translation": {
                        "status": "complete", "original_transcript_preserved": True,
                        "target_language": "en",
                    },
                    "chart_frames": [{"path": str(frame)}],
                }
                manifest.write_text(json.dumps(payload), encoding="utf-8")
                clips.append({
                    "clip_id": clip_id, "video": str(video), "audio": str(audio),
                    "manifest": str(manifest),
                })
            index_path = root / "clip_index.json"
            index_path.write_text(json.dumps({
                "market_type": "binary_options_live", "otc_allowed": False,
                "source_video_sha256": "a" * 64, "clip_count": 2, "clips": clips,
            }), encoding="utf-8")

            report = audit_clip_index(index_path)

        self.assertEqual(report["critical_error_count"], 0)
        self.assertTrue(report["all_clips_preserved"])
        self.assertEqual(report["actual_clip_count"], 2)
        self.assertEqual(report["translation_coverage_percent"], 75.0)
        self.assertEqual(report["uncertain_translation_segments"], 1)
        self.assertEqual(report["total_chart_frames"], 2)
        self.assertFalse(report["approved_for_signal_engine"])

    def test_finds_missing_media_wrong_scope_and_duplicate_clips(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({
                "clip_id": "duplicate", "market_type": "forex", "otc_allowed": True,
                "approved_for_signal_engine": True, "transcript_segments": [],
                "chart_frames": [],
            }), encoding="utf-8")
            clips = [
                {"clip_id": "duplicate", "manifest": str(manifest)},
                {"clip_id": "duplicate", "manifest": str(manifest)},
            ]
            index_path = root / "clip_index.json"
            index_path.write_text(json.dumps({
                "market_type": "forex", "otc_allowed": True,
                "clip_count": 3, "clips": clips,
            }), encoding="utf-8")

            report = audit_clip_index(index_path)

        self.assertGreater(report["critical_error_count"], 0)
        self.assertFalse(report["all_clips_preserved"])
        self.assertTrue(any("duplicate clip_id" in error for error in report["critical_errors"]))
        self.assertTrue(any("OTC" in error for error in report["critical_errors"]))


if __name__ == "__main__":
    unittest.main()
