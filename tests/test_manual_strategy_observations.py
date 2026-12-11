import ast
import os
import tempfile
import unittest
from unittest.mock import patch

import lesson_database


class ManualStrategyObservationTests(unittest.TestCase):
    def test_streamlit_entrypoints_have_valid_python_syntax(self):
        for path in ("main.py", "app.py"):
            with self.subTest(path=path), open(path, encoding="utf-8") as source_file:
                ast.parse(source_file.read(), filename=path)

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "test.db")
        self.db_patch = patch.object(lesson_database, "DB_NAME", self.database_path)
        self.db_patch.start()
        lesson_database.initialize_database()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def make_lesson(self, market_type="binary_options_live"):
        if market_type == "binary_options_live":
            return lesson_database.save_lesson_with_rules(
                "Teacher lesson", [], {"market_type": "binary_options_live"}, [], [],
                market_type="binary_options_live",
            )
        return lesson_database.save_lesson(
            "Teacher lesson", [], {"market_type": market_type}, []
        )

    def make_audio_lesson(self, market_type="binary_options_live"):
        audio_path = os.path.join(self.temp_dir.name, f"{market_type}_source.wav")
        with open(audio_path, "wb") as audio_file:
            audio_file.write(b"test audio")
        return lesson_database.save_lesson(
            "Teacher lesson with source audio", [],
            {"market_type": market_type, "lesson_artifacts": {"audio_path": audio_path}},
            [],
        )

    def save(self, lesson_id, checked=True, **overrides):
        values = {
            "lesson_id": lesson_id,
            "observation_text": "A prominent wick may act as a reaction level.",
            "source_excerpt": "The teacher points to the long wick as a level.",
            "start": 12.0,
            "end": 18.0,
            "evidence_checked": checked,
        }
        values.update(overrides)
        return lesson_database.save_manual_strategy_observation(**values)

    def test_unreviewed_asr_candidate_cannot_be_approved_as_verified_rule(self):
        lesson_database.save_lesson_with_rules(
            "Unreviewed ASR lesson",
            [{"start": 1.0, "end": 2.0, "text": "Wait for a strong candle."}],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "needs_audio_review",
            },
            [],
            [{
                "rule_text": "Wait for a strong candle before entering a trade.",
                "confidence_level": "review",
                "start": 1.0,
                "end": 2.0,
                "source_segment_index": 0,
                "sentence_index": 0,
                "related_frames": [],
                "occurrences": [],
            }],
            "binary_options_live",
        )
        candidates = lesson_database.get_pending_rule_candidates()
        self.assertEqual(len(candidates), 1)
        self.assertEqual(
            candidates[0]["transcription_review_status"], "needs_audio_review"
        )
        self.assertFalse(
            lesson_database.approve_review_candidate(candidates[0]["id"])
        )

        pending_strategies = lesson_database.get_strategy_records("pending")
        self.assertEqual(len(pending_strategies), 1)
        self.assertEqual(
            pending_strategies[0]["transcription_review_status"],
            "needs_audio_review",
        )
        self.assertFalse(
            lesson_database.approve_strategy_record(pending_strategies[0]["id"])
        )

        connection = lesson_database.connect_db()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) FROM trading_rules WHERE verified = 1")
            self.assertEqual(cursor.fetchone()[0], 0)
            cursor.execute(
                "SELECT status FROM rule_candidates WHERE id = ?",
                (candidates[0]["id"],),
            )
            self.assertEqual(cursor.fetchone()[0], "pending")
        finally:
            connection.close()

    def test_otc_candidate_stays_blocked_even_if_audio_was_reviewed(self):
        lesson_id = self.make_audio_lesson("otc")
        lesson_database.set_transcription_review_status(lesson_id, True)
        connection = lesson_database.connect_db()
        try:
            cursor = connection.cursor()
            cursor.execute(
                """
                INSERT INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json)
                VALUES (?, ?, ?, ?)
                """,
                (
                    lesson_id,
                    "Wait for a confirmed breakout before entering.",
                    "wait for a confirmed breakout before entering.",
                    "{}",
                ),
            )
            candidate_id = cursor.lastrowid
            connection.commit()
        finally:
            connection.close()

        self.assertFalse(lesson_database.approve_review_candidate(candidate_id))
        connection = lesson_database.connect_db()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) FROM trading_rules")
            self.assertEqual(cursor.fetchone()[0], 0)
        finally:
            connection.close()

    def test_transcript_review_status_requires_explicit_boolean_and_persists(self):
        lesson_id = self.make_audio_lesson("binary_options_live")
        self.assertTrue(
            lesson_database.set_transcription_review_status(lesson_id, True)
        )
        evidence = lesson_database.get_lesson_evidence(lesson_id)
        self.assertEqual(
            evidence["video_info"]["transcription_review_status"],
            "reviewed_against_audio",
        )
        self.assertTrue(
            lesson_database.set_transcription_review_status(lesson_id, False)
        )
        evidence = lesson_database.get_lesson_evidence(lesson_id)
        self.assertEqual(
            evidence["video_info"]["transcription_review_status"],
            "needs_audio_review",
        )
        with self.assertRaises(TypeError):
            lesson_database.set_transcription_review_status(lesson_id, "yes")
        self.assertFalse(
            lesson_database.set_transcription_review_status(9999, True)
        )

    def test_checked_binary_options_live_observation_is_saved_as_reviewed_not_verified_rule(self):
        lesson_id = self.make_lesson("binary_options_live")
        result = self.save(lesson_id)

        self.assertTrue(result["saved"])
        self.assertEqual(result["status"], "approved")
        records = lesson_database.get_strategy_records("approved")
        self.assertEqual(len(records), 1)
        strategy = records[0]["strategy"]
        self.assertTrue(strategy["human_verified"])
        self.assertTrue(strategy["needs_human_review"] is False)
        self.assertEqual(
            strategy["source_evidence"]["evidence_type"],
            "manually_reviewed_lesson_observation",
        )
        self.assertEqual(strategy["source_evidence"]["start"], 12.0)

    def test_unchecked_observation_stays_pending(self):
        lesson_id = self.make_lesson("binary_options_live")
        result = self.save(lesson_id, checked=False)

        self.assertTrue(result["saved"])
        self.assertEqual(result["status"], "pending")
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 1)

    def test_otc_observation_is_excluded_from_binary_options_live_learning(self):
        lesson_id = self.make_lesson("otc")
        result = self.save(lesson_id)

        self.assertTrue(result["saved"])
        self.assertEqual(result["status"], "excluded")
        self.assertEqual(len(lesson_database.get_strategy_records("excluded")), 1)

    def test_duplicate_observation_is_not_inserted_twice(self):
        lesson_id = self.make_lesson("binary_options_live")
        self.assertTrue(self.save(lesson_id)["saved"])
        duplicate = self.save(
            lesson_id,
            observation_text="  A prominent wick may act as a reaction level.  ",
        )
        self.assertFalse(duplicate["saved"])
        self.assertEqual(len(lesson_database.get_strategy_records("approved")), 1)

    def test_requires_source_excerpt_and_valid_timestamp_pair(self):
        lesson_id = self.make_lesson("binary_options_live")
        with self.assertRaisesRegex(ValueError, "source_excerpt"):
            self.save(lesson_id, source_excerpt=" ")
        with self.assertRaisesRegex(ValueError, "both start and end"):
            self.save(lesson_id, end=None)
        with self.assertRaisesRegex(ValueError, "greater than"):
            self.save(lesson_id, start=20, end=10)

    def test_checked_observation_rejects_boolean_and_non_finite_timestamps(self):
        lesson_id = self.make_lesson("binary_options_live")
        for bad_start in (True, float("nan"), float("inf"), float("-inf")):
            with self.subTest(start=bad_start):
                with self.assertRaisesRegex(ValueError, "start must be a non-negative number"):
                    self.save(lesson_id, start=bad_start, end=18.0)

        for bad_end in (True, float("nan"), float("inf"), float("-inf")):
            with self.subTest(end=bad_end):
                with self.assertRaisesRegex(ValueError, "end must be a non-negative number"):
                    self.save(lesson_id, start=12.0, end=bad_end)

    def test_manual_observation_ignores_chart_frames_beyond_source_duration(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Timed lesson with chart frames",
            [],
            {"market_type": "binary_options_live", "fps": 25.0, "frames": 100.0},
            [
                {"path": "inside.jpg", "timestamp": 2.0},
                {"path": "outside.jpg", "timestamp": 4.5},
            ],
            [],
            market_type="binary_options_live",
        )
        result = self.save(lesson_id, start=1.0, end=3.0)
        self.assertTrue(result["saved"])
        record = lesson_database.get_strategy_records("approved")[0]
        related_frames = record["strategy"]["source_evidence"]["related_frames"]
        self.assertEqual([frame["path"] for frame in related_frames], ["inside.jpg"])

    def test_checked_observation_cannot_exceed_known_source_video_duration(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Timed teacher lesson",
            [],
            {"market_type": "binary_options_live", "fps": 25.0, "frames": 100.0},
            [],
            [],
            market_type="binary_options_live",
        )
        with self.assertRaisesRegex(ValueError, "exceeds source lesson duration"):
            self.save(lesson_id, start=1.0, end=4.01)

        accepted = self.save(lesson_id, start=1.0, end=4.0)
        self.assertTrue(accepted["saved"])
        self.assertEqual(accepted["status"], "approved")

    def test_rejects_unknown_lesson_and_invalid_verification_flag(self):
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.save(9999)
        lesson_id = self.make_lesson("binary_options_live")
        with self.assertRaisesRegex(TypeError, "evidence_checked"):
            self.save(lesson_id, evidence_checked="yes")


if __name__ == "__main__":
    unittest.main()
