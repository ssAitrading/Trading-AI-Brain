import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import lesson_database
from strategy_relationships import build_relationship_candidate


@contextmanager
def database_connection(database_path):
    connection = sqlite3.connect(database_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def reviewed_manual_source_evidence(excerpt="Teacher source wording checked by reviewer."):
    return {
        "evidence_type": "manually_reviewed_lesson_observation",
        "evidence_checked": True,
        "source_excerpt": excerpt,
        "start": 1.0,
        "end": 2.0,
    }


def save_confirmed_binary_options_live_lesson(name, transcript=None, video_info=None, frames=None):
    info = dict(video_info or {})
    info["market_type"] = "binary_options_live"
    return lesson_database.save_lesson_with_rules(
        name,
        transcript or [],
        info,
        frames or [],
        [],
        market_type="binary_options_live",
    )


class LessonDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "test_memory.db")
        self.database_setting = patch.object(
            lesson_database, "DB_NAME", self.database_path
        )
        self.database_setting.start()
        lesson_database.initialize_database()

    def tearDown(self):
        self.database_setting.stop()
        self.temp_dir.cleanup()

    def test_artifact_recovery_updates_media_without_changing_transcript_or_market(self):
        original_transcript = [{"start": 1.0, "end": 2.0, "text": "Original words"}]
        lesson_id = lesson_database.save_lesson(
            "Recovery source",
            original_transcript,
            {"market_type": "unknown", "transcription_review_status": "needs_audio_review"},
            []
        )
        updates = {
            "fps": 25.0,
            "width": 1280.0,
            "height": 720.0,
            "lesson_artifacts": {
                "audio_path": "lesson_output/recovered/audio.wav",
                "original_video_path": "uploaded_videos/source.mp4",
                "recovered_without_retranscription": True,
            },
        }
        frames = [{"path": "lesson_output/recovered/frames/frame_0.jpg", "timestamp": 0.0}]

        self.assertTrue(
            lesson_database.update_lesson_artifacts(lesson_id, updates, frames)
        )
        restored = lesson_database.get_lesson_evidence(lesson_id)
        self.assertEqual(restored["transcript"], original_transcript)
        self.assertEqual(restored["frames"], frames)
        self.assertEqual(restored["video_info"]["market_type"], "unknown")
        self.assertEqual(
            restored["video_info"]["transcription_review_status"],
            "needs_audio_review",
        )
        self.assertEqual(
            restored["video_info"]["lesson_artifacts"]["audio_path"],
            "lesson_output/recovered/audio.wav",
        )

    def test_artifact_recovery_cannot_reclassify_market_or_forge_confirmation(self):
        binary_options_live_id = lesson_database.save_lesson_with_rules(
            "Confirmed Live Binary Options",
            [],
            {"market_type": "binary_options_live"},
            [],
            [],
            market_type="binary_options_live",
        )
        unknown_id = lesson_database.save_lesson(
            "Unknown market", [], {"market_type": "unknown"}, []
        )
        frames = [{"path": "recovered/frame.jpg", "timestamp": 0.0}]

        with self.assertRaisesRegex(ValueError, "market_type is immutable"):
            lesson_database.update_lesson_artifacts(
                binary_options_live_id, {"market_type": "otc"}, frames
            )
        with self.assertRaisesRegex(ValueError, "market_type is immutable"):
            lesson_database.update_lesson_artifacts(
                unknown_id, {"market_type": "binary_options_live"}, frames
            )

        # A caller-supplied reserved marker is ignored during recovery.
        self.assertTrue(lesson_database.update_lesson_artifacts(
            unknown_id,
            {"market_type_explicitly_confirmed": True},
            frames,
        ))
        binary_options_live = lesson_database.get_lesson_evidence(binary_options_live_id)["video_info"]
        unknown = lesson_database.get_lesson_evidence(unknown_id)["video_info"]
        self.assertEqual(binary_options_live["market_type"], "binary_options_live")
        self.assertIs(binary_options_live["market_type_explicitly_confirmed"], True)
        self.assertEqual(unknown["market_type"], "unknown")
        self.assertNotIn("market_type_explicitly_confirmed", unknown)

    def test_reviewed_transcript_update_changes_only_transcript(self):
        old_transcript = [{"start": 0.0, "end": 1.0, "text": "Old"}]
        frames = [{"path": "frames/frame_0.jpg", "timestamp": 0.0}]
        video_path = "/workspaces/Trading-AI-Brain/uploaded_videos/Lesson-2.part-2.mp4"
        lesson_id = lesson_database.save_lesson(
            "Lesson 2", old_transcript,
            {
                "fps": 24.99,
                "frames": 7585.0,
                "transcription_review_status": "reviewed_against_audio",
                "lesson_artifacts": {"original_video_path": video_path, "audio_path": "audio.wav"},
            },
            frames,
        )
        new_transcript = [
            {"start": 0.0, "end": 1.5, "text": "نیا متن", "detected_language": "ur"},
            {"start": 1.5, "end": 2.5, "text": "اگلا حصہ", "detected_language": "ur"},
        ]
        self.assertTrue(lesson_database.update_lesson_transcript(
            lesson_id, new_transcript, video_path, expected_existing_segment_count=1
        ))
        restored = lesson_database.get_lesson_evidence(lesson_id)
        self.assertEqual(restored["transcript"], new_transcript)
        self.assertEqual(restored["frames"], frames)
        self.assertEqual(restored["video_info"]["fps"], 24.99)
        self.assertEqual(restored["video_info"]["lesson_artifacts"]["audio_path"], "audio.wav")
        self.assertEqual(
            restored["video_info"]["transcription_review_status"], "reviewed_against_audio"
        )

    def test_reviewed_transcript_update_rejects_stale_count_and_wrong_source(self):
        video_path = "/source/lesson.mp4"
        lesson_id = lesson_database.save_lesson(
            "Source guarded lesson", [{"start": 0, "end": 1, "text": "Old"}],
            {
                "transcription_review_status": "reviewed_against_audio",
                "lesson_artifacts": {"original_video_path": video_path},
            }, [],
        )
        new_transcript = [{"start": 0, "end": 1, "text": "New"}]
        with self.assertRaisesRegex(ValueError, "segment count changed"):
            lesson_database.update_lesson_transcript(
                lesson_id, new_transcript, video_path, expected_existing_segment_count=0
            )
        with self.assertRaisesRegex(ValueError, "source video path"):
            lesson_database.update_lesson_transcript(
                lesson_id, new_transcript, "/wrong/video.mp4", expected_existing_segment_count=1
            )
        self.assertEqual(
            lesson_database.get_lesson_evidence(lesson_id)["transcript"][0]["text"], "Old"
        )

    def test_reviewed_transcript_update_rejects_invalid_segments(self):
        lesson_id = lesson_database.save_lesson(
            "Invalid replacement", [{"start": 0, "end": 1, "text": "Old"}],
            {
                "transcription_review_status": "reviewed_against_audio",
                "lesson_artifacts": {"original_video_path": "/source.mp4"},
            }, [],
        )
        invalid = [{"start": 2, "end": 1, "text": "Bad timing"}]
        with self.assertRaisesRegex(ValueError, "invalid timing or text"):
            lesson_database.update_lesson_transcript(
                lesson_id, invalid, "/source.mp4", expected_existing_segment_count=1
            )
        self.assertEqual(
            lesson_database.get_lesson_evidence(lesson_id)["transcript"][0]["text"], "Old"
        )

    def test_transcript_review_cannot_be_confirmed_without_accessible_audio(self):
        lesson_id = lesson_database.save_lesson(
            "Missing audio review", [], {"lesson_artifacts": {"audio_path": os.path.join(self.temp_dir.name, "missing.wav")}}, []
        )
        with self.assertRaises(ValueError):
            lesson_database.set_transcription_review_status(lesson_id, True)

    def test_transcript_review_can_be_confirmed_when_audio_file_exists(self):
        audio_path = os.path.join(self.temp_dir.name, "source.wav")
        with open(audio_path, "wb") as audio_file:
            audio_file.write(b"audio")
        lesson_id = lesson_database.save_lesson(
            "Available audio review", [], {"lesson_artifacts": {"audio_path": audio_path}}, []
        )
        self.assertTrue(lesson_database.set_transcription_review_status(lesson_id, True))
        evidence = lesson_database.get_lesson_evidence(lesson_id)
        self.assertEqual(evidence["video_info"]["transcription_review_status"], "reviewed_against_audio")

    def mark_transcript_reviewed(self, lesson_id):
        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()
            import json
            info = json.loads(row[0]) if row and row[0] else {}
            info["transcription_review_status"] = "reviewed_against_audio"
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(info), lesson_id),
            )

    def test_lesson_and_strong_rules_are_saved_without_auto_approving_review(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Test lesson",
            [{"start": 0.0, "end": 2.0, "text": "Wait for support."}],
            {"fps": 30.0},
            [{"path": "frames/frame_0.jpg", "timestamp": 0.0}]
        )

        rules = [
            {
                "rule_text": "If price reaches support, wait for confirmation.",
                "confidence_level": "strong"
            },
            {
                "rule_text": "Buy after the next candle closes.",
                "confidence_level": "review"
            }
        ]
        lesson_database.save_trading_rules(rules, lesson_id)

        with database_connection(self.database_path) as connection:
            lesson = connection.execute(
                "SELECT lesson_name, transcript, frames FROM lessons WHERE id = ?",
                (lesson_id,)
            ).fetchone()
            saved_rules = connection.execute(
                "SELECT rule_description, verified FROM trading_rules"
            ).fetchall()

        self.assertEqual(lesson[0], "Test lesson")
        self.assertIn("Wait for support", lesson[1])
        self.assertIn("frame_0.jpg", lesson[2])
        self.assertEqual(
            saved_rules,
            [("If price reaches support, wait for confirmation.", 0)]
        )

    def test_review_candidates_are_saved_pending_and_idempotently(self):
        transcript = [
            {"start": 10.0, "end": 12.0, "text": "Teacher explains a large wick."},
            {"start": 12.0, "end": 14.0, "text": "Teacher repeats the level instruction."},
        ]
        lesson_id = lesson_database.save_lesson(
            "Reviewed candidate source",
            transcript,
            {"transcription_review_status": "reviewed_against_audio"},
            [],
        )
        candidate = {
            "start": 10.0,
            "end": 12.0,
            "rule_text": "Place a level at a large wick.",
            "confidence_level": "review",
            "source_segment_index": 0,
            "sentence_index": 0,
            "related_frames": [],
            "occurrences": [
                {
                    "start": 10.0,
                    "end": 12.0,
                    "source_segment_index": 0,
                    "sentence_index": 0,
                    "related_frames": [],
                },
                {
                    "start": 12.0,
                    "end": 14.0,
                    "source_segment_index": 1,
                    "sentence_index": 0,
                    "related_frames": [],
                },
            ],
        }

        first = lesson_database.save_review_candidates([candidate], lesson_id, 2)
        second = lesson_database.save_review_candidates([candidate], lesson_id, 2)

        self.assertEqual(len(first), 1)
        self.assertTrue(first[0]["inserted"])
        self.assertEqual(first[0]["status"], "pending")
        self.assertFalse(second[0]["inserted"])
        self.assertEqual(second[0]["id"], first[0]["id"])
        with database_connection(self.database_path) as connection:
            rows = connection.execute(
                "SELECT status, evidence_json FROM rule_candidates WHERE source_lesson_id = ?",
                (lesson_id,),
            ).fetchall()
            rules = connection.execute(
                "SELECT COUNT(*) FROM trading_rules WHERE source_lesson_id = ?",
                (lesson_id,),
            ).fetchone()[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "pending")
        self.assertTrue(json.loads(rows[0][1])["review_only"])
        self.assertEqual(len(json.loads(rows[0][1])["occurrences"]), 2)
        self.assertEqual(rules, 0)

    def test_review_candidate_save_rejects_strong_and_stale_candidates(self):
        lesson_id = lesson_database.save_lesson(
            "Candidate guard source",
            [{"start": 0.0, "end": 2.0, "text": "Wait for confirmation."}],
            {"transcription_review_status": "reviewed_against_audio"},
            [],
        )
        strong = {
            "start": 0.0,
            "end": 2.0,
            "rule_text": "Buy after the confirmation candle closes.",
            "confidence_level": "strong",
            "source_segment_index": 0,
        }
        with self.assertRaisesRegex(ValueError, "Review candidate"):
            lesson_database.save_review_candidates([strong], lesson_id, 1)
        review = {
            "start": 0.0,
            "end": 2.0,
            "rule_text": "Wait for confirmation at the level.",
            "confidence_level": "review",
            "source_segment_index": 0,
        }
        with self.assertRaisesRegex(ValueError, "segment count changed"):
            lesson_database.save_review_candidates([review], lesson_id, 2)
        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM rule_candidates WHERE source_lesson_id = ?",
                (lesson_id,),
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_transcription_diagnostics_are_persisted_in_lesson_json(self):
        transcript = [{
            "start": 3.0,
            "end": 5.0,
            "text": "Wait for confirmation.",
            "detected_language": "ur",
            "language_probability": 0.97,
            "avg_logprob": -0.3,
            "no_speech_prob": 0.02,
            "compression_ratio": 1.2
        }]

        lesson_id = lesson_database.save_lesson(
            "Diagnostics lesson", transcript, {}, []
        )

        with database_connection(self.database_path) as connection:
            saved = connection.execute(
                "SELECT transcript FROM lessons WHERE id = ?",
                (lesson_id,)
            ).fetchone()[0]

        import json
        restored = json.loads(saved)
        self.assertEqual(restored[0]["detected_language"], "ur")
        self.assertEqual(restored[0]["language_probability"], 0.97)
        self.assertEqual(restored[0]["avg_logprob"], -0.3)
        self.assertEqual(restored[0]["no_speech_prob"], 0.02)
        self.assertEqual(restored[0]["compression_ratio"], 1.2)

    def test_legacy_strong_rule_save_rejects_unconfirmed_or_forged_binary_options_live(self):
        lesson_id = lesson_database.save_lesson(
            "Legacy Live Binary Options metadata",
            [],
            {
                "market_type": "binary_options_live",
                "market_type_explicitly_confirmed": True,
            },
            [],
        )
        lesson_database.save_trading_rules([{
            "rule_text": "Wait for a confirmed support retest.",
            "confidence_level": "strong",
        }], lesson_id)

        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_duplicate_strong_rules_are_not_saved_twice(self):
        lesson_id = save_confirmed_binary_options_live_lesson("Duplicate test", [], {}, [])
        rule = {
            "rule_text": "Wait for support before entering.",
            "confidence_level": "strong"
        }

        lesson_database.save_trading_rules([rule], lesson_id)
        lesson_database.save_trading_rules(
            [{"rule_text": "  WAIT   FOR SUPPORT before entering. ", "confidence_level": "strong"}],
            lesson_id
        )

        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]
            evidence_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rule_evidence"
            ).fetchone()[0]

        self.assertEqual(count, 1)
        self.assertEqual(evidence_count, 1)


    def test_atomic_save_rolls_back_lesson_when_rule_insert_fails(self):
        invalid_rules = [{"confidence_level": "strong"}]

        with self.assertRaises(KeyError):
            lesson_database.save_lesson_with_rules(
                "Must roll back", [{"text": "Lesson"}], {}, [], invalid_rules, market_type="binary_options_live"
            )

        with database_connection(self.database_path) as connection:
            lesson_count = connection.execute(
                "SELECT COUNT(*) FROM lessons"
            ).fetchone()[0]
            rule_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]

        self.assertEqual(lesson_count, 0)
        self.assertEqual(rule_count, 0)

    def test_atomic_save_keeps_strong_only_and_links_rule_to_lesson(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Atomic lesson",
            [{"text": "Wait for confirmation."}],
            {"fps": 30},
            [],
            [
                {"rule_text": "Wait for a confirmed breakout.", "confidence_level": "strong"},
                {"rule_text": "Possible entry after pullback.", "confidence_level": "review"}
            ],
            market_type="binary_options_live"
        )

        with database_connection(self.database_path) as connection:
            lesson_count = connection.execute(
                "SELECT COUNT(*) FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()[0]
            saved_rules = connection.execute(
                "SELECT rule_description, source_lesson_id, verified FROM trading_rules"
            ).fetchall()

        self.assertEqual(lesson_count, 1)
        self.assertEqual(
            saved_rules,
            [("Wait for a confirmed breakout.", lesson_id, 0)]
        )

    def test_frame_match_metadata_is_persisted_in_lesson_json(self):
        transcript = [{
            "start": 1.0,
            "end": 2.0,
            "text": "Wait for confirmation.",
            "related_frames": [{
                "path": "frames/frame_0.jpg",
                "timestamp": 0.0,
                "match_type": "nearest_fallback",
                "offset_from_segment_midpoint_seconds": -1.5
            }]
        }]

        lesson_id = lesson_database.save_lesson(
            "Frame metadata lesson", transcript, {}, []
        )

        with database_connection(self.database_path) as connection:
            saved = connection.execute(
                "SELECT transcript FROM lessons WHERE id = ?",
                (lesson_id,)
            ).fetchone()[0]

        import json
        restored = json.loads(saved)
        related = restored[0]["related_frames"][0]
        self.assertEqual(related["match_type"], "nearest_fallback")
        self.assertEqual(
            related["offset_from_segment_midpoint_seconds"], -1.5
        )
        self.assertEqual(related["path"], "frames/frame_0.jpg")



    def test_database_connections_enforce_foreign_keys(self):
        connection = lesson_database.connect_db()
        try:
            enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(enabled, 1)

    def test_strong_rule_cannot_reference_a_missing_lesson(self):
        rule = {
            "rule_text": "If price reaches support, wait for confirmation.",
            "confidence_level": "strong"
        }

        with self.assertRaises(sqlite3.IntegrityError):
            lesson_database.save_trading_rules([rule], 999999)

        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_review_rule_approval_saves_verified_rule_for_existing_lesson(self):
        lesson_id = lesson_database.save_lesson_with_rules("Approval source", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [], [], market_type="binary_options_live")
        rule = {
            "rule_text": "Wait for confirmation after a breakout.",
            "confidence_level": "review"
        }

        approved = lesson_database.approve_review_rule(rule, lesson_id)

        with database_connection(self.database_path) as connection:
            saved = connection.execute(
                "SELECT rule_description, source_lesson_id, verified "
                "FROM trading_rules"
            ).fetchall()

        self.assertTrue(approved)
        self.assertEqual(
            saved,
            [("Wait for confirmation after a breakout.", lesson_id, 1)]
        )

    def test_legacy_review_rule_approval_requires_visual_review_for_frames(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Legacy visual gate", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [],
            market_type="binary_options_live"
        )
        rule = {
            "rule_text": "Wait for a confirmed breakout retest.",
            "confidence_level": "review",
            "related_frames": [{"path": "frames/legacy.jpg", "timestamp": 3.0}]
        }

        self.assertFalse(lesson_database.approve_review_rule(rule, lesson_id))
        with database_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM trading_rules").fetchone()[0],
                0
            )
        self.assertTrue(lesson_database.approve_review_rule(
            rule, lesson_id, visual_evidence_reviewed=True
        ))
        saved = lesson_database.get_trading_rules_with_evidence()[0]
        self.assertTrue(
            saved["evidence"][0]["evidence"]["review_attestation"]
            ["linked_chart_frames_checked"]
        )

    def test_review_rule_approval_rejects_missing_source_lesson(self):
        rule = {
            "rule_text": "Wait for confirmation after a breakout.",
            "confidence_level": "review"
        }

        approved = lesson_database.approve_review_rule(rule, 999999)

        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]

        self.assertFalse(approved)
        self.assertEqual(count, 0)


    def test_review_rule_cannot_be_approved_twice(self):
        lesson_id = lesson_database.save_lesson_with_rules("Duplicate approval", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [], [], market_type="binary_options_live")
        rule = {
            "rule_text": "Wait for confirmation after a breakout.",
            "confidence_level": "review"
        }

        first_result = lesson_database.approve_review_rule(rule, lesson_id)
        second_result = lesson_database.approve_review_rule(rule, lesson_id)

        with database_connection(self.database_path) as connection:
            saved = connection.execute(
                "SELECT COUNT(*) FROM trading_rules WHERE rule_description = ?",
                (rule["rule_text"],)
            ).fetchone()[0]

        self.assertTrue(first_result)
        self.assertFalse(second_result)
        self.assertEqual(saved, 1)

    def test_duplicate_strong_rule_keeps_evidence_from_each_lesson(self):
        rule_text = "Wait for confirmation after a breakout."
        first_lesson = lesson_database.save_lesson_with_rules(
            "First evidence lesson", [], {"market_type": "binary_options_live"}, [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "start": 10.0,
                "end": 13.0,
                "related_frames": [{"path": "frames/first.jpg", "timestamp": 11.0}]
            }], market_type="binary_options_live"
        )
        second_lesson = lesson_database.save_lesson_with_rules(
            "Second evidence lesson", [], {"market_type": "binary_options_live"}, [],
            [{
                "rule_text": "  WAIT   FOR CONFIRMATION after a breakout. ",
                "confidence_level": "strong",
                "start": 25.0,
                "end": 28.0,
                "related_frames": [{"path": "frames/second.jpg", "timestamp": 26.0}]
            }], market_type="binary_options_live"
        )

        with database_connection(self.database_path) as connection:
            rule_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]
            evidence = connection.execute(
                "SELECT source_lesson_id, evidence_json "
                "FROM trading_rule_evidence ORDER BY id"
            ).fetchall()

        import json
        self.assertEqual(rule_count, 1)
        self.assertEqual(
            [row[0] for row in evidence],
            [first_lesson, second_lesson]
        )
        self.assertEqual(
            json.loads(evidence[0][1])["related_frames"][0]["path"],
            "frames/first.jpg"
        )
        self.assertEqual(
            json.loads(evidence[1][1])["related_frames"][0]["path"],
            "frames/second.jpg"
        )

    def test_review_candidates_are_persisted_with_chart_evidence(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Review queue lesson",
            [{"text": "Wait for confirmation."}],
            {},
            [],
            [{
                "rule_text": "Wait for confirmation after a breakout.",
                "confidence_level": "review",
                "start": 4.0,
                "end": 7.0,
                "source_segment_index": 2,
                "sentence_index": 1,
                "related_frames": [{"path": "frames/chart.jpg", "timestamp": 5.0}],
                "occurrences": [{"start": 4.0, "end": 7.0}]
            }]
        )

        pending = lesson_database.get_pending_rule_candidates()

        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["source_lesson_id"], lesson_id)
        self.assertEqual(pending[0]["lesson_name"], "Review queue lesson")
        self.assertEqual(pending[0]["evidence"]["source_segment_index"], 2)
        self.assertEqual(
            pending[0]["evidence"]["related_frames"][0]["path"],
            "frames/chart.jpg"
        )

    def test_pending_candidate_includes_original_transcript_context(self):
        lesson_database.save_lesson_with_rules(
            "Transcript context lesson",
            [
                {"start": 1.0, "end": 2.0, "text": "Earlier unrelated sentence."},
                {
                    "start": 4.0,
                    "end": 7.0,
                    "text": "If price breaks the zone, wait for retest.",
                    "detected_language": "ur",
                    "language_probability": 0.96,
                    "avg_logprob": -0.25,
                    "no_speech_prob": 0.01,
                    "compression_ratio": 1.15
                }
            ],
            {},
            [],
            [{
                "rule_text": "If price breaks the zone, wait for retest.",
                "confidence_level": "review",
                "occurrences": [{
                    "start": 4.0,
                    "end": 7.0,
                    "source_segment_index": 1,
                    "timestamp_precision": "source_segment"
                }]
            }]
        )

        pending = lesson_database.get_pending_rule_candidates()

        self.assertEqual(len(pending), 1)
        occurrence = pending[0]["evidence"]["occurrences"][0]
        self.assertEqual(occurrence["timestamp_precision"], "source_segment")
        self.assertEqual(
            occurrence["transcript_context"],
            "If price breaks the zone, wait for retest."
        )
        self.assertEqual(
            occurrence["transcription_diagnostics"],
            {
                "detected_language": "ur",
                "language_probability": 0.96,
                "avg_logprob": -0.25,
                "no_speech_prob": 0.01,
                "compression_ratio": 1.15
            }
        )

    def test_pending_candidate_preserves_captured_transcript_context_snapshot(self):
        lesson_id = lesson_database.save_lesson(
            "Transcript snapshot lesson",
            [{
                "start": 4.0,
                "end": 7.0,
                "text": "Current transcript text after later correction."
            }],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            },
            []
        )
        lesson_database.save_review_candidates(
            [{
                "rule_text": "If price breaks the zone, wait for retest.",
                "confidence_level": "review",
                "start": 4.0,
                "end": 7.0,
                "source_segment_index": 0,
                "occurrences": [{
                    "start": 4.0,
                    "end": 7.0,
                    "source_segment_index": 0,
                    "transcript_context": "Original transcript context captured with this candidate."
                }]
            }],
            lesson_id,
            expected_transcript_segment_count=1
        )

        pending = lesson_database.get_pending_rule_candidates()
        occurrence = pending[0]["evidence"]["occurrences"][0]
        self.assertEqual(
            occurrence["transcript_context"],
            "Original transcript context captured with this candidate."
        )

    def test_resumable_pipeline_preserves_timestamp_precision_in_candidate_evidence(self):
        transcript = [{
            "start": 4.0,
            "end": 7.0,
            "text": "If price breaks the zone, wait for retest."
        }]
        lesson_id = lesson_database.save_lesson(
            "Pipeline timestamp precision",
            transcript,
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            },
            []
        )
        lesson_database.save_review_candidates(
            [{
                "rule_text": "If price breaks the zone, wait for retest.",
                "confidence_level": "review",
                "start": 4.0,
                "end": 7.0,
                "source_segment_index": 0,
                "sentence_index": 0,
                "timestamp_precision": "source_segment",
                "occurrences": [{
                    "start": 4.0,
                    "end": 7.0,
                    "source_segment_index": 0,
                    "sentence_index": 0,
                    "timestamp_precision": "source_segment"
                }]
            }],
            lesson_id,
            expected_transcript_segment_count=1
        )

        pending = lesson_database.get_pending_rule_candidates()
        occurrence = pending[0]["evidence"]["occurrences"][0]

        self.assertEqual(pending[0]["evidence"]["timestamp_precision"], "source_segment")
        self.assertEqual(occurrence["timestamp_precision"], "source_segment")

    def test_pending_queue_handles_malformed_evidence_and_transcript_shapes(self):
        lesson_id = lesson_database.save_lesson(
            "Malformed evidence lesson",
            [{"text": "Wait for confirmation."}],
            {},
            []
        )
        with database_connection(self.database_path) as connection:
            connection.execute(
                """
                INSERT INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json)
                VALUES (?, ?, ?, ?)
                """,
                (lesson_id, "Malformed JSON candidate", "malformed json candidate", "{")
            )
            connection.execute(
                """
                INSERT INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json)
                VALUES (?, ?, ?, ?)
                """,
                (
                    lesson_id,
                    "Malformed occurrence candidate",
                    "malformed occurrence candidate",
                    '{"occurrences": [null, "bad", {"source_segment_index": 0}]}'
                )
            )

        pending = lesson_database.get_pending_rule_candidates()

        self.assertEqual(len(pending), 2)
        self.assertEqual(pending[0]["evidence"], {})
        occurrences = pending[1]["evidence"]["occurrences"]
        self.assertEqual(len(occurrences), 1)
        self.assertEqual(
            occurrences[0]["transcript_context"],
            "Wait for confirmation."
        )

    def test_approved_review_candidate_creates_immutable_history_snapshot(self):
        lesson_database.save_lesson_with_rules(
            "History approve lesson", [], {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            }, [],
            [{
                "rule_text": "Wait for a confirmed breakout retest.",
                "confidence_level": "review",
                "source_excerpt": "Wait for a confirmed breakout retest.",
                "start": 3.0, "end": 5.0,
                "related_frames": [{"path": "frames/history.jpg", "timestamp": 4.0}]
            }],
            market_type="binary_options_live",
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertTrue(lesson_database.approve_review_candidate(
            candidate["id"], visual_evidence_reviewed=True
        ))
        with database_connection(self.database_path) as connection:
            verified = connection.execute("SELECT verified FROM trading_rules").fetchone()[0]
        self.assertEqual(verified, 1)
        history = lesson_database.get_candidate_review_history(candidate["id"])

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["decision"], "approved")
        self.assertEqual(history[0]["rule_text"], "Wait for a confirmed breakout retest.")
        self.assertEqual(
            history[0]["evidence"]["related_frames"][0]["path"],
            "frames/history.jpg"
        )
        self.assertIsInstance(history[0]["trading_rule_id"], int)

    def test_candidate_with_linked_frames_requires_explicit_visual_review(self):
        lesson_database.save_lesson_with_rules(
            "Visual review gate", [], {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            }, [],
            [{
                "rule_text": "Wait for a confirmed breakout retest.",
                "confidence_level": "review",
                "source_excerpt": "Wait for a confirmed breakout retest.",
                "start": 3.0, "end": 5.0,
                "occurrences": [{
                    "transcript_context": "Wait for a confirmed breakout retest.",
                    "start": 3.0, "end": 5.0,
                    "related_frames": [{"path": "frames/review.jpg", "timestamp": 4.0}]
                }]
            }],
            market_type="binary_options_live",
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertFalse(lesson_database.approve_review_candidate(candidate["id"]))
        self.assertEqual(len(lesson_database.get_pending_rule_candidates()), 1)
        with database_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM trading_rules").fetchone()[0],
                0
            )
        self.assertTrue(
            lesson_database.approve_review_candidate(
                candidate["id"], visual_evidence_reviewed=True
            )
        )
        history = lesson_database.get_candidate_review_history(candidate["id"])
        attestation = history[0]["evidence"]["review_attestation"]
        self.assertTrue(attestation["audio_checked_against_source"])
        self.assertTrue(attestation["linked_chart_frames_checked"])
        self.assertEqual(attestation["visual_evidence_status"], "reviewed")

    def test_candidate_without_linked_frames_records_visual_evidence_unavailable(self):
        lesson_database.save_lesson_with_rules(
            "No linked frames", [], {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            }, [],
            [{
                "rule_text": "Wait for confirmation after a breakout.",
                "confidence_level": "review",
                "source_excerpt": "Wait for confirmation after a breakout.",
                "start": 1.0, "end": 2.0
            }],
            market_type="binary_options_live",
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertTrue(lesson_database.approve_review_candidate(candidate["id"]))
        history = lesson_database.get_candidate_review_history(candidate["id"])
        attestation = history[0]["evidence"]["review_attestation"]
        self.assertFalse(attestation["linked_chart_frames_checked"])
        self.assertEqual(
            attestation["visual_evidence_status"], "no_linked_chart_frames"
        )

    def test_duplicate_candidate_approval_is_recorded_as_duplicate(self):
        rule_text = "Wait for a confirmed retest after breakout."
        lesson_database.save_lesson_with_rules(
            "Original duplicate rule", [], {"market_type": "binary_options_live"}, [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "related_frames": [{"path": "frames/original.jpg", "timestamp": 7.0}]
            }], market_type="binary_options_live"
        )
        lesson_database.save_lesson_with_rules(
            "Duplicate history lesson", [], {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            }, [],
            [{"rule_text": rule_text, "confidence_level": "review",
              "source_excerpt": rule_text, "start": 6.0, "end": 8.0}], market_type="binary_options_live"
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertTrue(lesson_database.approve_review_candidate(candidate["id"]))
        with database_connection(self.database_path) as connection:
            verified = connection.execute("SELECT verified FROM trading_rules").fetchone()[0]
        self.assertEqual(verified, 0)
        history = lesson_database.get_candidate_review_history(candidate["id"])

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["decision"], "duplicate")
        self.assertIsInstance(history[0]["trading_rule_id"], int)

    def test_rejected_candidate_creates_history_without_trading_rule(self):
        lesson_database.save_lesson_with_rules(
            "History reject lesson", [], {}, [],
            [{"rule_text": "Avoid weak candles after a breakout.",
              "confidence_level": "review"}]
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertTrue(lesson_database.reject_review_candidate(candidate["id"]))
        history = lesson_database.get_candidate_review_history(candidate["id"])

        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["decision"], "rejected")
        self.assertIsNone(history[0]["trading_rule_id"])
        with database_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM trading_rules").fetchone()[0],
                0
            )

    def test_failed_or_repeated_review_decisions_do_not_create_history(self):
        lesson_database.save_lesson_with_rules(
            "History repeat lesson", [], {}, [],
            [{"rule_text": "Avoid weak candles after a breakout.",
              "confidence_level": "review"}]
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertFalse(lesson_database.reject_review_candidate(99999))
        self.assertTrue(lesson_database.reject_review_candidate(candidate["id"]))
        self.assertFalse(lesson_database.reject_review_candidate(candidate["id"]))
        self.assertEqual(len(lesson_database.get_candidate_review_history()), 1)

    def test_approving_pending_candidate_saves_verified_rule(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Approve queue lesson", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [],
            [{
                "rule_text": "Wait for confirmation after a breakout.",
                "confidence_level": "review",
                "source_excerpt": "Wait for confirmation after a breakout.",
                "start": 7.0, "end": 9.0,
                "related_frames": [{"path": "frames/review.jpg", "timestamp": 8.0}]
            }],
            market_type="binary_options_live",
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        approved = lesson_database.approve_review_candidate(candidate["id"], visual_evidence_reviewed=True)

        with database_connection(self.database_path) as connection:
            saved = connection.execute(
                "SELECT rule_description, source_lesson_id, verified "
                "FROM trading_rules"
            ).fetchall()
            status = connection.execute(
                "SELECT status FROM rule_candidates WHERE id = ?",
                (candidate["id"],)
            ).fetchone()[0]

        self.assertTrue(approved)
        self.assertEqual(
            saved,
            [("Wait for confirmation after a breakout.", lesson_id, 1)]
        )
        self.assertEqual(status, "approved")
        self.assertEqual(lesson_database.get_pending_rule_candidates(), [])

    def test_approved_review_candidate_evidence_can_be_retrieved(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Evidence retrieval lesson", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [],
            [{
                "rule_text": "Wait for a candle close after the breakout.",
                "confidence_level": "review",
                "source_excerpt": "Wait for a candle close after the breakout.",
                "start": 12.0,
                "end": 15.0,
                "related_frames": [{"path": "frames/approved.jpg", "timestamp": 13.0}]
            }],
            market_type="binary_options_live",
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertTrue(lesson_database.approve_review_candidate(candidate["id"], visual_evidence_reviewed=True))

        with database_connection(self.database_path) as connection:
            rule_id = connection.execute(
                "SELECT id FROM trading_rules"
            ).fetchone()[0]

        evidence = lesson_database.get_trading_rule_evidence(rule_id)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["source_lesson_id"], lesson_id)
        self.assertEqual(evidence[0]["lesson_name"], "Evidence retrieval lesson")
        self.assertEqual(
            evidence[0]["evidence"]["related_frames"][0]["path"],
            "frames/approved.jpg"
        )
        self.assertTrue(
            evidence[0]["evidence"]["review_attestation"]["linked_chart_frames_checked"]
        )

    def test_duplicate_review_candidate_adds_supporting_evidence_to_existing_rule(self):
        rule_text = "Wait for a confirmed retest before entering."
        first_lesson = lesson_database.save_lesson_with_rules(
            "Original rule lesson", [], {"market_type": "binary_options_live"}, [],
            [{"rule_text": rule_text, "confidence_level": "strong"}], market_type="binary_options_live"
        )
        second_lesson = lesson_database.save_lesson_with_rules(
            "Supporting review lesson", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [],
            [{
                "rule_text": rule_text,
                "confidence_level": "review",
                "source_excerpt": rule_text,
                "start": 30.0,
                "end": 33.0,
                "related_frames": [{"path": "frames/supporting.jpg", "timestamp": 31.0}]
            }], market_type="binary_options_live"
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        self.assertTrue(lesson_database.approve_review_candidate(candidate["id"], visual_evidence_reviewed=True))

        with database_connection(self.database_path) as connection:
            rule_row = connection.execute(
                "SELECT id, source_lesson_id, verified FROM trading_rules"
            ).fetchone()
            status = connection.execute(
                "SELECT status FROM rule_candidates WHERE id = ?",
                (candidate["id"],)
            ).fetchone()[0]

        evidence = lesson_database.get_trading_rule_evidence(rule_row[0])
        self.assertEqual(rule_row[1], first_lesson)
        self.assertEqual(rule_row[2], 0)
        self.assertEqual(status, "duplicate")
        self.assertEqual(
            [item["source_lesson_id"] for item in evidence],
            [first_lesson, second_lesson]
        )
        self.assertEqual(
            evidence[1]["evidence"]["related_frames"][0]["path"],
            "frames/supporting.jpg"
        )

    def test_rule_library_summarizes_evidence_without_double_counting_frames(self):
        rule_text = "Wait for a confirmed breakout before entering."
        lesson_id = lesson_database.save_lesson_with_rules(
            "Rule library lesson", [], {"market_type": "binary_options_live"}, [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "related_frames": [{"path": "frames/frame.jpg", "timestamp": 4.0}],
                "occurrences": [
                    {"start": 3.0, "end": 5.0, "related_frames": [
                        {"path": "frames/frame.jpg", "timestamp": 4.0}
                    ]},
                    {"start": 8.0, "end": 10.0, "related_frames": [
                        {"path": "frames/frame2.jpg", "timestamp": 9.0}
                    ]}
                ]
            }], market_type="binary_options_live"
        )

        rules = lesson_database.get_trading_rules_with_evidence()

        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0]["rule_description"], rule_text)
        self.assertFalse(rules[0]["verified"])
        self.assertEqual(rules[0]["evidence_count"], 1)
        self.assertEqual(rules[0]["lesson_count"], 1)
        self.assertEqual(rules[0]["frame_count"], 2)
        self.assertEqual(rules[0]["evidence"][0]["source_lesson_id"], lesson_id)

    def test_saved_rule_library_includes_original_transcript_context(self):
        lesson_database.save_lesson_with_rules(
            "Saved rule transcript lesson",
            [{
                "start": 8.0,
                "end": 11.0,
                "text": "Current corrected transcript text.",
                "detected_language": "ur",
                "language_probability": 0.95,
                "avg_logprob": -0.2
            }],
            {"market_type": "binary_options_live"},
            [],
            [{
                "rule_text": "Wait for the retest candle to close.",
                "confidence_level": "strong",
                "occurrences": [{
                    "start": 8.0,
                    "end": 11.0,
                    "source_segment_index": 0,
                    "transcript_context": "Original context snapshot saved with the rule."
                }]
            }], market_type="binary_options_live"
        )

        rules = lesson_database.get_trading_rules_with_evidence()

        self.assertEqual(len(rules), 1)
        occurrence = rules[0]["evidence"][0]["evidence"]["occurrences"][0]
        self.assertEqual(
            occurrence["transcript_context"],
            "Original context snapshot saved with the rule."
        )
        self.assertEqual(
            occurrence["transcription_diagnostics"],
            {
                "detected_language": "ur",
                "language_probability": 0.95,
                "avg_logprob": -0.2
            }
        )

    def test_legacy_rule_source_link_is_migrated_without_fabricating_evidence(self):
        lesson_id = lesson_database.save_lesson("Older lesson", [], {}, [])
        with database_connection(self.database_path) as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO trading_rules
                (rule_name, rule_description, source_lesson_id, verified)
                VALUES (?, ?, ?, ?)
            """, ("Legacy rule", "Wait for a clear breakout.", lesson_id, 0))
            rule_id = cursor.lastrowid

        lesson_database.initialize_database()
        lesson_database.initialize_database()

        evidence = lesson_database.get_trading_rule_evidence(rule_id)
        summaries = lesson_database.get_trading_rules_with_evidence()
        summary = next(rule for rule in summaries if rule["id"] == rule_id)

        self.assertEqual(len(evidence), 1)
        self.assertTrue(evidence[0]["evidence"]["legacy_source_link_only"])
        self.assertEqual(evidence[0]["evidence"]["evidence_type"], "legacy_source_link")
        self.assertEqual(evidence[0]["source_lesson_id"], lesson_id)
        self.assertEqual(summary["lesson_count"], 1)
        self.assertEqual(summary["evidence_count"], 0)
        self.assertEqual(summary["legacy_source_count"], 1)
        self.assertEqual(summary["frame_count"], 0)

    def test_rejecting_pending_candidate_does_not_save_trading_rule(self):
        lesson_database.save_lesson_with_rules(
            "Reject queue lesson", [], {}, [],
            [{
                "rule_text": "Avoid weak candles after a breakout.",
                "confidence_level": "review"
            }]
        )
        candidate = lesson_database.get_pending_rule_candidates()[0]

        rejected = lesson_database.reject_review_candidate(candidate["id"])

        with database_connection(self.database_path) as connection:
            rule_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]
            status = connection.execute(
                "SELECT status FROM rule_candidates WHERE id = ?",
                (candidate["id"],)
            ).fetchone()[0]

        self.assertTrue(rejected)
        self.assertEqual(rule_count, 0)
        self.assertEqual(status, "rejected")
        self.assertEqual(lesson_database.get_pending_rule_candidates(), [])

    def test_direct_review_approval_stores_lesson_evidence(self):
        lesson_id = lesson_database.save_lesson_with_rules("Direct approval lesson", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [], [], market_type="binary_options_live")
        rule = {
            "rule_text": "Wait for the candle to close beyond resistance.",
            "confidence_level": "review",
            "related_frames": [{"path": "frames/direct.jpg", "timestamp": 18.0}]
        }

        self.assertTrue(lesson_database.approve_review_rule(
            rule, lesson_id, visual_evidence_reviewed=True
        ))

        with database_connection(self.database_path) as connection:
            rule_id, verified = connection.execute(
                "SELECT id, verified FROM trading_rules"
            ).fetchone()

        evidence = lesson_database.get_trading_rule_evidence(rule_id)
        self.assertEqual(verified, 1)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]["source_lesson_id"], lesson_id)
        self.assertEqual(
            evidence[0]["evidence"]["related_frames"][0]["path"],
            "frames/direct.jpg"
        )

    def test_direct_review_duplicate_does_not_verify_unreviewed_canonical_source(self):
        rule_text = "Wait for a confirmed retest before entering."
        first_lesson = lesson_database.save_lesson_with_rules(
            "Direct original lesson", [], {}, [],
            [{"rule_text": rule_text, "confidence_level": "strong"}], market_type="binary_options_live"
        )
        second_lesson = lesson_database.save_lesson_with_rules(
            "Direct duplicate lesson", [], {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            }, [], [], market_type="binary_options_live"
        )
        rule = {
            "rule_text": rule_text,
            "confidence_level": "review",
            "related_frames": [{"path": "frames/direct_duplicate.jpg", "timestamp": 21.0}]
        }

        self.assertTrue(lesson_database.approve_review_rule(
            rule, second_lesson, visual_evidence_reviewed=True
        ))

        with database_connection(self.database_path) as connection:
            rule_id, source_lesson_id, verified = connection.execute(
                "SELECT id, source_lesson_id, verified FROM trading_rules"
            ).fetchone()

        evidence = lesson_database.get_trading_rule_evidence(rule_id)
        self.assertEqual(source_lesson_id, first_lesson)
        self.assertEqual(verified, 0)
        self.assertEqual(
            [item["source_lesson_id"] for item in evidence],
            [first_lesson, second_lesson]
        )
        self.assertEqual(
            evidence[1]["evidence"]["related_frames"][0]["path"],
            "frames/direct_duplicate.jpg"
        )

    def test_strong_rule_cannot_use_review_approval_path(self):
        lesson_id = lesson_database.save_lesson("Approval gate", [], {}, [])
        rule = {
            "rule_text": "If price reaches support, wait for confirmation.",
            "confidence_level": "strong"
        }

        approved = lesson_database.approve_review_rule(rule, lesson_id)

        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]

        self.assertFalse(approved)
        self.assertEqual(count, 0)


    def test_pending_review_ignores_malformed_chart_frame_shapes(self):
        lesson_database.save_lesson_with_rules(
            "Malformed pending frame evidence",
            [],
            {},
            [],
            [{
                "rule_text": "Wait for a candle close after the breakout.",
                "confidence_level": "review",
                "related_frames": "not-a-list",
                "occurrences": [
                    None,
                    "invalid",
                    {"related_frames": "also-not-a-list"},
                    {"related_frames": [None, "bad-frame", {"path": "frames/good.jpg"}]}
                ]
            }]
        )

        pending = lesson_database.get_pending_rule_candidates()
        evidence = pending[0]["evidence"]

        self.assertEqual(evidence["related_frames"], [])
        self.assertEqual(evidence["occurrences"], [
            {"related_frames": []},
            {"related_frames": [{"path": "frames/good.jpg"}]}
        ])

    def test_saved_rule_library_ignores_malformed_frame_shapes(self):
        import json
        lesson_id = lesson_database.save_lesson(
            "Malformed saved evidence lesson",
            [{"text": "Wait for a candle close."}],
            {},
            []
        )
        with database_connection(self.database_path) as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO trading_rules
                (rule_name, rule_description, source_lesson_id, verified)
                VALUES (?, ?, ?, ?)
            """, ("Malformed evidence", "Wait for a candle close.", lesson_id, 0))
            rule_id = cursor.lastrowid
            cursor.execute("""
                INSERT INTO trading_rule_evidence
                (trading_rule_id, source_lesson_id, evidence_json)
                VALUES (?, ?, ?)
            """, (
                rule_id,
                lesson_id,
                json.dumps({
                    "related_frames": "not-a-list",
                    "occurrences": [
                        None,
                        "invalid",
                        {"related_frames": "also-not-a-list"}
                    ]
                })
            ))

        rules = lesson_database.get_trading_rules_with_evidence()
        saved = next(rule for rule in rules if rule["id"] == rule_id)

        self.assertEqual(saved["frame_count"], 0)
        evidence = saved["evidence"][0]["evidence"]
        self.assertEqual(evidence["related_frames"], [])
        self.assertEqual(evidence["occurrences"], [
            {"related_frames": []}
        ])

    def test_rule_evidence_retrieval_handles_malformed_json_shapes(self):
        lesson_id = lesson_database.save_lesson(
            "Malformed evidence retrieval", [], {}, []
        )
        with database_connection(self.database_path) as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO trading_rules
                (rule_name, rule_description, source_lesson_id, verified)
                VALUES (?, ?, ?, ?)
            """, ("Evidence rule", "Wait for confirmation.", lesson_id, 0))
            rule_id = cursor.lastrowid
            for payload in ("{", "[]", "null", '"text"'):
                cursor.execute("""
                    INSERT INTO trading_rule_evidence
                    (trading_rule_id, source_lesson_id, evidence_json)
                    VALUES (?, ?, ?)
                """, (rule_id, lesson_id, payload))

        evidence = lesson_database.get_trading_rule_evidence(rule_id)

        self.assertEqual(len(evidence), 4)
        for item in evidence:
            self.assertEqual(item["evidence"], {
                "evidence_type": "lesson_evidence"
            })

    def test_non_string_transcript_text_is_safe_in_evidence_context(self):
        lesson_database.save_lesson_with_rules(
            "Non-string transcript text",
            [{"text": 123}],
            {},
            [],
            [
                {
                    "rule_text": "Wait for a confirmed breakout before entering.",
                    "confidence_level": "strong",
                    "occurrences": [{"source_segment_index": 0}]
                },
                {
                    "rule_text": "Wait for the retest after a breakout.",
                    "confidence_level": "review",
                    "occurrences": [{"source_segment_index": 0}]
                }
            ], market_type="binary_options_live"
        )

        saved_rules = lesson_database.get_trading_rules_with_evidence()
        pending_rules = lesson_database.get_pending_rule_candidates()

        saved_context = saved_rules[0]["evidence"][0]["evidence"]["occurrences"][0]
        pending_context = pending_rules[0]["evidence"]["occurrences"][0]
        self.assertEqual(saved_context["transcript_context"], "")
        self.assertEqual(pending_context["transcript_context"], "")

    def test_review_candidate_with_malformed_evidence_json_fails_closed(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Malformed approval evidence", [],
            {"market_type": "binary_options_live",
             "transcription_review_status": "reviewed_against_audio"}, [],
            [], market_type="binary_options_live")
        rule_text = "Wait for confirmation after a breakout."
        with database_connection(self.database_path) as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json)
                VALUES (?, ?, ?, ?)
            """, (
                lesson_id, rule_text,
                " ".join(rule_text.casefold().split()), "{invalid-json"
            ))
            candidate_id = cursor.lastrowid

        self.assertFalse(lesson_database.approve_review_candidate(candidate_id))
        self.assertEqual(len(lesson_database.get_pending_rule_candidates()), 1)
        with database_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM trading_rules").fetchone()[0],
                0
            )

    def test_malformed_transcription_diagnostics_are_normalized(self):
        lesson_database.save_lesson_with_rules(
            "Malformed ASR diagnostics",
            [],
            {},
            [],
            [
                {
                    "rule_text": "Wait for a confirmed breakout before entering.",
                    "confidence_level": "strong",
                    "occurrences": [{
                        "transcription_diagnostics": "invalid-diagnostics"
                    }]
                },
                {
                    "rule_text": "Wait for a retest after the breakout.",
                    "confidence_level": "review",
                    "occurrences": [{
                        "transcription_diagnostics": ["invalid-diagnostics"]
                    }]
                }
            ], market_type="binary_options_live"
        )

        saved_rules = lesson_database.get_trading_rules_with_evidence()
        pending_rules = lesson_database.get_pending_rule_candidates()

        saved_occurrence = saved_rules[0]["evidence"][0]["evidence"]["occurrences"][0]
        pending_occurrence = pending_rules[0]["evidence"]["occurrences"][0]
        self.assertEqual(saved_occurrence["transcription_diagnostics"], {})
        self.assertEqual(pending_occurrence["transcription_diagnostics"], {})


    def test_lesson_save_skips_malformed_rule_record_shapes(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Malformed rule records",
            [],
            {},
            [],
            [
                None,
                "not-a-rule",
                {"confidence_level": "strong", "rule_text": 123},
                {"confidence_level": "review", "rule_text": ""},
                {
                    "confidence_level": "strong",
                    "rule_text": "If price reaches support, wait for confirmation."
                },
                {
                    "confidence_level": "review",
                    "rule_text": "If price breaks resistance, watch momentum."
                }
            ], market_type="binary_options_live"
        )

        with database_connection(self.database_path) as connection:
            saved_rules = connection.execute(
                "SELECT rule_description FROM trading_rules"
            ).fetchall()
            candidates = connection.execute(
                "SELECT rule_text FROM rule_candidates WHERE source_lesson_id = ?",
                (lesson_id,)
            ).fetchall()

        self.assertEqual(
            saved_rules,
            [("If price reaches support, wait for confirmation.",)]
        )
        self.assertEqual(
            candidates,
            [("If price breaks resistance, watch momentum.",)]
        )


    def test_review_approval_rejects_malformed_legacy_rule_text_safely(self):
        lesson_id = lesson_database.save_lesson(
            "Malformed legacy candidate", [], {}, []
        )
        with database_connection(self.database_path) as connection:
            cursor = connection.cursor()
            cursor.execute("""
                INSERT INTO rule_candidates
                (source_lesson_id, rule_text, normalized_text, evidence_json)
                VALUES (?, ?, ?, ?)
            """, (lesson_id, "   ", "", "{}"))
            candidate_id = cursor.lastrowid

            cursor.execute("""
                INSERT INTO trading_rules
                (rule_name, rule_description, source_lesson_id, verified)
                VALUES (?, ?, ?, ?)
            """, ("Legacy rule", "", lesson_id, 0))

        self.assertFalse(
            lesson_database.approve_review_candidate(candidate_id)
        )
        pending = lesson_database.get_pending_rule_candidates()
        self.assertEqual([item["id"] for item in pending], [candidate_id])



    def test_get_lesson_evidence_returns_saved_transcript_and_frames(self):
        transcript = [{"start": 2.0, "end": 4.0, "text": "Teacher explanation."}]
        frames = [{"path": "frames/chart.jpg", "timestamp": 3.0}]
        video_info = {"market_type": "binary_options_live"}
        lesson_id = lesson_database.save_lesson(
            "Evidence lookup", transcript, video_info, frames
        )

        result = lesson_database.get_lesson_evidence(lesson_id)

        self.assertEqual(result["transcript"], transcript)
        self.assertEqual(result["frames"], frames)
        self.assertEqual(result["video_info"], video_info)
        self.assertIsNone(lesson_database.get_lesson_evidence(999999))
        self.assertIsNone(lesson_database.get_lesson_evidence(True))

    def test_lesson_ingestion_builds_strategy_record_from_explicit_binary_options_live_context(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Live Binary Options strategy lesson",
            [{"start": 10.0, "end": 15.0, "text": "Breakout and retest on 15m at support."}],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": "On 15m trend, wait for breakout and retest at support.",
                "confidence_level": "review",
                "source_excerpt": "Breakout and retest on 15m at support.",
                "start": 10.0,
                "end": 15.0,
                "source_segment_index": 0,
                "related_frames": [{"path": "frames/setup.jpg", "timestamp": 12.0}]
            }],
            market_type="binary_options_live"
        )

        pending = lesson_database.get_strategy_records("pending")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["source_lesson_id"], lesson_id)
        strategy = pending[0]["strategy"]
        self.assertEqual(strategy["source_lesson_id"], lesson_id)
        self.assertEqual(strategy["market_type"], "binary_options_live")
        self.assertTrue(strategy["eligible_for_strategy_learning"])
        self.assertIn("breakout_retest", strategy["concepts"])
        self.assertIn("support_resistance", strategy["concepts"])
        self.assertEqual([item["value"] for item in strategy["timeframes"]], [15])
        self.assertEqual(
            strategy["source_evidence"]["related_frames"][0]["path"],
            "frames/setup.jpg"
        )
        self.assertFalse(lesson_database.approve_strategy_record(pending[0]["id"]))
        self.assertTrue(lesson_database.approve_strategy_record(
            pending[0]["id"], visual_evidence_reviewed=True
        ))

    def test_strategy_with_focused_video_requires_video_review_and_existing_clip(self):
        clip_path = os.path.join(self.temp_dir.name, "strategy-moment.mp4")
        with open(clip_path, "wb") as clip:
            clip.write(b"focused strategy video")
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Focused strategy video approval",
            video_info={"transcription_review_status": "reviewed_against_audio"},
        )
        record_id = lesson_database.save_strategy_record({
            "source_lesson_id": lesson_id,
            "source_rule_id": None,
            "source_rule_text": "Support reclaim after failed breakdown [episode test-clip]",
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "source_evidence": {
                "evidence_type": "machine_generated_teacher_episode",
                "start": 1.0,
                "end": 4.0,
                "source_excerpt": "Teacher explains the failed breakdown and reclaim.",
                "occurrences": [{
                    "start": 1.0,
                    "end": 4.0,
                    "transcript_context": "Teacher explains the failed breakdown and reclaim.",
                    "related_frames": [],
                }],
                "strategy_video_clips": [{"path": clip_path}],
            },
            "human_verified": False,
            "needs_human_review": True,
            "approved_for_signal_engine": False,
        })

        self.assertFalse(lesson_database.approve_strategy_record(
            record_id, video_evidence_reviewed=False
        ))
        self.assertTrue(lesson_database.approve_strategy_record(
            record_id, video_evidence_reviewed=True
        ))

    def test_strategy_video_cannot_be_approved_when_focused_clip_is_missing(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Missing focused strategy video",
            video_info={"transcription_review_status": "reviewed_against_audio"},
        )
        record_id = lesson_database.save_strategy_record({
            "source_lesson_id": lesson_id,
            "source_rule_id": None,
            "source_rule_text": "Failed support break and reclaim [episode missing-clip]",
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "source_evidence": {
                "evidence_type": "machine_generated_teacher_episode",
                "start": 1.0,
                "end": 4.0,
                "source_excerpt": "Teacher explains the failed breakdown and reclaim.",
                "occurrences": [{
                    "start": 1.0,
                    "end": 4.0,
                    "transcript_context": "Teacher explains the failed breakdown and reclaim.",
                    "related_frames": [],
                }],
                "strategy_video_clips": [{
                    "path": os.path.join(self.temp_dir.name, "missing.mp4")
                }],
            },
            "human_verified": False,
            "needs_human_review": True,
            "approved_for_signal_engine": False,
        })

        self.assertFalse(lesson_database.approve_strategy_record(
            record_id, video_evidence_reviewed=True
        ))

    def test_signal_approval_is_separate_from_observation_review_and_can_be_revoked(self):
        frame_path = os.path.join(self.temp_dir.name, "signal-frame.jpg")
        with open(frame_path, "wb") as frame:
            frame.write(b"reviewed test chart frame")
        lesson_database.save_lesson_with_rules(
            "Signal approval source", [],
            {"market_type": "binary_options_live",
             "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": "Wait for a confirmed breakout retest before entering.",
                "confidence_level": "review",
                "source_excerpt": "Teacher explains the confirmed breakout retest before entering.",
                "start": 2.0,
                "end": 5.0,
                "related_frames": [{"path": frame_path, "timestamp": 3.0}]
            }],
            market_type="binary_options_live"
        )
        pending = lesson_database.get_strategy_records("pending")[0]
        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT structured_json FROM strategy_records WHERE id = ?",
                (pending["id"],)
            ).fetchone()
            structured = json.loads(row[0])
            structured["condition"] = "price closes above the reviewed resistance level"
            structured["action"] = "enter only after the confirmed retest"
            structured["parse_status"] = "explicit_conditional"
            connection.execute(
                "UPDATE strategy_records SET structured_json = ? WHERE id = ?",
                (json.dumps(structured), pending["id"])
            )

        self.assertTrue(lesson_database.approve_strategy_record(
            pending["id"], visual_evidence_reviewed=True
        ))
        approved = lesson_database.get_strategy_records("approved")[0]
        self.assertIsNone(approved["strategy"].get("signal_approved"))

        arguments = {
            "record_id": pending["id"],
            "source_excerpt": "Teacher confirms the breakout and waits for the retest.",
            "condition": "price closes above the reviewed resistance level",
            "action": "enter only after the confirmed retest",
            "expiry_seconds": 60,
            "source_excerpt_reviewed": True,
            "entry_conditions_reviewed": True,
            "expiry_reviewed": True,
            "chart_frames_reviewed": True,
            "signal_direction": "CALL",
            "signal_conditions": [{
                "left": "latest.close",
                "operator": "gt",
                "right": {"field": "previous.high"},
            }],
        }
        self.assertFalse(lesson_database.approve_strategy_for_signals(
            **{**arguments, "signal_conditions": []}
        ))
        self.assertFalse(lesson_database.approve_strategy_for_signals(
            **{**arguments, "signal_conditions": [{
                "left": "latest.close", "operator": "unknown",
                "right": {"field": "previous.close"},
            }]}
        ))
        self.assertFalse(lesson_database.approve_strategy_for_signals(
            **{**arguments, "signal_conditions": [{
                "left": ["latest.close"], "operator": "gt",
                "right": {"field": "previous.close"},
            }]}
        ))
        self.assertFalse(lesson_database.approve_strategy_for_signals(
            **{**arguments, "expiry_seconds": 0}
        ))
        self.assertFalse(lesson_database.approve_strategy_for_signals(
            **{**arguments, "expiry_reviewed": False}
        ))
        self.assertFalse(lesson_database.approve_strategy_for_signals(
            **{**arguments, "chart_frames_reviewed": False}
        ))
        self.assertTrue(lesson_database.approve_strategy_for_signals(**arguments))

        signal_ready = lesson_database.get_strategy_records("approved")[0]["strategy"]
        self.assertTrue(signal_ready["signal_approved"])
        self.assertTrue(signal_ready["source_evidence"]["evidence_checked"])
        self.assertEqual(signal_ready["expiry_seconds"], 60)
        self.assertTrue(signal_ready["signal_approval"]["source_excerpt_reviewed"])
        self.assertTrue(signal_ready["signal_approval"]["entry_conditions_reviewed"])
        self.assertTrue(signal_ready["signal_approval"]["expiry_reviewed"])
        self.assertTrue(signal_ready["signal_approval"]["structured_logic_reviewed"])
        self.assertEqual(signal_ready["signal_logic"], {
            "version": 1,
            "direction": "CALL",
            "conditions": [{
                "left": "latest.close",
                "operator": "gt",
                "right": {"field": "previous.high"},
            }],
        })

        self.assertTrue(lesson_database.revoke_strategy_signal_approval(pending["id"]))
        revoked = lesson_database.get_strategy_records("approved")[0]["strategy"]
        self.assertFalse(revoked["signal_approved"])
        self.assertFalse(revoked["signal_approval"]["approved_for_signal_generation"])
        self.assertFalse(lesson_database.revoke_strategy_signal_approval(pending["id"]))

    def test_strategy_approval_requires_visual_review_for_linked_frames(self):
        lesson_database.save_lesson_with_rules(
            "Strategy visual gate", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": "Wait for a confirmed breakout retest.",
                "confidence_level": "review",
                "source_excerpt": "Teacher explains the confirmed breakout retest.",
                "start": 2.0,
                "end": 5.0,
                "related_frames": [{"path": "frames/setup.jpg", "timestamp": 3.0}]
            }],
            market_type="binary_options_live"
        )
        pending = lesson_database.get_strategy_records("pending")[0]
        self.assertFalse(lesson_database.approve_strategy_record(pending["id"]))
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 1)
        self.assertTrue(lesson_database.approve_strategy_record(
            pending["id"], visual_evidence_reviewed=True
        ))
        approved = lesson_database.get_strategy_records("approved")[0]
        attestation = approved["strategy"]["source_evidence"]["review_attestation"]
        self.assertTrue(attestation["linked_chart_frames_checked"])
        self.assertEqual(attestation["visual_evidence_status"], "reviewed")

    def test_strong_strategy_record_links_to_its_saved_trading_rule(self):
        lesson_database.save_lesson_with_rules(
            "Linked strong strategy",
            [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": "If price reaches support, wait for confirmation.",
                "confidence_level": "strong",
                "source_excerpt": "If price reaches support, wait for confirmation.",
                "start": 3.0,
                "end": 6.0
            }],
            market_type="binary_options_live"
        )

        with database_connection(self.database_path) as connection:
            rule_id = connection.execute(
                "SELECT id FROM trading_rules"
            ).fetchone()[0]
        pending_strategy = lesson_database.get_strategy_records("pending")[0]
        self.assertEqual(pending_strategy["strategy"]["source_rule_id"], rule_id)
        self.assertTrue(lesson_database.approve_strategy_record(pending_strategy["id"]))
        with database_connection(self.database_path) as connection:
            verified = connection.execute(
                "SELECT verified FROM trading_rules WHERE id = ?",
                (rule_id,)
            ).fetchone()[0]
        self.assertEqual(verified, 1)

    def test_strategy_review_verifies_rule_when_all_its_source_frames_are_checked(self):
        lesson_database.save_lesson_with_rules(
            "Strong rule with chart evidence", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": "Wait for a confirmed retest before entering.",
                "confidence_level": "strong",
                "source_excerpt": "Wait for a confirmed retest before entering.",
                "start": 3.0,
                "end": 6.0,
                "related_frames": [{"path": "frames/strong.jpg", "timestamp": 4.0}]
            }],
            market_type="binary_options_live"
        )
        pending = lesson_database.get_strategy_records("pending")[0]
        self.assertTrue(lesson_database.approve_strategy_record(
            pending["id"], visual_evidence_reviewed=True
        ))
        with database_connection(self.database_path) as connection:
            verified = connection.execute("SELECT verified FROM trading_rules").fetchone()[0]
        self.assertEqual(verified, 1)

    def test_strategy_review_does_not_verify_duplicate_rule_with_other_unreviewed_frames(self):
        rule_text = "Wait for a confirmed retest before entering."
        lesson_database.save_lesson_with_rules(
            "First strong source with chart", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "source_excerpt": rule_text,
                "start": 3.0,
                "end": 6.0,
                "related_frames": [{"path": "frames/first_strong.jpg", "timestamp": 4.0}]
            }],
            market_type="binary_options_live"
        )
        second_lesson = lesson_database.save_lesson_with_rules(
            "Second duplicate source without chart", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"},
            [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "source_excerpt": rule_text,
                "start": 8.0,
                "end": 11.0
            }],
            market_type="binary_options_live"
        )
        pending = next(
            item for item in lesson_database.get_strategy_records("pending")
            if item["source_lesson_id"] == second_lesson
        )
        self.assertEqual(pending["source_market_type"], "binary_options_live")
        self.assertIs(pending["source_market_confirmed"], True)
        self.assertEqual(
            pending["transcription_review_status"], "reviewed_against_audio"
        )
        self.assertEqual(pending["strategy"]["market_type"], "binary_options_live")
        self.assertIs(pending["strategy"]["eligible_for_strategy_learning"], True)
        self.assertEqual(
            pending["strategy"]["source_evidence"]["start"], 8.0
        )
        self.assertTrue(lesson_database.approve_strategy_record(pending["id"]))
        with database_connection(self.database_path) as connection:
            verified = connection.execute("SELECT verified FROM trading_rules").fetchone()[0]
        self.assertEqual(verified, 0)
        approved = lesson_database.get_strategy_records("approved")[0]
        self.assertEqual(
            approved["strategy"]["source_evidence"]["review_attestation"]
            ["canonical_rule_review_status"],
            "existing_chart_evidence_not_reviewed"
        )

    def test_saved_rule_verification_requires_every_source_and_all_chart_frames(self):
        rule_text = "Wait for a confirmed retest before entering."
        first_lesson = lesson_database.save_lesson_with_rules(
            "Reviewed source with chart", [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            },
            [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "source_excerpt": rule_text,
                "start": 4.0, "end": 6.0,
                "related_frames": [{"path": "frames/source_one.jpg", "timestamp": 5.0}]
            }],
            market_type="binary_options_live"
        )
        second_lesson = lesson_database.save_lesson_with_rules(
            "Second source needs audio review", [],
            {"market_type": "binary_options_live"},
            [],
            [{
                "rule_text": rule_text,
                "confidence_level": "strong",
                "source_excerpt": rule_text,
                "start": 7.0, "end": 9.0,
                "related_frames": [{"path": "frames/source_two.jpg", "timestamp": 8.0}]
            }],
            market_type="binary_options_live"
        )
        with database_connection(self.database_path) as connection:
            rule_id = connection.execute(
                "SELECT id FROM trading_rules"
            ).fetchone()[0]

        self.assertFalse(
            lesson_database.approve_saved_trading_rule(
                rule_id, visual_evidence_reviewed=True
            )
        )
        self.mark_transcript_reviewed(second_lesson)
        self.assertFalse(lesson_database.approve_saved_trading_rule(rule_id))
        self.assertTrue(
            lesson_database.approve_saved_trading_rule(
                rule_id, visual_evidence_reviewed=True
            )
        )
        saved = lesson_database.get_trading_rules_with_evidence()[0]
        self.assertTrue(saved["verified"])
        self.assertEqual(
            {item["source_lesson_id"] for item in saved["evidence"]},
            {first_lesson, second_lesson}
        )
        self.assertTrue(all(
            item["evidence"]["review_attestation"]["all_rule_source_occurrences_reviewed"]
            for item in saved["evidence"]
        ))
        self.assertTrue(all(
            item["source_market_type"] == "binary_options_live"
            and item["source_market_confirmed"] is True
            and item["transcription_review_status"] == "reviewed_against_audio"
            for item in saved["evidence"]
        ))

    def test_saved_rule_without_chart_frames_can_be_verified_after_audio_review(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Audio-only saved rule", [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio"
            },
            [],
            [{
                "rule_text": "Wait for a candle close beyond resistance.",
                "confidence_level": "strong",
                "source_excerpt": "Wait for a candle close beyond resistance.",
                "start": 1.0, "end": 2.0
            }],
            market_type="binary_options_live"
        )
        with database_connection(self.database_path) as connection:
            rule_id = connection.execute(
                "SELECT id FROM trading_rules WHERE source_lesson_id = ?",
                (lesson_id,)
            ).fetchone()[0]
        self.assertTrue(
            lesson_database.approve_saved_trading_rule(
                rule_id, visual_evidence_reviewed=False
            )
        )
        saved = lesson_database.get_trading_rules_with_evidence()[0]
        attestation = saved["evidence"][0]["evidence"]["review_attestation"]
        self.assertEqual(attestation["visual_evidence_status"], "no_linked_chart_frames")

    def test_lesson_ingestion_archives_otc_strategy_as_excluded(self):
        lesson_database.save_lesson_with_rules(
            "OTC strategy lesson",
            [],
            {},
            [],
            [{"rule_text": "Gap filling after an error candle.", "confidence_level": "review"}],
            market_type="otc"
        )

        self.assertEqual(lesson_database.get_strategy_records("pending"), [])
        excluded = lesson_database.get_strategy_records("excluded")
        self.assertEqual(len(excluded), 1)
        self.assertFalse(excluded[0]["strategy"]["eligible_for_strategy_learning"])
        with database_connection(self.database_path) as connection:
            trading_rule_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]
            review_candidate_count = connection.execute(
                "SELECT COUNT(*) FROM rule_candidates"
            ).fetchone()[0]
        self.assertEqual(trading_rule_count, 0)
        self.assertEqual(review_candidate_count, 0)

    def test_lesson_ingestion_rejects_conflicting_source_market_metadata(self):
        for explicit_market, source_market in (
            ("binary_options_live", "otc"),
            ("otc", "binary_options_live"),
            ("binary_options_live", "unknown"),
        ):
            with self.subTest(explicit_market=explicit_market, source_market=source_market):
                with self.assertRaisesRegex(ValueError, "conflicts with"):
                    lesson_database.save_lesson_with_rules(
                        "Conflicting market metadata",
                        [],
                        {"market_type": source_market},
                        [],
                        [{
                            "rule_text": "Wait for a confirmed breakout.",
                            "confidence_level": "strong"
                        }],
                        market_type=explicit_market,
                    )

        with database_connection(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM lessons"
            ).fetchone()[0]
        self.assertEqual(count, 0)

    def test_unknown_source_market_is_kept_pending_when_no_market_is_asserted(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Explicitly unknown source market",
            [],
            {"market_type": "unknown"},
            [],
            [{
                "rule_text": "Wait for a confirmed breakout.",
                "confidence_level": "strong"
            }],
            market_type=None,
        )
        with database_connection(self.database_path) as connection:
            saved_rules = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]
        pending = lesson_database.get_strategy_records("pending")
        self.assertEqual(saved_rules, 0)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["source_lesson_id"], lesson_id)
        self.assertEqual(pending[0]["strategy"]["market_type"], "unknown")

    def test_lesson_ingestion_rejects_invalid_source_market_metadata(self):
        with self.assertRaisesRegex(ValueError, "video_info.market_type"):
            lesson_database.save_lesson_with_rules(
                "Invalid source market metadata",
                [],
                {"market_type": None},
                [],
                [],
                market_type="binary_options_live",
            )

    def test_lesson_ingestion_rejects_unsupported_market_type_before_saving(self):
        with self.assertRaises(ValueError):
            lesson_database.save_lesson_with_rules(
                "Unsupported market lesson", [], {}, [],
                [{"rule_text": "Wait for support.", "confidence_level": "review"}],
                market_type="crypto"
            )

        with database_connection(self.database_path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        self.assertEqual(count, 0)

    def test_unknown_market_does_not_auto_save_strong_rule_to_binary_options_live_library(self):
        lesson_id = lesson_database.save_lesson_with_rules(
            "Unknown market strong candidate",
            [],
            {},
            [],
            [{
                "rule_text": "If price reaches support, wait for confirmation.",
                "confidence_level": "strong"
            }]
        )

        with database_connection(self.database_path) as connection:
            trading_rule_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]

        self.assertEqual(trading_rule_count, 0)
        pending = lesson_database.get_strategy_records("pending")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["source_lesson_id"], lesson_id)
        self.assertEqual(pending[0]["strategy"]["market_type"], "unknown")
        self.assertIsNone(pending[0]["strategy"]["eligible_for_strategy_learning"])

    def test_lesson_ingestion_keeps_unspecified_market_context_pending(self):
        lesson_database.save_lesson_with_rules(
            "Unspecified market lesson",
            [],
            {},
            [],
            [{"rule_text": "Wait for a support retest.", "confidence_level": "review"}]
        )

        pending = lesson_database.get_strategy_records("pending")
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["strategy"]["market_type"], "unknown")
        self.assertIsNone(pending[0]["strategy"]["eligible_for_strategy_learning"])

    def test_strategy_records_are_persisted_once_with_pending_review(self):
        lesson_id = lesson_database.save_lesson("Strategy source", [], {}, [])
        record = {
            "schema_version": 1,
            "source_rule_text": "If price reaches support, wait for confirmation.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "needs_human_review": True,
            "source_evidence": {"start": 4.0, "end": 8.0}
        }

        first_id = lesson_database.save_strategy_record(record)
        second_id = lesson_database.save_strategy_record(record)
        pending = lesson_database.get_strategy_records("pending")

        self.assertEqual(first_id, second_id)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["id"], first_id)
        self.assertEqual(pending[0]["strategy"]["source_evidence"]["start"], 4.0)

    def test_otc_strategy_record_is_excluded_and_cannot_be_approved(self):
        lesson_id = lesson_database.save_lesson("OTC source", [], {}, [])
        record = {
            "source_rule_text": "Gap filling after breakout.",
            "source_lesson_id": lesson_id,
            "market_type": "otc",
            "eligible_for_strategy_learning": False,
            "human_verified": False,
            "source_evidence": {}
        }

        record_id = lesson_database.save_strategy_record(record)

        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        self.assertEqual(len(lesson_database.get_strategy_records("excluded")), 1)

    def test_strategy_record_requires_existing_lesson_and_valid_metadata(self):
        with self.assertRaises(sqlite3.IntegrityError):
            lesson_database.save_strategy_record({
                "source_rule_text": "Wait for support.",
                "source_lesson_id": 999999,
                "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
                "source_evidence": {}
            })

        lesson_id = lesson_database.save_lesson("Invalid metadata", [], {}, [])
        with self.assertRaises(ValueError):
            lesson_database.save_strategy_record({
                "source_rule_text": "Wait for support.",
                "source_lesson_id": lesson_id,
                "market_type": "binary_options_live",
                "eligible_for_strategy_learning": 0,
                "source_evidence": {}
            })

    def test_unknown_market_record_stays_pending_even_after_human_review(self):
        lesson_id = lesson_database.save_lesson("Unknown market source", [], {}, [])
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Wait for support.",
            "source_lesson_id": lesson_id,
            "market_type": "unknown",
            "eligible_for_strategy_learning": None,
            "human_verified": False,
            "source_evidence": {}
        })

        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 1)

    def test_strategy_relationship_waits_for_both_parent_records_to_be_approved(self):
        lesson_id = save_confirmed_binary_options_live_lesson("Relationship source", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [])
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence()
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Support holds before reversal."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Wait for a candle close confirmation."
        ))

        relationship = build_relationship_candidate(
            first_id,
            second_id,
            "confirmation",
            "The teacher explicitly links the close to the support reaction.",
            lesson_id,
            {"start": 10.0, "end": 13.0, "source_segment_index": 2, "transcript_excerpt": "Teacher explicitly links the rules.", "evidence_checked": True}
        )
        with self.assertRaises(ValueError):
            lesson_database.save_strategy_relationship(relationship)

        self.assertTrue(lesson_database.approve_strategy_record(first_id))
        self.assertTrue(lesson_database.approve_strategy_record(second_id))
        relationship_id = lesson_database.save_strategy_relationship(relationship)

        self.assertEqual(len(lesson_database.get_pending_strategy_relationships()), 1)
        self.assertTrue(lesson_database.approve_strategy_relationship(relationship_id))
        self.assertEqual(lesson_database.get_pending_strategy_relationships(), [])

    def test_strategy_record_approval_respects_known_source_duration(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Timed strategy source",
            [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio",
                "fps": 25.0,
                "frames": 100.0,
            },
            [],
        )
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "needs_human_review": True,
        }
        beyond_id = lesson_database.save_strategy_record(dict(
            base_record,
            source_rule_text="Evidence extends beyond source duration.",
            source_evidence={"start": 1.0, "end": 4.01, "source_excerpt": "Evidence extends beyond source duration."},
        ))
        boundary_id = lesson_database.save_strategy_record(dict(
            base_record,
            source_rule_text="Evidence ends at source duration.",
            source_evidence={"start": 1.0, "end": 4.0, "source_excerpt": "Evidence ends at source duration."},
        ))

        self.assertFalse(lesson_database.approve_strategy_record(beyond_id))
        self.assertTrue(lesson_database.approve_strategy_record(boundary_id))

    def test_strategy_relationship_requires_confirmed_market_on_relationship_source(self):
        parent_lesson_id = save_confirmed_binary_options_live_lesson(
            "Confirmed parent Live Binary Options source", [], {"market_type": "binary_options_live"}, []
        )
        relationship_lesson_id = lesson_database.save_lesson(
            "Legacy Live Binary Options relationship source", [],
            {"market_type": "binary_options_live"}, []
        )
        for text_value in (
            "Wait for a confirmed support reaction.",
            "Wait for a confirmed retest.",
        ):
            lesson_database.save_manual_strategy_observation(
                parent_lesson_id,
                text_value,
                "Teacher explicitly explains this Live Binary Options setup.",
                start=1,
                end=3,
                evidence_checked=True,
            )
        parents = lesson_database.get_approved_strategy_knowledge()
        self.assertEqual(len(parents), 2)
        relationship = build_relationship_candidate(
            parents[0]["id"],
            parents[1]["id"],
            "confirmation",
            "Teacher explicitly connects support to the retest.",
            relationship_lesson_id,
            {
                "start": 4.0,
                "end": 6.0,
                "transcript_excerpt": "Teacher connects support to the retest.",
                "evidence_checked": True,
            },
        )
        with self.assertRaisesRegex(ValueError, "explicitly confirmed Live Binary Options"):
            lesson_database.save_strategy_relationship(relationship)
        self.assertEqual(lesson_database.get_pending_strategy_relationships(), [])
        self.assertEqual(lesson_database.get_approved_strategy_relationships(), [])

    def test_strategy_relationship_approval_rejects_evidence_past_source_duration(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Timed relationship source",
            [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio",
                "fps": 25.0,
                "frames": 100.0,
            },
            [],
        )
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence(),
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="First duration-checked strategy."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Second duration-checked strategy."
        ))
        self.assertTrue(lesson_database.approve_strategy_record(first_id))
        self.assertTrue(lesson_database.approve_strategy_record(second_id))
        relationship = build_relationship_candidate(
            first_id,
            second_id,
            "confirmation",
            "Explicit teacher explanation.",
            lesson_id,
            {
                "start": 1.0,
                "end": 4.01,
                "transcript_excerpt": "Teacher explains this relationship.",
                "evidence_checked": True,
            },
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)

        self.assertFalse(
            lesson_database.approve_strategy_relationship(relationship_id)
        )
        self.assertEqual(len(lesson_database.get_pending_strategy_relationships()), 1)

    def test_strategy_relationship_approval_rejects_invalid_saved_timestamps(self):
        lesson_id = save_confirmed_binary_options_live_lesson("Invalid relationship timestamps", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [])
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence()
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="First verified strategy."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Second verified strategy."
        ))
        self.assertTrue(lesson_database.approve_strategy_record(first_id))
        self.assertTrue(lesson_database.approve_strategy_record(second_id))
        relationship = build_relationship_candidate(
            first_id, second_id, "confirmation", "Explicit teacher explanation.",
            lesson_id, {"start": 1.0, "end": 2.0, "transcript_excerpt": "Teacher explains this relationship.", "evidence_checked": True}
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)
        connection = lesson_database.connect_db()
        try:
            connection.execute(
                "UPDATE strategy_relationships SET evidence_json = ? WHERE id = ?",
                ('{"start": 2.0, "end": 2.0}', relationship_id)
            )
            connection.commit()
        finally:
            connection.close()

        self.assertFalse(
            lesson_database.approve_strategy_relationship(relationship_id)
        )
        self.assertEqual(len(lesson_database.get_pending_strategy_relationships()), 1)

    def test_strategy_relationship_rejects_oversized_timestamp_without_overflow(self):
        relationship = {
            "source_strategy_id": 1,
            "target_strategy_id": 2,
            "relation_type": "confirmation",
            "relationship_text": "Checked relationship.",
            "source_lesson_id": 1,
            "evidence": {
                "start": 10 ** 10000,
                "end": 10 ** 10001,
                "transcript_excerpt": "Teacher explanation.",
                "evidence_checked": True,
            },
        }
        with self.assertRaises(ValueError):
            lesson_database.save_strategy_relationship(relationship)

    def test_rejected_or_otc_strategy_records_cannot_be_linked(self):
        lesson_id = lesson_database.save_lesson("Excluded relationship parent", [], {}, [])
        eligible_id = lesson_database.save_strategy_record({
            "source_rule_text": "Eligible Live Binary Options strategy.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {}
        })
        otc_id = lesson_database.save_strategy_record({
            "source_rule_text": "OTC-only strategy.",
            "source_lesson_id": lesson_id,
            "market_type": "otc",
            "eligible_for_strategy_learning": False,
            "human_verified": False,
            "source_evidence": {}
        })
        relationship = build_relationship_candidate(
            eligible_id, otc_id, "alternative", "Explicit relation text.",
            lesson_id, {"start": 2.0, "end": 3.0, "transcript_excerpt": "Teacher explicitly relates these rules.", "evidence_checked": True}
        )

        with self.assertRaises(ValueError):
            lesson_database.save_strategy_relationship(relationship)

    def test_pending_relationship_cannot_be_saved_before_parent_approval(self):
        lesson_id = lesson_database.save_lesson("Pending relationship", [], {}, [])
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {}
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="First pending strategy."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Second pending strategy."
        ))
        relationship = build_relationship_candidate(
            first_id, second_id, "confirmation", "Explicit teacher explanation.",
            lesson_id, {"start": 1.0, "end": 2.0}
        )

        with self.assertRaises(ValueError):
            lesson_database.save_strategy_relationship(relationship)

        self.assertEqual(lesson_database.get_pending_strategy_relationships(), [])

    def test_verified_relationship_cannot_be_saved_before_parent_approval(self):
        lesson_id = lesson_database.save_lesson("Unapproved relationship", [], {}, [])
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {}
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="First strategy rule."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Second strategy rule."
        ))
        with self.assertRaises(ValueError):
            build_relationship_candidate(
                first_id, second_id, "prerequisite", "Explicit prerequisite.",
                lesson_id, {"start": 1.0, "end": 2.0}, human_verified=True
            )

    def test_strategy_relationship_preserves_evidence_and_prevents_duplicates(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Duplicate relationship", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, []
        )
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence()
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="First approved strategy."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Second approved strategy."
        ))
        self.assertTrue(lesson_database.approve_strategy_record(first_id))
        self.assertTrue(lesson_database.approve_strategy_record(second_id))
        relationship = build_relationship_candidate(
            first_id, second_id, "continuation", "Teacher explicitly describes continuation.",
            lesson_id, {"start": 5.0, "end": 7.0, "related_frames": ["frame.jpg"], "transcript_excerpt": "Teacher explicitly describes continuation.", "evidence_checked": True},
            human_verified=False
        )

        first_saved = lesson_database.save_strategy_relationship(relationship)
        second_saved = lesson_database.save_strategy_relationship(relationship)
        self.assertEqual(first_saved, second_saved)
        self.assertTrue(lesson_database.approve_strategy_relationship(first_saved))
        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT status, evidence_json FROM strategy_relationships WHERE id = ?",
                (first_saved,)
            ).fetchone()
        self.assertEqual(row[0], "approved")
        self.assertIn("frame.jpg", row[1])

    def test_strategy_record_can_be_rejected_without_deleting_evidence(self):
        lesson_id = lesson_database.save_lesson("Rejected strategy", [], {}, [])
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Wait for a weak candle to close.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {"start": 3.0, "end": 5.0}
        })

        self.assertTrue(lesson_database.reject_strategy_record(record_id))
        self.assertFalse(lesson_database.reject_strategy_record(record_id))
        rejected = lesson_database.get_strategy_records("rejected")
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["strategy"]["source_evidence"]["start"], 3.0)

    def test_pending_strategy_relationship_can_be_rejected(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Rejected relationship", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, []
        )
        base_record = {
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence()
        }
        first_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="First strategy."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base_record, source_rule_text="Second strategy."
        ))
        self.assertTrue(lesson_database.approve_strategy_record(first_id))
        self.assertTrue(lesson_database.approve_strategy_record(second_id))
        relationship = build_relationship_candidate(
            first_id, second_id, "alternative", "Teacher explicitly compares the two.",
            lesson_id, {"start": 4.0, "end": 6.0, "transcript_excerpt": "Teacher explicitly compares the two.", "evidence_checked": True}
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)

        self.assertTrue(lesson_database.reject_strategy_relationship(relationship_id))
        self.assertFalse(lesson_database.reject_strategy_relationship(relationship_id))
        self.assertEqual(lesson_database.get_pending_strategy_relationships(), [])

    def test_strategy_approval_rejects_forged_market_confirmation_on_legacy_lesson(self):
        lesson_id = lesson_database.save_lesson(
            "Forged strategy source",
            [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio",
                "market_type_explicitly_confirmed": True,
            },
            [],
        )
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Wait for a confirmed support retest.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {},
        })

        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 1)

    def test_strategy_record_approval_is_idempotent(self):
        lesson_id = save_confirmed_binary_options_live_lesson("Strategy approval", [], {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, [])
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Wait for a confirmed retest.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence()
        })

        self.assertTrue(lesson_database.approve_strategy_record(record_id))
        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        approved = lesson_database.get_strategy_records("approved")
        self.assertEqual(len(approved), 1)
        self.assertTrue(approved[0]["strategy"]["human_verified"])
        self.assertFalse(approved[0]["strategy"]["needs_human_review"])



    def test_legacy_review_approval_rejects_unverified_market_metadata(self):
        lesson_id = lesson_database.save_lesson(
            "Unverified Live Binary Options label",
            [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio",
                "market_type_explicitly_confirmed": True,
            },
            [],
        )
        rule = {
            "rule_text": "Wait for a confirmed breakout retest.",
            "confidence_level": "review",
        }
        self.assertFalse(lesson_database.approve_review_rule(rule, lesson_id))
        with database_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM trading_rules").fetchone()[0],
                0,
            )

    def test_legacy_review_approval_is_blocked_for_unreviewed_or_non_binary_options_live_lessons(self):
        rule = {"rule_text": "Wait for a confirmed retest.", "confidence_level": "review"}
        unreviewed = lesson_database.save_lesson(
            "Unreviewed Live Binary Options", [], {"market_type": "binary_options_live"}, []
        )
        otc = lesson_database.save_lesson(
            "OTC lesson", [], {
                "market_type": "otc",
                "transcription_review_status": "reviewed_against_audio"
            }, []
        )
        unknown = lesson_database.save_lesson("Unknown lesson", [], {}, [])

        for lesson_id in (unreviewed, otc, unknown):
            with self.subTest(lesson_id=lesson_id):
                self.assertFalse(lesson_database.approve_review_rule(rule, lesson_id))

        with database_connection(self.database_path) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM trading_rules").fetchone()[0],
                0
            )

    def test_legacy_review_approval_rejects_malformed_inputs(self):
        lesson_id = lesson_database.save_lesson("Malformed input", [], {}, [])
        self.assertFalse(lesson_database.approve_review_rule(None, lesson_id))
        self.assertFalse(lesson_database.approve_review_rule(
            {"confidence_level": "review", "rule_text": " "}, lesson_id
        ))
        self.assertFalse(lesson_database.approve_review_rule(
            {"confidence_level": "review", "rule_text": "Valid text"}, True
        ))


    def test_checked_manual_observation_requires_source_timestamps(self):
        lesson_id = lesson_database.save_lesson(
            "Checked manual observation timestamps", [], {"market_type": "binary_options_live"}, []
        )
        with self.assertRaises(ValueError):
            lesson_database.save_manual_strategy_observation(
                lesson_id,
                "Wait for a confirmed support retest.",
                "Teacher explains the support retest.",
                evidence_checked=True,
            )

    def test_manual_forex_observation_stays_pending_and_not_learner_eligible(self):
        lesson_id = lesson_database.save_lesson(
            "Manual Forex observation", [],
            {"market_type": "forex", "market_type_explicitly_confirmed": True}, []
        )
        result = lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed Forex support retest.",
            "Teacher explains the Forex support retest.",
            start=1,
            end=2,
            evidence_checked=True,
        )

        self.assertTrue(result["saved"])
        self.assertEqual(result["market_type"], "forex")
        self.assertEqual(result["status"], "pending")
        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])
        saved = lesson_database.get_strategy_records("pending")
        self.assertEqual(saved[0]["strategy"]["market_type"], "forex")
        self.assertTrue(saved[0]["strategy"]["human_verified"])
        self.assertTrue(saved[0]["strategy"]["needs_human_review"])
        self.assertIsNone(saved[0]["strategy"]["eligible_for_strategy_learning"])

    def test_manual_observation_handles_non_object_lesson_metadata_safely(self):
        lesson_id = lesson_database.save_lesson(
            "Malformed metadata lesson", [], {"market_type": "binary_options_live"}, []
        )
        with database_connection(self.database_path) as connection:
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                ("[]", lesson_id)
            )

        result = lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed support retest.",
            "Teacher explains a support retest.",
            start=1,
            end=2,
            evidence_checked=True,
        )

        self.assertTrue(result["saved"])
        self.assertEqual(result["market_type"], "unknown")
        self.assertEqual(result["status"], "pending")

    def test_manual_observation_links_chart_frames_from_checked_time_range(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Manual observation frame evidence",
            [],
            {"market_type": "binary_options_live"},
            [
                {"path": "frame_10.jpg", "timestamp": 10.0},
                {"path": "frame_12.jpg", "timestamp": 12.0},
                {"path": "frame_bad.jpg", "timestamp": "invalid"},
                {"path": "", "timestamp": 11.0},
                {"path": "frame_far.jpg", "timestamp": 30.0},
            ],
        )

        result = lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed support retest.",
            "Teacher explains the support retest after the level breaks.",
            start=9,
            end=13,
            evidence_checked=True,
        )

        self.assertTrue(result["saved"])
        record = lesson_database.get_strategy_records("approved")[0]["strategy"]
        related = record["source_evidence"]["related_frames"]
        self.assertEqual(
            [(frame["path"], frame["match_type"]) for frame in related],
            [
                ("frame_10.jpg", "within_observation"),
                ("frame_12.jpg", "within_observation"),
            ],
        )

    def test_manual_observation_uses_nearest_chart_frame_only_within_five_seconds(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Manual observation nearest frame",
            [],
            {"market_type": "binary_options_live"},
            [{"path": "frame_near.jpg", "timestamp": 15.0},
             {"path": "frame_far.jpg", "timestamp": 30.0}],
        )

        result = lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed support retest.",
            "Teacher explains the support retest.",
            start=10,
            end=12,
            evidence_checked=True,
        )

        self.assertTrue(result["saved"])
        record = lesson_database.get_strategy_records("approved")[0]["strategy"]
        related = record["source_evidence"]["related_frames"]
        self.assertEqual(len(related), 1)
        self.assertEqual(related[0]["path"], "frame_near.jpg")
        self.assertEqual(related[0]["match_type"], "nearest_fallback")

    def test_relationship_requires_checked_excerpt_and_binary_options_live_source_lesson(self):
        binary_options_live_lesson = save_confirmed_binary_options_live_lesson(
            "Live Binary Options relationship parent source", [],
            {"market_type": "binary_options_live", "transcription_review_status": "reviewed_against_audio"}, []
        )
        otc_lesson = lesson_database.save_lesson(
            "OTC relationship source", [], {"market_type": "otc"}, []
        )
        base = {
            "source_lesson_id": binary_options_live_lesson,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": reviewed_manual_source_evidence()
        }
        first_id = lesson_database.save_strategy_record(dict(
            base, source_rule_text="Live Binary Options support reaction."
        ))
        second_id = lesson_database.save_strategy_record(dict(
            base, source_rule_text="Live Binary Options retest confirmation."
        ))
        self.assertTrue(lesson_database.approve_strategy_record(first_id))
        self.assertTrue(lesson_database.approve_strategy_record(second_id))

        unchecked = build_relationship_candidate(
            first_id, second_id, "confirmation", "Teacher links support to retest.",
            binary_options_live_lesson,
            {"start": 1.0, "end": 3.0,
             "transcript_excerpt": "Teacher links support to retest.",
             "evidence_checked": False}
        )
        with self.assertRaises(ValueError):
            lesson_database.save_strategy_relationship(unchecked)

        otc_source = build_relationship_candidate(
            first_id, second_id, "confirmation", "Teacher links support to retest.",
            otc_lesson,
            {"start": 1.0, "end": 3.0,
             "transcript_excerpt": "Teacher links support to retest.",
             "evidence_checked": True}
        )
        with self.assertRaises(ValueError):
            lesson_database.save_strategy_relationship(otc_source)

    def test_approved_strategy_knowledge_excludes_pending_and_otc_records(self):
        binary_options_live_lesson = save_confirmed_binary_options_live_lesson(
            "Approved Live Binary Options observation", [],
            {"market_type": "binary_options_live"}, []
        )
        pending_lesson = lesson_database.save_lesson(
            "Pending Live Binary Options observation", [],
            {"market_type": "binary_options_live"}, []
        )
        otc_lesson = lesson_database.save_lesson(
            "OTC observation", [],
            {"market_type": "otc"}, []
        )
        lesson_database.save_manual_strategy_observation(
            binary_options_live_lesson, "Wait for a confirmed Live Binary Options retest.",
            "Teacher explicitly explains the Live Binary Options retest.",
            start=1, end=3, evidence_checked=True
        )
        lesson_database.save_manual_strategy_observation(
            pending_lesson, "Wait for a pending Live Binary Options confirmation.",
            "Unreviewed observation.",
            start=1, end=3, evidence_checked=False
        )
        lesson_database.save_manual_strategy_observation(
            otc_lesson, "Wait for an OTC retest.",
            "Teacher explains the OTC retest.",
            start=1, end=3, evidence_checked=True
        )

        approved = lesson_database.get_approved_strategy_knowledge()
        self.assertEqual(len(approved), 1)
        self.assertEqual(
            approved[0]["strategy"]["source_rule_text"],
            "Wait for a confirmed Live Binary Options retest."
        )
        self.assertTrue(approved[0]["strategy"]["human_verified"])
        self.assertEqual(approved[0]["strategy"]["market_type"], "binary_options_live")

    def test_approved_strategy_relationships_require_approved_eligible_parents(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Verified Live Binary Options source", [],
            {"market_type": "binary_options_live"}, []
        )
        for text_value in (
            "First approved Live Binary Options setup.",
            "Second approved Live Binary Options confirmation."
        ):
            lesson_database.save_manual_strategy_observation(
                lesson_id, text_value, "Teacher explicitly explains this setup.",
                start=1, end=3, evidence_checked=True
            )
        parents = lesson_database.get_approved_strategy_knowledge()
        self.assertEqual(len(parents), 2)
        relationship = build_relationship_candidate(
            parents[0]["id"], parents[1]["id"], "confirmation",
            "Teacher explicitly links the two Live Binary Options rules.",
            lesson_id,
            {"start": 4.0, "end": 6.0,
             "transcript_excerpt": "Teacher links the two rules.",
             "evidence_checked": True},
            human_verified=False,
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)
        self.assertTrue(lesson_database.approve_strategy_relationship(relationship_id))
        approved_relationships = lesson_database.get_approved_strategy_relationships()
        self.assertEqual(len(approved_relationships), 1)
        self.assertEqual(approved_relationships[0]["id"], relationship_id)


    def test_manual_observation_cannot_auto_approve_unconfirmed_legacy_binary_options_live(self):
        lesson_id = lesson_database.save_lesson(
            "Legacy Live Binary Options metadata only",
            [],
            {"market_type": "binary_options_live"},
            [],
        )
        result = lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed Live Binary Options support retest.",
            "Teacher explicitly explains the support retest.",
            start=1,
            end=3,
            evidence_checked=True,
        )
        self.assertEqual(result["market_type"], "unknown")
        self.assertEqual(result["status"], "pending")

        # Simulate an old approved row: retrieval must still fail closed.
        with database_connection(self.database_path) as connection:
            connection.execute(
                "UPDATE strategy_records SET status = 'approved' WHERE source_lesson_id = ?",
                (lesson_id,),
            )
        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])

    def test_approved_knowledge_rechecks_source_duration_at_retrieval(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Duration changes after approval", [],
            {"market_type": "binary_options_live", "fps": 25.0, "frames": 100.0}, []
        )
        lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed Live Binary Options support retest.",
            "Teacher explicitly explains the support retest.",
            start=1, end=3, evidence_checked=True,
        )
        self.assertEqual(len(lesson_database.get_approved_strategy_knowledge()), 1)

        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["frames"] = 50.0
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), lesson_id),
            )

        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])

    def test_approved_relationship_rechecks_source_duration_at_retrieval(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Relationship duration changes", [],
            {"market_type": "binary_options_live", "fps": 25.0, "frames": 100.0}, []
        )
        for text_value in (
            "First duration-checked Live Binary Options rule.",
            "Second duration-checked Live Binary Options rule.",
        ):
            lesson_database.save_manual_strategy_observation(
                lesson_id, text_value,
                "Teacher explicitly explains this Live Binary Options setup.",
                start=0.5, end=1.5, evidence_checked=True,
            )
        parents = lesson_database.get_approved_strategy_knowledge()
        relationship = build_relationship_candidate(
            parents[0]["id"], parents[1]["id"], "confirmation",
            "Teacher explicitly links these Live Binary Options rules.",
            lesson_id,
            {
                "start": 2.0, "end": 3.0,
                "transcript_excerpt": "Teacher links the two rules.",
                "evidence_checked": True,
            },
            human_verified=False,
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)
        self.assertTrue(lesson_database.approve_strategy_relationship(relationship_id))
        self.assertEqual(len(lesson_database.get_approved_strategy_relationships()), 1)

        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["frames"] = 50.0
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), lesson_id),
            )

        self.assertEqual(lesson_database.get_approved_strategy_relationships(), [])

    def test_approved_relationship_is_excluded_if_source_lesson_becomes_non_binary_options_live(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Live Binary Options relationship source", [],
            {"market_type": "binary_options_live"}, []
        )
        for text_value in (
            "First verified Live Binary Options rule.",
            "Second verified Live Binary Options rule."
        ):
            lesson_database.save_manual_strategy_observation(
                lesson_id, text_value,
                "Teacher explicitly explains this Live Binary Options setup.",
                start=1, end=3, evidence_checked=True
            )

        parents = lesson_database.get_approved_strategy_knowledge()
        self.assertEqual(len(parents), 2)
        relationship = build_relationship_candidate(
            parents[0]["id"], parents[1]["id"], "confirmation",
            "Teacher explicitly connects these Live Binary Options rules.",
            lesson_id,
            {
                "start": 4.0,
                "end": 6.0,
                "transcript_excerpt": "Teacher connects the two rules.",
                "evidence_checked": True,
            },
            human_verified=False,
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)
        self.assertTrue(lesson_database.approve_strategy_relationship(relationship_id))
        self.assertEqual(len(lesson_database.get_approved_strategy_relationships()), 1)

        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["market_type"] = "otc"
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), lesson_id),
            )

        self.assertEqual(lesson_database.get_approved_strategy_relationships(), [])


    def test_approved_knowledge_rejects_unchecked_directly_saved_record(self):
        lesson_id = lesson_database.save_lesson(
            "Unchecked approved-looking record", [],
            {"market_type": "binary_options_live"}, []
        )
        lesson_database.save_strategy_record({
            "source_rule_text": "This record must not reach the learner.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "needs_human_review": True,
            "source_evidence": {},
        })
        with database_connection(self.database_path) as connection:
            connection.execute(
                "UPDATE strategy_records SET status = 'approved'"
            )

        self.assertEqual(lesson_database.get_strategy_records("approved")[0]["status"], "approved")
        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])


    def test_approved_knowledge_requires_valid_timestamped_source_span(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Malformed evidence timing", [], {"market_type": "binary_options_live"}, []
        )
        result = lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for a confirmed Live Binary Options support retest.",
            "Teacher explicitly explains the support retest.",
            start=1, end=3, evidence_checked=True,
        )
        self.assertTrue(result["saved"])
        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT id, structured_json FROM strategy_records WHERE source_lesson_id = ? ORDER BY id DESC LIMIT 1",
                (lesson_id,),
            ).fetchone()
            record_id = row[0]
            strategy = json.loads(row[1])
            strategy["source_evidence"]["end"] = strategy["source_evidence"]["start"]
            connection.execute(
                "UPDATE strategy_records SET structured_json = ? WHERE id = ?",
                (json.dumps(strategy), record_id),
            )
        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])


    def test_approved_knowledge_is_excluded_if_source_lesson_becomes_non_binary_options_live(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Verified Live Binary Options strategy source", [],
            {"market_type": "binary_options_live"}, []
        )
        lesson_database.save_manual_strategy_observation(
            lesson_id,
            "Wait for the confirmed Live Binary Options support retest.",
            "Teacher explicitly explains the support retest.",
            start=1,
            end=3,
            evidence_checked=True,
        )
        self.assertEqual(len(lesson_database.get_approved_strategy_knowledge()), 1)

        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["market_type"] = "otc"
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), lesson_id),
            )

        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])


    def test_strategy_approval_rejects_manual_evidence_without_source_excerpt(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Missing manual excerpt", [], {"market_type": "binary_options_live"}, []
        )
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Wait for a confirmed support retest.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {
                "evidence_type": "manually_reviewed_lesson_observation",
                "evidence_checked": True,
                "source_excerpt": "   ",
            },
        })

        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 1)

    def test_strategy_approval_rejects_source_lesson_reclassified_as_otc(self):
        lesson_id = save_confirmed_binary_options_live_lesson(
            "Reclassified source", [],
            {
                "market_type": "binary_options_live",
                "transcription_review_status": "reviewed_against_audio",
            },
            [],
        )
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Wait for a confirmed breakout retest.",
            "source_lesson_id": lesson_id,
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": False,
            "source_evidence": {},
        })

        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["market_type"] = "otc"
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), lesson_id),
            )

        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 1)


    def _make_approved_relationship_with_separate_parent_lessons(self):
        source_lesson_id = save_confirmed_binary_options_live_lesson(
            "First parent Live Binary Options lesson", [], {"market_type": "binary_options_live"}, []
        )
        target_lesson_id = save_confirmed_binary_options_live_lesson(
            "Second parent Live Binary Options lesson", [], {"market_type": "binary_options_live"}, []
        )
        relationship_lesson_id = save_confirmed_binary_options_live_lesson(
            "Relationship explanation Live Binary Options lesson", [],
            {"market_type": "binary_options_live"}, []
        )
        lesson_database.save_manual_strategy_observation(
            source_lesson_id, "Wait for a confirmed support reaction.",
            "Teacher explains the support reaction.", 1, 3, True
        )
        lesson_database.save_manual_strategy_observation(
            target_lesson_id, "Wait for a confirmed retest.",
            "Teacher explains the retest confirmation.", 1, 3, True
        )
        parents = lesson_database.get_approved_strategy_knowledge()
        parent_by_lesson = {
            item["strategy"]["source_lesson_id"]: item for item in parents
        }
        source = parent_by_lesson[source_lesson_id]
        target = parent_by_lesson[target_lesson_id]
        relationship = build_relationship_candidate(
            source["id"], target["id"], "confirmation",
            "Teacher explicitly connects support to the retest.",
            relationship_lesson_id,
            {
                "start": 4.0, "end": 6.0,
                "transcript_excerpt": "Teacher connects support to the retest.",
                "evidence_checked": True,
            },
        )
        relationship_id = lesson_database.save_strategy_relationship(relationship)
        return relationship_id, source_lesson_id, target_lesson_id

    def test_relationship_approval_rejects_parent_lesson_reclassified_as_otc(self):
        relationship_id, source_lesson_id, _ = (
            self._make_approved_relationship_with_separate_parent_lessons()
        )
        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (source_lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["market_type"] = "otc"
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), source_lesson_id),
            )

        self.assertFalse(lesson_database.approve_strategy_relationship(relationship_id))
        self.assertEqual(len(lesson_database.get_pending_strategy_relationships()), 1)

    def test_approved_relationship_is_hidden_if_parent_lesson_becomes_otc(self):
        relationship_id, _, target_lesson_id = (
            self._make_approved_relationship_with_separate_parent_lessons()
        )
        self.assertTrue(lesson_database.approve_strategy_relationship(relationship_id))
        self.assertEqual(len(lesson_database.get_approved_strategy_relationships()), 1)

        with database_connection(self.database_path) as connection:
            row = connection.execute(
                "SELECT video_info FROM lessons WHERE id = ?", (target_lesson_id,)
            ).fetchone()
            metadata = json.loads(row[0])
            metadata["market_type"] = "otc"
            connection.execute(
                "UPDATE lessons SET video_info = ? WHERE id = ?",
                (json.dumps(metadata), target_lesson_id),
            )

        self.assertEqual(lesson_database.get_approved_strategy_relationships(), [])


    def test_forex_strategy_record_can_be_saved_only_as_pending_review(self):
        lesson_id = lesson_database.save_lesson(
            "Forex source observation", [],
            {"market_type": "forex", "market_type_explicitly_confirmed": True}, []
        )
        record_id = lesson_database.save_strategy_record({
            "source_rule_text": "Forex observation remains review-only.",
            "source_lesson_id": lesson_id,
            "market_type": "forex",
            "eligible_for_strategy_learning": None,
            "human_verified": False,
            "needs_human_review": True,
            "source_evidence": {},
        })

        saved = next(
            item for item in lesson_database.get_strategy_records("pending")
            if item["id"] == record_id
        )
        self.assertEqual(saved["strategy"]["market_type"], "forex")
        self.assertFalse(lesson_database.approve_strategy_record(record_id))
        self.assertEqual(lesson_database.get_approved_strategy_knowledge(), [])

    def test_strategy_record_cannot_be_created_as_human_verified(self):
        lesson_id = lesson_database.save_lesson(
            "Direct verification bypass", [],
            {"market_type": "binary_options_live"}, []
        )
        with self.assertRaises(ValueError):
            lesson_database.save_strategy_record({
                "source_rule_text": "This must pass through explicit approval.",
                "source_lesson_id": lesson_id,
                "market_type": "binary_options_live",
                "eligible_for_strategy_learning": True,
                "human_verified": True,
                "source_evidence": {
                    "evidence_type": "manually_reviewed_lesson_observation",
                    "evidence_checked": True,
                    "source_excerpt": "Teacher explains this rule.",
                },
            })
        self.assertEqual(lesson_database.get_strategy_records(), [])


    def test_approved_learning_context_uses_only_dedicated_safe_retrieval(self):
        knowledge = [{"id": 7, "status": "approved"}]
        relationships = [{"id": 11, "status": "approved"}]
        with patch.object(
            lesson_database, "get_approved_strategy_knowledge",
            return_value=knowledge,
        ) as knowledge_getter, patch.object(
            lesson_database, "get_approved_strategy_relationships",
            return_value=relationships,
        ) as relationship_getter:
            context = lesson_database.get_approved_learning_context()

        knowledge_getter.assert_called_once_with()
        relationship_getter.assert_called_once_with()
        self.assertEqual(context["schema_version"], 1)
        self.assertEqual(context["market_type"], "binary_options_live")
        self.assertIs(context["learning_enabled"], False)
        self.assertEqual(context["knowledge"], knowledge)
        self.assertEqual(context["relationships"], relationships)


    def test_approved_learning_context_excludes_pending_and_otc_knowledge(self):
        binary_options_live_lesson = save_confirmed_binary_options_live_lesson(
            "Context approved Live Binary Options", [], {"market_type": "binary_options_live"}, []
        )
        pending_lesson = lesson_database.save_lesson(
            "Context pending Live Binary Options", [], {"market_type": "binary_options_live"}, []
        )
        otc_lesson = lesson_database.save_lesson(
            "Context OTC", [], {"market_type": "otc"}, []
        )
        lesson_database.save_manual_strategy_observation(
            binary_options_live_lesson, "Wait for a confirmed support retest.",
            "Teacher explicitly explains the Live Binary Options support retest.",
            start=1, end=3, evidence_checked=True,
        )
        lesson_database.save_manual_strategy_observation(
            pending_lesson, "Wait for an unreviewed confirmation.",
            "This observation has not been checked.",
            start=1, end=3, evidence_checked=False,
        )
        lesson_database.save_manual_strategy_observation(
            otc_lesson, "Wait for an OTC gap fill.",
            "Teacher explicitly explains the OTC gap fill.",
            start=1, end=3, evidence_checked=True,
        )

        context = lesson_database.get_approved_learning_context()

        self.assertEqual(
            [item["strategy"]["source_rule_text"] for item in context["knowledge"]],
            ["Wait for a confirmed support retest."],
        )
        self.assertEqual(context["relationships"], [])
        self.assertFalse(context["learning_enabled"])


    def test_forex_teacher_source_is_saved_pending_without_binary_options_promotion(self):
        info = {
            "market_type": "forex",
            "fps": 25.0,
            "frames": 250,
            "transcription_review_status": "needs_audio_review",
        }
        candidates = [
            {
                "rule_text": "If price reaches support, wait for a candle close.",
                "confidence_level": "review",
                "start": 1.0,
                "end": 3.0,
                "source_excerpt": "If price reaches support, wait for a candle close.",
                "related_frames": [],
                "occurrences": [],
            },
            {
                "rule_text": "If price breaks resistance, enter after confirmation.",
                "confidence_level": "strong",
                "start": 4.0,
                "end": 6.0,
                "source_excerpt": "If price breaks resistance, enter after confirmation.",
                "related_frames": [],
                "occurrences": [],
            },
        ]
        lesson_id = lesson_database.save_lesson_with_rules(
            "Forex teacher source", [], info, [], candidates,
            market_type="forex",
        )
        saved = lesson_database.get_lesson_evidence(lesson_id)
        self.assertEqual(saved["video_info"]["market_type"], "forex")
        self.assertTrue(saved["video_info"]["market_type_explicitly_confirmed"])
        with database_connection(self.database_path) as connection:
            rule_count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules WHERE source_lesson_id = ?",
                (lesson_id,),
            ).fetchone()[0]
            strategy_rows = connection.execute(
                "SELECT id, status, structured_json FROM strategy_records WHERE source_lesson_id = ?",
                (lesson_id,),
            ).fetchall()
        self.assertEqual(rule_count, 0)
        self.assertEqual(len(strategy_rows), 2)
        for record_id, status, payload in strategy_rows:
            strategy = json.loads(payload)
            self.assertEqual(status, "pending")
            self.assertEqual(strategy["market_type"], "forex")
            self.assertIsNone(strategy["eligible_for_strategy_learning"])
            self.assertTrue(strategy["needs_human_review"])
            self.assertFalse(lesson_database.approve_strategy_record(
                record_id, visual_evidence_reviewed=True
            ))


if __name__ == "__main__":
    unittest.main()
