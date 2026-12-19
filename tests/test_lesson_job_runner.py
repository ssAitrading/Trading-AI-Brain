import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lesson_job_runner
from processing_jobs import get_job


class LessonJobRunnerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.original_cwd = os.getcwd()
        os.chdir(self.temp.name)
        self.addCleanup(os.chdir, self.original_cwd)
        self.video = Path(self.temp.name) / "source_video.mp4"
        self.video.write_bytes(b"synthetic source video")

    def _fake_build_strategy_clips(self, video_path, windows, transcript, output_dir, frames, **kwargs):
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        clip_dir = output_dir / "strategy_clip_0001"
        clip_dir.mkdir()
        video = clip_dir / "source_clip.mp4"
        audio = clip_dir / "source_audio.wav"
        manifest = clip_dir / "clip_manifest.json"
        video.write_bytes(b"synthetic mp4 clip")
        audio.write_bytes(b"synthetic wav audio")
        manifest.write_text(json.dumps({
            "source_start_seconds": windows[0]["start"],
            "source_end_seconds": windows[0]["end"],
            "transcript_segments": transcript,
            "understanding_status": "not_performed",
            "approved_for_signal_engine": False,
        }), encoding="utf-8")
        index = {
            "clip_count": 1,
            "clips": [{
                "clip_id": "strategy_clip_0001",
                "video": str(video),
                "audio": str(audio),
                "manifest": str(manifest),
            }],
        }
        (output_dir / "clip_index.json").write_text(json.dumps(index), encoding="utf-8")
        return index

    def _install_pipeline_mocks(self, frame_failure_once=False):
        def fake_extract_audio(video_path, output_path, track_index=0):
            Path(output_path).write_bytes(b"synthetic audio")
            return True

        def fake_transcribe(audio_path, checkpoint_dir, **kwargs):
            checkpoint_dir = Path(checkpoint_dir)
            checkpoint_dir.mkdir(parents=True, exist_ok=True)
            manifest = checkpoint_dir / "manifest.json"
            manifest.write_text(json.dumps({"chunks": [0]}), encoding="utf-8")
            return {
                "transcript": [{"start": 0.0, "end": 2.0, "text": "Wait for a retest."}],
                "audio_duration": 2.0,
                "chunk_count": 1,
                "completed_chunk_count": 1,
                "coverage_complete": True,
                "checkpoint_manifest": str(manifest),
            }

        frame_calls = {"count": 0}

        def fake_extract_frames(video_path, output_folder, **kwargs):
            frame_calls["count"] += 1
            if frame_failure_once and frame_calls["count"] == 1:
                raise RuntimeError("temporary frame extraction interruption")
            output_folder = Path(output_folder)
            output_folder.mkdir(parents=True, exist_ok=True)
            frame_path = output_folder / "frame_0001.jpg"
            frame_path.write_bytes(b"synthetic chart frame")
            return {
                "frames": [{
                    "path": str(frame_path),
                    "timestamp": 1.0,
                    "frame_index": 1,
                    "sample_reason": "fixed_interval",
                }],
                "diagnostics": {
                    "coverage_complete": True,
                    "fixed_interval_sample_count": 1,
                },
            }

        patchers = [
            patch("lesson_job_runner.initialize_database"),
            patch("lesson_job_runner.get_video_info", return_value={
                "duration": 2.0, "fps": 1.0, "width": 16, "height": 16
            }),
            patch("lesson_job_runner.extract_audio", side_effect=fake_extract_audio),
            patch("lesson_job_runner.transcribe_audio_checkpointed", side_effect=fake_transcribe),
            patch("lesson_job_runner.extract_frames", side_effect=fake_extract_frames),
            patch(
                "lesson_job_runner._link_transcript_to_frames",
                side_effect=lambda transcript, frames: [
                    {**transcript[0], "related_frames": frames}
                ],
            ),
            patch("lesson_job_runner.extract_rule_candidates", return_value=[{
                "rule_text": "Wait for a retest before entry.",
                "confidence_level": "review",
            }]),
            patch("lesson_job_runner.save_lesson_with_rules", return_value=42),
            patch("lesson_job_runner.verify_completed_job", return_value=42),
            patch("lesson_job_runner.build_strategy_clips", side_effect=self._fake_build_strategy_clips),
            patch("teacher_learning_pipeline.run_teacher_learning", side_effect=lambda *args, **kwargs: {
                "status": "quarantined_non_binary_options_source" if kwargs.get("market_type") == "forex" else "evidence_grounded_hypotheses_saved_needs_human_review",
                "understanding_status": "quarantined" if kwargs.get("market_type") == "forex" else "hypothesis_only",
                "synthesis_count": 0 if kwargs.get("market_type") == "forex" else 1,
                "approved_for_signal_engine": False,
                "human_verified": False,
                "needs_human_review": True,
                "assessment_status": "not_applicable" if kwargs.get("market_type") == "forex" else "awaiting_independent_held_out_cases",
            }),
        ]
        mocks = [item.start() for item in patchers]
        for item in patchers:
            self.addCleanup(item.stop)
        return {
            "extract_audio": mocks[2],
            "transcribe": mocks[3],
            "extract_frames": mocks[4],
            "get_video_info": mocks[1],
            "frame_calls": frame_calls,
        }

    def test_complete_pipeline_persists_every_stage_and_lesson_artifact(self):
        mocks = self._install_pipeline_mocks()
        success, message, job_id = lesson_job_runner.process_lesson_resumable(
            str(self.video), "Synthetic lesson", "binary_options_live"
        )
        self.assertTrue(success, message)
        job = get_job(job_id)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(
            job["completed_stages"],
            [
                "inspect_video", "extract_audio", "transcribe_audio",
                "extract_frames", "link_evidence", "extract_candidates",
                "save_lesson", "build_teaching_windows", "extract_strategy_clips",
                "understand_strategies",
            ],
        )
        lesson_data = Path("lesson_output") / job_id / "lesson_data.json"
        self.assertTrue(lesson_data.is_file())
        saved = json.loads(lesson_data.read_text(encoding="utf-8"))
        self.assertEqual(saved["processing_job_id"], job_id)
        self.assertEqual(saved["frames"][0]["sample_reason"], "fixed_interval")
        clip_index = Path("lesson_output") / job_id / "strategy_clips" / "clip_index.json"
        self.assertTrue(clip_index.is_file())
        clip_manifest = Path("lesson_output") / job_id / "strategy_clips" / "strategy_clip_0001" / "clip_manifest.json"
        self.assertTrue(clip_manifest.is_file())
        self.assertEqual(job["stages"][-1]["output"]["understanding_status"], "hypothesis_only")
        self.assertFalse(job["stages"][-1]["output"]["approved_for_signal_engine"])
        self.assertEqual(mocks["frame_calls"]["count"], 1)

    def test_forex_source_market_is_persisted_through_resumable_pipeline(self):
        self._install_pipeline_mocks()
        success, message, job_id = lesson_job_runner.process_lesson_resumable(
            str(self.video), "Forex teacher lesson", "forex"
        )
        self.assertTrue(success, message)
        job = get_job(job_id)
        self.assertEqual(job["market_type"], "forex")
        saved = json.loads(
            (Path("lesson_output") / job_id / "lesson_data.json").read_text(encoding="utf-8")
        )
        self.assertEqual(saved["video_info"]["market_type"], "forex")

    def test_wrong_reselected_video_is_rejected_and_job_remains_failed(self):
        mocks = self._install_pipeline_mocks(frame_failure_once=True)
        first_success, _, job_id = lesson_job_runner.process_lesson_resumable(
            str(self.video), "Original lesson", "binary_options_live"
        )
        self.assertFalse(first_success)
        wrong_video = Path(self.temp.name) / "different_video.mp4"
        wrong_video.write_bytes(b"different source video bytes")

        resumed, message, returned_id = lesson_job_runner.process_lesson_resumable(
            str(wrong_video), "Changed title", "binary_options_live", job_id
        )
        self.assertFalse(resumed)
        self.assertEqual(returned_id, job_id)
        self.assertIn("Selected video does not match", message)
        job = get_job(job_id)
        self.assertEqual(job["status"], "failed")
        self.assertEqual(mocks["frame_calls"]["count"], 1)

    def test_interrupted_frame_stage_resumes_without_repeating_completed_work(self):
        mocks = self._install_pipeline_mocks(frame_failure_once=True)
        first_success, first_message, job_id = lesson_job_runner.process_lesson_resumable(
            str(self.video), "Recoverable lesson", "binary_options_live"
        )
        self.assertFalse(first_success)
        self.assertIn("temporary frame extraction interruption", first_message)
        first_job = get_job(job_id)
        self.assertEqual(
            first_job["completed_stages"],
            ["inspect_video", "extract_audio", "transcribe_audio"],
        )
        self.assertEqual(first_job["stages"][3]["status"], "failed")

        second_success, second_message, resumed_id = lesson_job_runner.process_lesson_resumable(
            str(self.video), "Accidentally changed title", "binary_options_live", job_id
        )
        self.assertTrue(second_success, second_message)
        self.assertEqual(resumed_id, job_id)
        final_job = get_job(job_id)
        self.assertEqual(final_job["status"], "completed")
        self.assertEqual(mocks["get_video_info"].call_count, 1)
        self.assertEqual(mocks["extract_audio"].call_count, 1)
        self.assertEqual(mocks["transcribe"].call_count, 1)
        self.assertEqual(mocks["frame_calls"]["count"], 2)
        self.assertEqual(mocks["extract_frames"].call_count, 2)
        self.assertEqual(
            lesson_job_runner.save_lesson_with_rules.call_args.args[0],
            "Recoverable lesson",
        )


if __name__ == "__main__":
    unittest.main()
