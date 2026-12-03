import unittest

from strategy_relationships import build_relationship_candidate


class StrategyRelationshipTests(unittest.TestCase):
    def setUp(self):
        self.valid_args = {
            "source_strategy_id": 1,
            "target_strategy_id": 2,
            "relation_type": "confirmation",
            "relationship_text": "Teacher explicitly says wait for this confirmation.",
            "source_lesson_id": 7,
            "evidence": {
                "start": 12.0,
                "end": 15.0,
                "source_segment_index": 3,
                "related_frames": [{"path": "frames/chart.jpg", "timestamp": 13.0}],
            },
        }

    def test_relationship_is_pending_by_default_and_keeps_evidence(self):
        result = build_relationship_candidate(**self.valid_args)
        self.assertEqual(result["status"], "pending")
        self.assertFalse(result["human_verified"])
        self.assertEqual(result["source_strategy_id"], 1)
        self.assertEqual(result["target_strategy_id"], 2)
        self.assertEqual(result["evidence"], self.valid_args["evidence"])

    def test_builder_cannot_bypass_database_approval(self):
        with self.assertRaises(ValueError):
            build_relationship_candidate(**self.valid_args, human_verified=True)

        result = build_relationship_candidate(**self.valid_args)
        self.assertEqual(result["status"], "pending")
        self.assertFalse(result["human_verified"])

    def test_rejects_self_relationship(self):
        args = dict(self.valid_args, target_strategy_id=1)
        with self.assertRaises(ValueError):
            build_relationship_candidate(**args)

    def test_rejects_invalid_ids(self):
        for field in ("source_strategy_id", "target_strategy_id", "source_lesson_id"):
            for value in (0, -1, True, "2", None):
                with self.subTest(field=field, value=value):
                    args = dict(self.valid_args)
                    args[field] = value
                    with self.assertRaises(ValueError):
                        build_relationship_candidate(**args)

    def test_rejects_unknown_relationship_type(self):
        args = dict(self.valid_args, relation_type="predicts_profit")
        with self.assertRaises(ValueError):
            build_relationship_candidate(**args)

    def test_requires_evidence_and_relationship_text(self):
        for field, value in (("evidence", {}), ("evidence", None), ("relationship_text", " ")):
            with self.subTest(field=field, value=value):
                args = dict(self.valid_args)
                args[field] = value
                with self.assertRaises(ValueError):
                    build_relationship_candidate(**args)

    def test_rejects_negative_timestamps(self):
        with self.assertRaises(ValueError):
            build_relationship_candidate(
                1, 2, "confirmation", "Explicit explanation.", 3,
                {"start": -1.0, "end": 2.0}
            )

    def test_requires_both_source_timestamps(self):
        args = dict(self.valid_args, evidence={"transcript_excerpt": "A linked statement."})
        with self.assertRaises(ValueError):
            build_relationship_candidate(**args)

    def test_rejects_malformed_timestamps(self):
        for evidence in (
            {"start": float("nan")},
            {"end": float("inf")},
            {"start": "bad"},
            {"start": 5.0, "end": 4.0},
            {"start": 5.0, "end": 5.0},
            {"start": True},
        ):
            with self.subTest(evidence=evidence):
                args = dict(self.valid_args, evidence=evidence)
                with self.assertRaises(ValueError):
                    build_relationship_candidate(**args)

    def test_rejects_oversized_integer_timestamps_without_overflow(self):
        args = dict(self.valid_args)
        args["evidence"] = {"start": 10 ** 10000, "end": 10 ** 10001}
        with self.assertRaises(ValueError):
            build_relationship_candidate(**args)

    def test_human_verification_must_be_boolean(self):
        with self.assertRaises(TypeError):
            build_relationship_candidate(**self.valid_args, human_verified="yes")


if __name__ == "__main__":
    unittest.main()
