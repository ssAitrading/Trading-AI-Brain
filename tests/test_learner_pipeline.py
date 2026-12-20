import copy
import unittest

from learner_pipeline import (
    LearningContextError,
    build_learning_dataset,
    build_approved_learning_dataset,
)


def knowledge(record_id=1, lesson_id=10, text="If price breaks support, wait for retest.", concepts=None):
    return {
        "id": record_id,
        "source_lesson_id": lesson_id,
        "status": "approved",
        "source_market_type": "binary_options_live",
        "source_market_confirmed": True,
        "transcription_review_status": "reviewed_against_audio",
        "strategy": {
            "source_lesson_id": lesson_id,
            "source_rule_text": text,
            "human_verified": True,
            "needs_human_review": False,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "concepts": ["breakout", "retest"] if concepts is None else concepts,
            "timeframes": [],
            "condition": None,
            "action": None,
            "confirmation": None,
            "invalidation": None,
            "parse_status": "unparsed",
            "source_evidence": {"start": 1.0, "end": 3.0},
        },
    }


def context(records=None, relationships=None):
    return {
        "schema_version": 1,
        "market_type": "binary_options_live",
        "knowledge": records if records is not None else [knowledge()],
        "relationships": relationships or [],
        "learning_enabled": False,
    }


class LearnerPipelineTests(unittest.TestCase):
    def test_rejects_unsafe_context_envelopes(self):
        for change in (
            {"schema_version": 2},
            {"schema_version": True},
            {"market_type": "otc"},
            {"learning_enabled": True},
            {"knowledge": None},
            {"relationships": None},
        ):
            value = context()
            value.update(change)
            with self.subTest(change=change), self.assertRaises(LearningContextError):
                build_learning_dataset(value)

    def test_excludes_pending_unverified_and_otc_records(self):
        pending = knowledge(2)
        pending["status"] = "pending"
        unverified = knowledge(3)
        unverified["strategy"]["human_verified"] = False
        otc = knowledge(4)
        otc["source_market_type"] = "otc"
        otc["strategy"]["market_type"] = "otc"
        result = build_learning_dataset(context([knowledge(), pending, unverified, otc]))
        self.assertEqual([item["record_id"] for item in result["records"]], [1])
        self.assertEqual(len(result["excluded"]), 3)

    def test_requires_source_identity_and_reviewed_evidence(self):
        missing_source = knowledge(2)
        missing_source["strategy"]["source_lesson_id"] = None
        missing_review = knowledge(3)
        missing_review["transcription_review_status"] = "needs_audio_review"
        missing_review["strategy"]["source_evidence"] = {}
        result = build_learning_dataset(context([missing_source, missing_review]))
        self.assertEqual(result["records"], [])
        self.assertEqual(len(result["excluded"]), 2)

    def test_requires_explicit_source_market_confirmation(self):
        for value in (None, False, "true", 1):
            item = knowledge()
            if value is None:
                item.pop("source_market_confirmed")
            else:
                item["source_market_confirmed"] = value
            with self.subTest(value=value):
                result = build_learning_dataset(context([item]))
                self.assertEqual(result["records"], [])
                self.assertEqual(len(result["excluded"]), 1)

    def test_rejects_mismatched_database_and_structured_source_lesson(self):
        item = knowledge(lesson_id=10)
        item["source_lesson_id"] = 11
        result = build_learning_dataset(context([item]))
        self.assertEqual(result["records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "failed_approval_or_evidence_validation")

    def test_checked_manual_excerpt_is_valid_evidence_route(self):
        item = knowledge()
        item["transcription_review_status"] = "needs_audio_review"
        item["strategy"]["source_evidence"] = {
            "evidence_type": "manually_reviewed_lesson_observation",
            "evidence_checked": True,
            "source_excerpt": "Teacher explains the support retest.",
            "start": 4.0,
            "end": 7.0,
        }
        self.assertEqual(len(build_learning_dataset(context([item]))["records"]), 1)

    def test_requires_valid_timestamped_source_span_for_every_record(self):
        for evidence in (
            {},
            {"start": 5.0, "end": 5.0},
            {"start": -1.0, "end": 2.0},
            {"start": 1.0, "end": float("inf")},
            {"start": 10 ** 1000, "end": 10 ** 1001},
        ):
            item = knowledge()
            item["strategy"]["source_evidence"] = evidence
            with self.subTest(evidence=evidence):
                result = build_learning_dataset(context([item]))
                self.assertEqual(result["records"], [])
                self.assertEqual(len(result["excluded"]), 1)
                self.assertEqual(
                    result["excluded"][0]["reason"],
                    "missing_or_invalid_source_span",
                )

    def test_preserves_original_text_and_unknown_fields(self):
        original = "  A large wick near resistance.  "
        item = knowledge(text=original)
        result = build_learning_dataset(context([item]))
        record = result["records"][0]
        self.assertEqual(record["source_rule_text"], original)
        self.assertIsNone(record["condition"])
        self.assertIsNone(record["action"])
        self.assertEqual(record["parse_status"], "unparsed")

    def test_groups_only_explicit_concepts_and_sorts_deterministically(self):
        result = build_learning_dataset(context([
            knowledge(2, concepts=["retest", "breakout"]),
            knowledge(1, concepts=["retest", "support_resistance"]),
        ]))
        self.assertEqual(result["concept_groups"], {
            "breakout": [2],
            "retest": [1, 2],
            "support_resistance": [1],
        })
        self.assertEqual([x["record_id"] for x in result["records"]], [1, 2])

    def test_groups_exact_repeated_wording_without_changing_source_text(self):
        first_text = "Wait for a support break, then retest."
        second_text = "  WAIT   FOR A SUPPORT BREAK, THEN RETEST.  "
        result = build_learning_dataset(context([
            knowledge(2, text=second_text),
            knowledge(1, text=first_text),
        ]))
        self.assertEqual(result["repeated_wording_groups"], [
            {"record_ids": [1, 2]}
        ])
        self.assertEqual(
            result["records"][0]["source_rule_text"], first_text
        )
        self.assertEqual(
            result["records"][1]["source_rule_text"], second_text
        )

    def test_keeps_valid_pattern_with_no_explicit_concepts(self):
        result = build_learning_dataset(context([knowledge(concepts=[])]))
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["concepts"], [])
        self.assertEqual(result["concept_groups"], {})

    def test_excludes_malformed_concept_tags(self):
        item = knowledge(concepts=["breakout", 7])
        result = build_learning_dataset(context([item]))
        self.assertEqual(result["records"], [])
        self.assertEqual(result["excluded"][0]["reason"], "invalid_concepts")

    def test_keeps_contradictions_visible_for_human_review(self):
        relation = {
            "id": 9,
            "source_strategy_id": 1,
            "target_strategy_id": 2,
            "relation_type": "contradicts",
            "relationship_text": "The lessons describe opposing conditions.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {
                "evidence_checked": True,
                "transcript_excerpt": "Teacher explicitly contrasts the two rules.",
                "start": 4.0,
                "end": 7.0,
            },
        }
        result = build_learning_dataset(context(
            [knowledge(1), knowledge(2, 11)], [relation]
        ))
        self.assertEqual(len(result["relationships"]), 1)
        self.assertEqual(result["conflicts_for_human_review"], result["relationships"])

    def test_relationships_require_confirmed_binary_options_live_source(self):
        relation = {
            "id": 19, "source_strategy_id": 1, "target_strategy_id": 2,
            "relation_type": "confirmation", "relationship_text": "Checked link.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live",
            "source_market_confirmed": False,
            "evidence": {
                "evidence_checked": True, "transcript_excerpt": "Checked excerpt.",
                "start": 1.0, "end": 2.0,
            },
        }
        result = build_learning_dataset(
            context([knowledge(1), knowledge(2)], [relation])
        )
        self.assertEqual(result["relationships"], [])

    def test_relationships_require_included_endpoints_and_checked_timing(self):
        relation = {
            "id": 1, "source_strategy_id": 1, "target_strategy_id": 99,
            "relation_type": "confirmation", "relationship_text": "Connects rules.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {
                "evidence_checked": True, "transcript_excerpt": "Checked excerpt.",
                "start": 5.0, "end": 4.0,
            },
        }
        result = build_learning_dataset(context([knowledge()], [relation]))
        self.assertEqual(result["relationships"], [])

    def test_relationships_require_a_valid_positive_duration_source_span(self):
        base = {
            "id": 12, "source_strategy_id": 1, "target_strategy_id": 2,
            "relation_type": "confirmation", "relationship_text": "Checked link.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {
                "evidence_checked": True, "transcript_excerpt": "Checked excerpt.",
                "start": 1.0, "end": 2.0,
            },
        }
        invalid_spans = (
            {"start": None, "end": None},
            {"start": True, "end": 2.0},
            {"start": -1.0, "end": 2.0},
            {"start": 1.0, "end": float("nan")},
            {"start": 2.0, "end": 2.0},
        )
        for span in invalid_spans:
            relation = copy.deepcopy(base)
            relation["evidence"].update(span)
            with self.subTest(span=span):
                result = build_learning_dataset(
                    context([knowledge(1), knowledge(2)], [relation])
                )
                self.assertEqual(result["relationships"], [])

    def test_rejects_oversized_relationship_timestamp_without_crashing(self):
        relation = {
            "id": 8, "source_strategy_id": 1, "target_strategy_id": 2,
            "relation_type": "confirmation", "relationship_text": "Checked link.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {
                "evidence_checked": True, "transcript_excerpt": "Checked excerpt.",
                "start": 10 ** 10000, "end": 10 ** 10001,
            },
        }
        result = build_learning_dataset(context([knowledge(1), knowledge(2)], [relation]))
        self.assertEqual(result["relationships"], [])

    def test_rejects_self_linked_relationship(self):
        relation = {
            "id": 2, "source_strategy_id": 1, "target_strategy_id": 1,
            "relation_type": "confirmation", "relationship_text": "Invalid self link.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {
                "evidence_checked": True, "transcript_excerpt": "Checked excerpt.",
                "start": 1.0, "end": 2.0,
            },
        }
        result = build_learning_dataset(context([knowledge()], [relation]))
        self.assertEqual(result["relationships"], [])

    def test_duplicate_relationship_database_id_is_not_reused(self):
        first = {
            "id": 3, "source_strategy_id": 1, "target_strategy_id": 2,
            "relation_type": "confirmation", "relationship_text": "First link.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {"evidence_checked": True, "transcript_excerpt": "Excerpt.", "start": 1.0, "end": 2.0},
        }
        second = dict(first, relationship_text="Duplicate identity link.")
        result = build_learning_dataset(context([knowledge(1), knowledge(2)], [first, second]))
        self.assertEqual(len(result["relationships"]), 1)
        self.assertEqual(result["relationships"][0]["relationship_text"], "First link.")

    def test_relationship_requires_positive_database_identity(self):
        relation = {
            "id": 0, "source_strategy_id": 1, "target_strategy_id": 2,
            "relation_type": "confirmation", "relationship_text": "Connects rules.",
            "source_lesson_id": 20,
            "source_market_type": "binary_options_live", "source_market_confirmed": True,
            "evidence": {
                "evidence_checked": True, "transcript_excerpt": "Checked excerpt.",
                "start": 1.0, "end": 2.0,
            },
        }
        result = build_learning_dataset(context([knowledge(1), knowledge(2)], [relation]))
        self.assertEqual(result["relationships"], [])

    def test_output_does_not_mutate_input_and_disables_training_and_signals(self):
        value = context([knowledge()])
        before = copy.deepcopy(value)
        result = build_learning_dataset(value)
        self.assertEqual(value, before)
        self.assertFalse(result["training_enabled"])
        self.assertFalse(result["signals_enabled"])

    def test_database_entrypoint_uses_dedicated_approved_context(self):
        # Integration boundary is deliberately checked by replacing the DB
        # function, ensuring no generic pending-record API is used.
        from unittest.mock import patch
        approved = context([knowledge()])
        with patch("lesson_database.get_approved_learning_context", return_value=approved):
            result = build_approved_learning_dataset()
        self.assertEqual([item["record_id"] for item in result["records"]], [1])


if __name__ == "__main__":
    unittest.main()
