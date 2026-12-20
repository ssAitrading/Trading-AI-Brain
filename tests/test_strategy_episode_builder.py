import unittest

from pathlib import Path
import json
import tempfile

from strategy_episode_builder import build_strategy_episodes, load_dossiers


def dossier(clip, strategy, name, statement, *, lesson="lesson-1", hints=None, dimension="chart_setup"):
    return {
        "clip_id": clip,
        "lesson_id": lesson,
        "strategy_id": strategy,
        "strategy_name": name,
        "market_type": "binary_options_live",
        "continuation_hints": hints or [],
        "claims": [{
            "dimension": dimension,
            "kind": "teacher_stated",
            "statement": statement,
            "evidence": [{
                "clip_id": clip,
                "source_start_seconds": 10.0,
                "source_end_seconds": 12.0,
            }],
        }],
    }


class StrategyEpisodeBuilderTests(unittest.TestCase):
    def test_links_non_contiguous_clips_with_same_strategy_identity(self):
        result = build_strategy_episodes([
            dossier("clip_a", "rejection-level", "Rejection at support", "Wait for rejection at support."),
            dossier("clip_b", "rejection-level", "Rejection at support", "Enter after confirmation."),
        ])
        self.assertEqual(result["episode_count"], 1)
        episode = result["episodes"][0]
        self.assertEqual(episode["clip_ids"], ["clip_a", "clip_b"])
        self.assertEqual(episode["linked_clip_count"], 2)
        self.assertFalse(episode["approved_for_signal_engine"])

    def test_links_explicit_teacher_continuation_across_different_model_ids(self):
        result = build_strategy_episodes([
            dossier("clip_a", "model-id-a", "Level rejection", "Mark the level.", hints=["clip_b"]),
            dossier("clip_b", "model-id-b", "Candle confirmation", "Wait for candle close."),
        ])
        self.assertEqual(result["episode_count"], 1)
        self.assertEqual(result["episodes"][0]["linked_clip_count"], 2)

    def test_keeps_unrelated_strategies_separate(self):
        result = build_strategy_episodes([
            dossier("clip_a", "support-rejection", "Support rejection", "Wait for rejection at support."),
            dossier("clip_b", "moving-average-cross", "Moving average crossover", "Wait for moving average crossover."),
        ])
        self.assertEqual(result["episode_count"], 2)

    def test_preserves_conflicting_claims_instead_of_merging_them(self):
        result = build_strategy_episodes([
            dossier("clip_a", "same", "Level setup", "Take CALL after bullish confirmation."),
            dossier("clip_b", "same", "Level setup", "Do not take CALL after bullish confirmation."),
        ])
        episode = result["episodes"][0]
        self.assertEqual(len(episode["claims"]), 2)
        self.assertTrue(episode["conflicts"])
        self.assertEqual(episode["conflicts"][0]["status"], "unresolved_conflict_requires_human_review")

    def test_does_not_merge_transitive_weak_name_matches(self):
        result = build_strategy_episodes([
            dossier("clip_a", "id-a", "Candle rejection support", "Wait for candle rejection."),
            dossier("clip_b", "id-b", "Candle rejection support zone", "Wait for rejection at support zone."),
            dossier("clip_c", "id-c", "Rejection support zone breakout", "Wait for breakout after rejection."),
        ])
        self.assertGreaterEqual(result["episode_count"], 2)

    def test_manifest_episode_id_cannot_merge_different_lessons(self):
        first = dossier("clip_a", "id-a", "Support rejection", "Mark support.", lesson="lesson-1")
        second = dossier("clip_b", "id-b", "Resistance rejection", "Mark resistance.", lesson="lesson-2")
        first["strategy_episode_id"] = "teacher-episode-1"
        second["strategy_episode_id"] = "teacher-episode-1"
        result = build_strategy_episodes([first, second])
        self.assertEqual(result["episode_count"], 2)

    def test_different_source_video_fingerprints_do_not_link(self):
        first = dossier("clip_a", "same", "Level setup", "Wait for rejection.")
        second = dossier("clip_b", "same", "Level setup", "Wait for rejection.")
        first["source_video_sha256"] = "hash-a"
        second["source_video_sha256"] = "hash-b"
        result = build_strategy_episodes([first, second])
        self.assertEqual(result["episode_count"], 2)

    def test_episode_preserves_full_source_clip_boundaries(self):
        item = dossier("clip_a", "strategy-a", "Support rejection", "Wait for rejection.")
        item["source_video_sha256"] = "a" * 64
        item["source_start_seconds"] = 120.0
        item["source_end_seconds"] = 180.0
        result = build_strategy_episodes([item])
        episode = result["episodes"][0]
        self.assertEqual(episode["source_clip_spans"], [{
            "clip_id": "clip_a",
            "source_video_sha256": "a" * 64,
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
        }])

    def test_load_dossiers_can_ignore_stale_clip_artifacts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for clip_id in ("clip_a", "stale_clip"):
                payload = dossier(clip_id, clip_id, "A strategy", "A claim.")
                (root / f"{clip_id}_dossier.json").write_text(json.dumps(payload))
            loaded = load_dossiers(root, {"clip_a"})
            self.assertEqual([item["clip_id"] for item in loaded], ["clip_a"])

    def test_rejects_forex_dossiers(self):
        item = dossier("clip_a", "x", "Forex setup", "Buy at support.")
        item["market_type"] = "forex"
        with self.assertRaises(ValueError):
            build_strategy_episodes([item])

    def test_different_lessons_do_not_link_even_with_same_strategy_id(self):
        result = build_strategy_episodes([
            dossier("clip_a", "same", "Level setup", "Wait for rejection.", lesson="lesson-1"),
            dossier("clip_b", "same", "Level setup", "Wait for rejection.", lesson="lesson-2"),
        ])
        self.assertEqual(result["episode_count"], 2)


if __name__ == "__main__":
    unittest.main()
