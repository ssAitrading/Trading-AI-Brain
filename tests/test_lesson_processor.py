import hashlib
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


# These tests mock media operations, so importing large native media packages
# is unnecessary. Stub them only for this isolated test module.
cv2_stub = types.ModuleType("cv2")
moviepy_stub = types.ModuleType("moviepy")
moviepy_stub.VideoFileClip = object
whisper_stub = types.ModuleType("faster_whisper")
whisper_stub.WhisperModel = object
sys.modules.setdefault("cv2", cv2_stub)
sys.modules.setdefault("moviepy", moviepy_stub)
sys.modules.setdefault("faster_whisper", whisper_stub)

import lesson_processor
from rule_extractor import extract_rule_candidates


class LessonProcessorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_cwd = os.getcwd()
        os.chdir(self.temp_dir.name)

        self.video_path = os.path.abspath("sample_lesson.mp4")
        with open(self.video_path, "wb") as video_file:
            video_file.write(b"test video placeholder")

        self.lesson_counter = 0

    def tearDown(self):
        os.chdir(self.previous_cwd)
        self.temp_dir.cleanup()

    def _save_lesson(self, *args):
        self.lesson_counter += 1
        return self.lesson_counter

    def _frames(self, video_path, output_folder, interval, include_metadata):
        os.makedirs(output_folder, exist_ok=True)
        return [
            {
                "path": os.path.join(output_folder, "frame_0.jpg"),
                "frame_number": 0,
                "timestamp": 0.0
            },
            {
                "path": os.path.join(output_folder, "frame_300.jpg"),
                "frame_number": 300,
                "timestamp": 10.0
            }
        ]

    def _patch_pipeline(self):
        return (
            patch.object(lesson_processor, "initialize_database"),
            patch.object(lesson_processor, "get_video_info", return_value={
                "fps": 30.0, "frames": 600.0, "width": 1280.0, "height": 720.0
            }),
            patch.object(lesson_processor, "extract_audio", return_value=True),
            patch.object(lesson_processor, "transcribe_audio", return_value=[
                {"start": 1.0, "end": 2.0, "text": "Wait for support."},
                {"start": 9.0, "end": 11.0, "text": "Confirm the breakout."}
            ]),
            patch.object(lesson_processor, "extract_rule_candidates", return_value=[]),
            patch.object(lesson_processor, "extract_frames", side_effect=self._frames),
            patch.object(lesson_processor, "save_lesson_with_rules", side_effect=self._save_lesson)
        )

    def test_each_lesson_gets_unique_artifact_directory(self):
        patches = self._patch_pipeline()
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
            first = lesson_processor.process_lesson(self.video_path, "Lesson One")
            second = lesson_processor.process_lesson(self.video_path, "Lesson Two")

        self.assertTrue(first[0], first[1])
        self.assertTrue(second[0], second[1])

        lesson_files = []
        for root, _, files in os.walk("lesson_output"):
            if "lesson_data.json" in files:
                lesson_files.append(os.path.join(root, "lesson_data.json"))

        self.assertEqual(len(lesson_files), 2)
        self.assertNotEqual(os.path.dirname(lesson_files[0]), os.path.dirname(lesson_files[1]))

    def test_restore_rejects_video_that_does_not_match_saved_source_fingerprint(self):
        expected = hashlib.sha256(b"original source video").hexdigest()
        with open(self.video_path, "wb") as video_file:
            video_file.write(b"different video")
        source_lesson = {
            "video_info": {
                "lesson_artifacts": {"source_video_sha256": expected}
            }
        }
        with (
            patch.object(lesson_processor, "initialize_database"),
            patch.object(lesson_processor, "get_lesson_evidence", return_value=source_lesson),
            patch.object(lesson_processor, "extract_audio") as extract_audio,
        ):
            success, message = lesson_processor.restore_lesson_artifacts(1, self.video_path)
        self.assertFalse(success)
        self.assertIn("does not match", message)
        extract_audio.assert_not_called()

    def test_restore_fails_closed_for_legacy_lesson_without_source_fingerprint(self):
        source_lesson = {"video_info": {"lesson_artifacts": {}}}
        with (
            patch.object(lesson_processor, "initialize_database"),
            patch.object(lesson_processor, "get_lesson_evidence", return_value=source_lesson),
            patch.object(lesson_processor, "extract_audio") as extract_audio,
        ):
            success, message = lesson_processor.restore_lesson_artifacts(1, self.video_path)
        self.assertFalse(success)
        self.assertIn("no saved source-video fingerprint", message)
        extract_audio.assert_not_called()

    def test_restore_accepts_matching_source_video_fingerprint(self):
        with open(self.video_path, "rb") as video_file:
            expected = hashlib.sha256(video_file.read()).hexdigest()
        source_lesson = {
            "video_info": {
                "lesson_artifacts": {"source_video_sha256": expected}
            }
        }
        frames = [{"path": "restored/frame.jpg", "timestamp": 0.0}]
        with (
            patch.object(lesson_processor, "initialize_database"),
            patch.object(lesson_processor, "get_lesson_evidence", return_value=source_lesson),
            patch.object(lesson_processor, "get_video_info", return_value={"fps": 30.0}),
            patch("video_processor.list_audio_tracks", return_value=[{"track_index": 0, "stream_index": 1}]),
            patch.object(lesson_processor, "extract_audio", return_value=True),
            patch.object(lesson_processor, "extract_frames", return_value=frames),
            patch.object(lesson_processor, "update_lesson_artifacts", return_value=True) as update,
        ):
            success, message = lesson_processor.restore_lesson_artifacts(1, self.video_path)
        self.assertTrue(success, message)
        updates = update.call_args.args[1]
        self.assertEqual(
            updates["lesson_artifacts"]["source_video_sha256"], expected
        )

    def test_rule_candidates_receive_linked_chart_frame_evidence(self):
        patches = self._patch_pipeline()
        with patches[0], patches[1], patches[2], patches[3], \
                patch.object(lesson_processor, "extract_rule_candidates", return_value=[]) as extract_mock, \
                patches[5], patches[6]:
            success, message = lesson_processor.process_lesson(
                self.video_path, "Frame Evidence Lesson"
            )

        self.assertTrue(success, message)
        candidate_input = extract_mock.call_args.args[0]
        self.assertEqual(len(candidate_input), 2)
        self.assertEqual(
            candidate_input[0]["related_frames"][0]["timestamp"], 0.0
        )
        self.assertEqual(
            candidate_input[1]["related_frames"][0]["timestamp"], 10.0
        )
        self.assertEqual(
            candidate_input[1]["related_frames"][0]["match_type"],
            "within_segment"
        )

        # Confirm the real extractor receives the linked frames and carries
        # them into the candidate record (the pipeline call itself is mocked).
        real_candidates = extract_rule_candidates(candidate_input)
        self.assertEqual(len(real_candidates), 1)
        self.assertEqual(
            real_candidates[0]["related_frames"],
            candidate_input[0]["related_frames"]
        )

    def test_frame_linking_skips_malformed_frame_metadata(self):
        linked = lesson_processor._link_transcript_to_frames(
            [{"start": 1.0, "end": 2.0, "text": "Rule"}],
            [
                None,
                {"path": "missing-time.jpg"},
                {"path": "bad-time.jpg", "timestamp": "nan"},
                {"path": "", "timestamp": 1.5},
                {"path": "valid.jpg", "timestamp": 1.5}
            ]
        )

        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["related_frames"][0]["path"], "valid.jpg")

    def test_frame_linking_preserves_visual_sampling_provenance(self):
        linked = lesson_processor._link_transcript_to_frames(
            [{"start": 1.0, "end": 2.0, "text": "A rule"}],
            [{
                "path": "scene_frame.jpg",
                "timestamp": 1.5,
                "sample_reason": "scene_change",
                "scene_change_score": 24.5,
                "frame_index": 45,
            }]
        )

        frame = linked[0]["related_frames"][0]
        self.assertEqual(frame["sample_reason"], "scene_change")
        self.assertEqual(frame["scene_change_score"], 24.5)
        self.assertEqual(frame["frame_index"], 45)
        self.assertEqual(frame["match_type"], "within_segment")

    def test_frame_linking_preserves_indexes_for_malformed_transcript_segments(self):
        linked = lesson_processor._link_transcript_to_frames(
            [
                None,
                {"start": "invalid", "end": float("inf"), "text": "Bad time"},
                {"start": 3.0, "end": 2.0, "text": "Reversed time"},
                {"start": 4.0, "end": 5.0, "text": "Valid"}
            ],
            [{"path": "frame.jpg", "timestamp": 4.5}],
            max_fallback_offset_seconds=0.5
        )

        self.assertEqual(len(linked), 4)
        self.assertEqual(linked[0]["related_frames"], [])
        self.assertEqual(linked[1]["related_frames"], [])
        self.assertEqual(linked[2]["related_frames"], [])
        self.assertEqual(linked[1]["start"], 0.0)
        self.assertEqual(linked[1]["end"], 0.0)
        self.assertEqual(linked[2]["start"], 3.0)
        self.assertEqual(linked[2]["end"], 3.0)
        self.assertEqual(linked[3]["related_frames"][0]["path"], "frame.jpg")

    def test_transcript_segments_are_linked_to_video_frames(self):
        linked = lesson_processor._link_transcript_to_frames(
            [{"start": 1.0, "end": 2.0, "text": "A rule"}],
            [
                {"path": "frame_0.jpg", "timestamp": 0.0},
                {"path": "frame_10.jpg", "timestamp": 10.0}
            ]
        )

        self.assertEqual(
            linked[0]["related_frames"],
            [{
                "path": "frame_0.jpg",
                "timestamp": 0.0,
                "match_type": "nearest_fallback",
                "offset_from_segment_midpoint_seconds": -1.5
            }]
        )

    def test_distant_frame_is_not_attached_as_evidence(self):
        linked = lesson_processor._link_transcript_to_frames(
            [{"start": 1.0, "end": 2.0, "text": "A rule"}],
            [{"path": "distant_frame.jpg", "timestamp": 30.0}]
        )

        self.assertEqual(linked[0]["related_frames"], [])

    def test_transcript_diagnostics_survive_frame_linking(self):
        transcript = [{
            "start": 1.0,
            "end": 2.0,
            "text": "Wait for support.",
            "detected_language": "ur",
            "language_probability": 0.98,
            "avg_logprob": -0.2,
            "no_speech_prob": 0.01,
            "compression_ratio": 1.1
        }]

        linked = lesson_processor._link_transcript_to_frames(
            transcript,
            [{"path": "frame_0.jpg", "timestamp": 1.5}]
        )

        for field in (
            "detected_language",
            "language_probability",
            "avg_logprob",
            "no_speech_prob",
            "compression_ratio"
        ):
            self.assertEqual(linked[0][field], transcript[0][field])

        self.assertEqual(
            linked[0]["related_frames"],
            [{
                "path": "frame_0.jpg",
                "timestamp": 1.5,
                "match_type": "within_segment",
                "offset_from_segment_midpoint_seconds": 0.0
            }]
        )

    def test_invalid_transcription_is_not_saved(self):
        with patch.object(lesson_processor, "initialize_database"), \
             patch.object(lesson_processor, "get_video_info", return_value={"fps": 30}), \
             patch.object(lesson_processor, "extract_audio", return_value=True), \
             patch.object(lesson_processor, "transcribe_audio", return_value=None), \
             patch.object(lesson_processor, "save_lesson_with_rules") as save_lesson:
            success, message = lesson_processor.process_lesson(self.video_path)

        self.assertFalse(success)
        self.assertIn("invalid result", message)
        save_lesson.assert_not_called()

    def test_empty_transcription_is_not_saved(self):
        with patch.object(lesson_processor, "initialize_database"), \
             patch.object(lesson_processor, "get_video_info", return_value={"fps": 30}), \
             patch.object(lesson_processor, "extract_audio", return_value=True), \
             patch.object(lesson_processor, "transcribe_audio", return_value=[]), \
             patch.object(lesson_processor, "save_lesson_with_rules") as save_lesson:
            success, message = lesson_processor.process_lesson(self.video_path)

        self.assertFalse(success)
        self.assertIn("no speech segments", message)
        save_lesson.assert_not_called()

    def test_missing_frames_prevent_lesson_persistence(self):
        with patch.object(lesson_processor, "initialize_database"), \
             patch.object(lesson_processor, "get_video_info", return_value={"fps": 30}), \
             patch.object(lesson_processor, "extract_audio", return_value=True), \
             patch.object(lesson_processor, "transcribe_audio", return_value=[
                 {"start": 0.0, "end": 1.0, "text": "Wait for support."}
             ]), \
             patch.object(lesson_processor, "extract_rule_candidates", return_value=[]), \
             patch.object(lesson_processor, "extract_frames", return_value=[]), \
             patch.object(lesson_processor, "save_lesson_with_rules") as save_lesson:
            success, message = lesson_processor.process_lesson(self.video_path)

        self.assertFalse(success)
        self.assertIn("No video frames", message)
        save_lesson.assert_not_called()

    def test_explicit_market_type_is_passed_to_lesson_persistence(self):
        patches = self._patch_pipeline()
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], \
                patches[6] as save_lesson:
            success, message = lesson_processor.process_lesson(
                self.video_path, "Live Binary Options Lesson", "binary_options_live"
            )

        self.assertTrue(success, message)
        self.assertEqual(save_lesson.call_args.args[-1], "binary_options_live")
        self.assertEqual(
            save_lesson.call_args.args[2]["transcription_review_status"],
            "needs_audio_review"
        )
        import json
        result_path = next(
            os.path.join(root, name)
            for root, _, files in os.walk("lesson_output")
            for name in files
            if name == "lesson_data.json"
        )
        with open(result_path, encoding="utf-8") as result_file:
            result = json.load(result_file)
        self.assertEqual(result["video_info"]["market_type"], "binary_options_live")
        self.assertEqual(
            result["video_info"]["transcription_review_status"],
            "needs_audio_review"
        )

    def test_invalid_market_type_stops_before_database_initialization(self):
        with patch.object(lesson_processor, "initialize_database") as initialize:
            success, message = lesson_processor.process_lesson(
                self.video_path, market_type="crypto"
            )

        self.assertFalse(success)
        self.assertIn("Only live Binary Options", message)
        initialize.assert_not_called()

    def test_invalid_video_returns_failure_without_processing(self):
        with patch.object(lesson_processor, "initialize_database") as initialize:
            success, message = lesson_processor.process_lesson("missing.mp4")

        self.assertFalse(success)
        self.assertIn("does not exist", message)
        initialize.assert_not_called()

    def test_no_audio_returns_clear_failure(self):
        with patch.object(lesson_processor, "initialize_database"), \
             patch.object(lesson_processor, "get_video_info", return_value={"fps": 30}), \
             patch.object(lesson_processor, "extract_audio", return_value=False):
            success, message = lesson_processor.process_lesson(self.video_path)

        self.assertFalse(success)
        self.assertIn("Audio extraction failed", message)


    def test_json_export_failure_reports_database_save_as_success(self):
        patches = self._patch_pipeline()
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], \
             patch("lesson_processor.json.dump", side_effect=OSError("disk full")):
            success, message = lesson_processor.process_lesson(self.video_path)

        self.assertTrue(success)
        self.assertIn("saved to database", message)
        self.assertIn("JSON export failed", message)


if __name__ == "__main__":
    unittest.main()
