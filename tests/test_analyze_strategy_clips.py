import unittest

from scripts.analyze_strategy_clips import _strategy_completeness_summary


class StrategyCompletenessDiagnosticsTests(unittest.TestCase):
    def test_reports_evidence_gaps_and_claim_provenance_without_approval(self):
        episodes = [
            {
                "strategy_episode_id": "episode-a",
                "clip_ids": ["clip-1", "clip-2"],
                "linked_clip_count": 2,
                "link_status": "linked_pending_human_review",
                "analysis_complete": False,
                "claims": [
                    {"kind": "teacher_stated"},
                    {"kind": "visual_observation"},
                    {"kind": "model_hypothesis"},
                    {},
                ],
                "conflicts": [{"status": "unresolved"}],
                "dimensions_with_evidence": ["chart_setup"],
                "dimensions_missing_evidence": ["expiry_and_timeframe"],
                "teacher_supported_dimensions": ["chart_setup"],
                "dimensions_missing_teacher_support": [
                    "entry_trigger_and_timing", "expiry_and_timeframe"
                ],
            },
            {
                "strategy_episode_id": "episode-b",
                "analysis_complete": True,
                "claims": [{"kind": "teacher_stated"}],
                "conflicts": [],
                "dimensions_missing_teacher_support": ["expiry_and_timeframe"],
                "human_verified": False,
            },
        ]

        result = _strategy_completeness_summary(episodes)

        self.assertEqual(result["episode_count"], 2)
        self.assertEqual(result["teacher_backed_complete_episode_count"], 1)
        self.assertEqual(result["incomplete_episode_count"], 1)
        self.assertEqual(result["missing_teacher_support_frequency"], {
            "entry_trigger_and_timing": 1,
            "expiry_and_timeframe": 2,
        })
        first = result["episode_diagnostics"][0]
        self.assertEqual(first["claim_kind_counts"], {
            "teacher_stated": 1,
            "visual_observation": 1,
            "model_hypothesis": 1,
            "missing": 1,
        })
        self.assertEqual(first["conflict_count"], 1)
        self.assertTrue(first["needs_human_review"])
        self.assertFalse(first["human_verified"])
        self.assertFalse(result["approved_for_signal_engine"])

    def test_empty_episode_list_is_not_reported_as_complete(self):
        result = _strategy_completeness_summary([])
        self.assertEqual(result["episode_count"], 0)
        self.assertFalse(result["all_episodes_complete"])
        self.assertFalse(result["approved_for_signal_engine"])

    def test_rejects_malformed_episode_claim_collections(self):
        with self.assertRaises(ValueError):
            _strategy_completeness_summary([{"claims": "not-a-list"}])


if __name__ == "__main__":
    unittest.main()
