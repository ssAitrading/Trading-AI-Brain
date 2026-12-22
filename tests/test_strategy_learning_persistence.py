import json
import tempfile
import unittest
from pathlib import Path

from strategy_learning_persistence import persist_provisional_strategy_episodes


class StrategyLearningPersistenceTests(unittest.TestCase):
    def test_saves_evidence_linked_episode_as_unapproved_record(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = {
                "clip_id": "clip-01",
                "market_type": "binary_options_live",
                "otc_allowed": False,
                "source_audio": str(root / "source.wav"),
                "source_audio_clip": "clip.wav",
                "transcript_segments": [
                    {
                        "source_start": 12.0,
                        "source_end": 14.0,
                        "text": "Seller candle breaks support.",
                        "english_translation": "Seller candle breaks support.",
                        "translation_status": "translated",
                    },
                    {
                        "source_start": 14.0,
                        "source_end": 16.0,
                        "text": "Buyer candle reclaims the level.",
                        "english_translation": "Buyer candle reclaims the level.",
                        "translation_status": "translated",
                    },
                ],
                "chart_frames": [{
                    "path": str(root / "frame.jpg"),
                    "clip_timestamp": 13.0,
                    "source_timestamp": 13.0,
                }],
            }
            manifest_path = root / "clip_manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            index_path = root / "clip_index.json"
            index_path.write_text("{}", encoding="utf-8")

            episode = {
                "strategy_episode_id": "episode-01",
                "lesson_id": "42",
                "source_video_sha256": "a" * 64,
                "claims": [{
                    "dimension": "chart_setup",
                    "statement": "Price breaks and reclaims support.",
                    "evidence": [{
                        "clip_id": "clip-01",
                        "clip_start_seconds": 12.0,
                        "clip_end_seconds": 16.0,
                        "source_start_seconds": 12.0,
                        "source_end_seconds": 16.0,
                        "evidence_description": "Timestamped teacher clip.",
                    }],
                }],
            }
            captured = []
            result = persist_provisional_strategy_episodes(
                {"episodes": [episode]},
                [{
                    "strategy_episode_id": "episode-01",
                    "strategy_name": "Support reclaim",
                }],
                {
                    "clips": [{
                        "clip_id": "clip-01",
                        "manifest": str(manifest_path),
                    }],
                },
                index_path,
                saver=lambda record: captured.append(record) or 7,
            )

            self.assertEqual(result["saved_count"], 1)
            self.assertEqual(result["saved"][0]["strategy_record_id"], 7)
            self.assertEqual(captured[0]["source_lesson_id"], 42)
            self.assertIn("Seller candle breaks support.", captured[0]["source_evidence"]["source_excerpt"])
            self.assertTrue(captured[0]["needs_human_review"])
            self.assertFalse(captured[0]["human_verified"])
            self.assertFalse(captured[0]["approved_for_signal_engine"])
            self.assertEqual(captured[0]["source_evidence"]["related_frames"][0]["path"], str(root / "frame.jpg"))
            self.assertEqual(
                captured[0]["source_evidence"]["audio_sources"][0]["source_audio_clip"],
                str((root / "clip.wav").resolve()),
            )
            self.assertEqual(
                captured[0]["source_evidence"]["bilingual_transcript_segments"][0]["english_translation"],
                "Seller candle breaks support.",
            )

    def test_skips_episode_without_timestamped_original_transcript(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest_path = root / "clip_manifest.json"
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01",
                "market_type": "binary_options_live",
                "otc_allowed": False,
                "transcript_segments": [],
                "chart_frames": [],
            }), encoding="utf-8")
            episode = {
                "strategy_episode_id": "episode-02",
                "lesson_id": "43",
                "claims": [{
                    "evidence": [{
                        "clip_id": "clip-01",
                        "source_start_seconds": 2.0,
                        "source_end_seconds": 3.0,
                    }],
                }],
            }
            result = persist_provisional_strategy_episodes(
                {"episodes": [episode]},
                [{"strategy_episode_id": "episode-02", "strategy_name": "Unknown"}],
                {"clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}]},
                root / "clip_index.json",
                saver=lambda record: self.fail("Must not save without original transcript evidence."),
            )
            self.assertEqual(result["saved_count"], 0)
            self.assertEqual(result["skipped"][0]["reason"], "no_timestamped_original_transcript_evidence")


if __name__ == "__main__":
    unittest.main()
