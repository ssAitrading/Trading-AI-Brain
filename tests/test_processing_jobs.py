import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from processing_jobs import (
    STAGES,
    ProcessingJobError,
    begin_stage,
    complete_stage,
    create_job,
    fail_job,
    fail_stage,
    get_job,
    list_recoverable_jobs,
    resume_job,
    validate_job_source,
)


class ProcessingJobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = str(Path(self.temp.name) / "jobs.sqlite3")
        self.job = create_job("/tmp/sample-lesson.mp4", "Test lesson", self.db)
        self.job_id = self.job["job_id"]

    def test_forex_source_market_is_persisted_on_job(self):
        source = Path(self.temp.name) / "forex-lesson.mp4"
        source.write_bytes(b"forex lesson")
        job = create_job(str(source), "Forex lesson", self.db, market_type="forex")
        self.assertEqual(job["market_type"], "forex")

    def test_selected_audio_track_is_persisted_for_restart_recovery(self):
        source = Path(self.temp.name) / "multi-audio.mp4"
        source.write_bytes(b"video with multiple audio tracks")
        job = create_job(
            str(source), "Multi audio lesson", self.db,
            market_type="binary_options_live", audio_track_index=2,
        )
        self.assertEqual(job["audio_track_index"], 2)

    def test_invalid_audio_track_index_is_rejected(self):
        with self.assertRaisesRegex(ProcessingJobError, "audio_track_index"):
            create_job("/tmp/sample.mp4", "Bad audio index", self.db, audio_track_index=-1)
        with self.assertRaisesRegex(ProcessingJobError, "audio_track_index"):
            create_job("/tmp/sample.mp4", "Bad audio index", self.db, audio_track_index=True)

    def test_legacy_in_progress_job_receives_new_clip_stages(self):
        from processing_jobs import initialize_job_store

        legacy_db = str(Path(self.temp.name) / "legacy_stages.sqlite3")
        with sqlite3.connect(legacy_db) as connection:
            connection.execute("""
                CREATE TABLE processing_jobs (
                    job_id TEXT PRIMARY KEY,
                    lesson_name TEXT NOT NULL,
                    video_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    source_sha256 TEXT,
                    market_type TEXT NOT NULL DEFAULT 'binary_options_live'
                )
            """)
            connection.execute("""
                CREATE TABLE processing_job_stages (
                    job_id TEXT NOT NULL,
                    stage_name TEXT NOT NULL,
                    stage_order INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    output_json TEXT,
                    error TEXT,
                    started_at TEXT,
                    completed_at TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(job_id, stage_name)
                )
            """)
            connection.execute(
                "INSERT INTO processing_jobs (job_id, lesson_name, video_path, status) VALUES (?, ?, ?, ?)",
                ("a" * 32, "Legacy lesson", "/tmp/lesson.mp4", "failed"),
            )
            legacy_stages = (
                "inspect_video", "extract_audio", "transcribe_audio",
                "extract_frames", "link_evidence", "extract_candidates", "save_lesson",
            )
            connection.executemany(
                "INSERT INTO processing_job_stages (job_id, stage_name, stage_order, status) VALUES (?, ?, ?, ?)",
                [("a" * 32, name, index, "completed" if index < 7 else "pending")
                 for index, name in enumerate(legacy_stages)],
            )

        initialize_job_store(legacy_db)
        migrated = get_job("a" * 32, legacy_db)
        self.assertEqual(migrated["completed_stages"], list(legacy_stages))
        self.assertEqual(
            migrated["next_stage"],
            "build_teaching_windows",
        )
        self.assertEqual(
            migrated["stages"][-1]["stage_name"],
            "understand_strategies",
        )

    def test_new_job_has_all_pending_stages(self):
        self.assertEqual(self.job["status"], "queued")
        self.assertEqual(self.job["next_stage"], STAGES[0])
        self.assertEqual(len(self.job["stages"]), len(STAGES))
        self.assertEqual(self.job["completed_stages"], [])

    def test_job_persists_original_video_sha256(self):
        source = Path(self.temp.name) / "source.mp4"
        source.write_bytes(b"original video bytes")
        job = create_job(str(source), "Fingerprint lesson", self.db)
        expected = hashlib.sha256(b"original video bytes").hexdigest()
        self.assertEqual(job["source_sha256"], expected)

    def test_legacy_job_store_migrates_source_fingerprint_column(self):
        legacy_db = str(Path(self.temp.name) / "legacy.sqlite3")
        with sqlite3.connect(legacy_db) as connection:
            connection.execute("""
                CREATE TABLE processing_jobs (
                    job_id TEXT PRIMARY KEY,
                    lesson_name TEXT NOT NULL,
                    video_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
        from processing_jobs import initialize_job_store
        initialize_job_store(legacy_db)
        with sqlite3.connect(legacy_db) as connection:
            columns = {
                row[1] for row in connection.execute(
                    "PRAGMA table_info(processing_jobs)"
                ).fetchall()
            }
        self.assertIn("source_sha256", columns)
        self.assertIn("market_type", columns)
        self.assertIn("audio_track_index", columns)

    def test_resume_source_rejects_changed_original_file(self):
        source = Path(self.temp.name) / "source.mp4"
        source.write_bytes(b"original video")
        fingerprint = hashlib.sha256(b"original video").hexdigest()
        job = {"video_path": str(source), "source_sha256": fingerprint}
        source.write_bytes(b"replaced video!")
        with self.assertRaisesRegex(ProcessingJobError, "original video stored"):
            validate_job_source(job, str(source))

    def test_resume_source_rejects_different_reselected_video(self):
        original = Path(self.temp.name) / "original.mp4"
        selected = Path(self.temp.name) / "selected.mp4"
        original.write_bytes(b"original video")
        selected.write_bytes(b"different video")
        job = {
            "video_path": str(original),
            "source_sha256": hashlib.sha256(b"original video").hexdigest(),
        }
        with self.assertRaisesRegex(ProcessingJobError, "Selected video"):
            validate_job_source(job, str(selected))

    def test_resume_same_source_path_hashes_large_video_only_once(self):
        source = Path(self.temp.name) / "same-source.mp4"
        source.write_bytes(b"video bytes")
        expected = hashlib.sha256(b"video bytes").hexdigest()
        job = {"video_path": str(source), "source_sha256": expected}
        from unittest.mock import patch
        with patch("processing_jobs._sha256_file", return_value=expected) as digest:
            self.assertEqual(validate_job_source(job, str(source)), str(source))
        digest.assert_called_once_with(str(source))

    def test_resume_source_rejects_legacy_job_without_fingerprint(self):
        source = Path(self.temp.name) / "legacy.mp4"
        source.write_bytes(b"legacy video")
        with self.assertRaisesRegex(ProcessingJobError, "no original video fingerprint"):
            validate_job_source({"video_path": str(source)}, str(source))

    def test_stages_must_run_in_order(self):
        with self.assertRaises(ProcessingJobError):
            begin_stage(self.job_id, STAGES[1], self.db)

    def test_completed_stage_output_is_durable(self):
        begin_stage(self.job_id, STAGES[0], self.db)
        result = complete_stage(self.job_id, STAGES[0], {"duration": 123.5}, self.db)
        self.assertEqual(result["completed_stages"], [STAGES[0]])
        reopened = get_job(self.job_id, self.db)
        self.assertEqual(reopened["stages"][0]["output"], {"duration": 123.5})
        self.assertEqual(reopened["next_stage"], STAGES[1])

    def test_interrupted_running_stage_can_resume_without_losing_prior_checkpoints(self):
        begin_stage(self.job_id, STAGES[0], self.db)
        complete_stage(self.job_id, STAGES[0], {"ok": True}, self.db)
        begin_stage(self.job_id, STAGES[1], self.db)
        resumed = resume_job(self.job_id, self.db)
        self.assertEqual(resumed["status"], "queued")
        self.assertEqual(resumed["completed_stages"], [STAGES[0]])
        self.assertEqual(resumed["stages"][1]["status"], "pending")
        self.assertEqual(resumed["next_stage"], STAGES[1])

    def test_job_level_failure_is_recoverable(self):
        failed = fail_job(self.job_id, "Could not validate source video.", self.db)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["error"], "Could not validate source video.")
        self.assertEqual(list_recoverable_jobs(self.db)[0]["job_id"], self.job_id)

    def test_completed_job_cannot_be_marked_failed(self):
        for stage in STAGES:
            begin_stage(self.job_id, stage, self.db)
            complete_stage(self.job_id, stage, {}, self.db)
        with self.assertRaisesRegex(ProcessingJobError, "already completed"):
            fail_job(self.job_id, "late failure", self.db)

    def test_failed_stage_can_be_retried(self):
        begin_stage(self.job_id, STAGES[0], self.db)
        fail_stage(self.job_id, STAGES[0], "temporary issue", self.db)
        resumed = resume_job(self.job_id, self.db)
        self.assertEqual(resumed["status"], "queued")
        self.assertEqual(resumed["stages"][0]["status"], "pending")
        begin_stage(self.job_id, STAGES[0], self.db)
        result = complete_stage(self.job_id, STAGES[0], {"retried": True}, self.db)
        self.assertEqual(result["stages"][0]["attempts"], 2)

    def test_all_stages_complete_marks_job_completed(self):
        for stage in STAGES:
            begin_stage(self.job_id, stage, self.db)
            result = complete_stage(self.job_id, stage, {"stage": stage}, self.db)
        self.assertEqual(result["status"], "completed")
        self.assertIsNone(result["next_stage"])
        self.assertEqual(result["completed_stages"], list(STAGES))

    def test_non_json_output_is_rejected(self):
        begin_stage(self.job_id, STAGES[0], self.db)
        with self.assertRaises(ProcessingJobError):
            complete_stage(self.job_id, STAGES[0], {"not_json": object()}, self.db)

    def test_only_running_stages_can_fail(self):
        with self.assertRaises(ProcessingJobError):
            fail_stage(self.job_id, STAGES[0], "no stage running", self.db)

    def test_invalid_job_id_is_rejected(self):
        with self.assertRaises(ProcessingJobError):
            get_job("../not-a-job", self.db)

    def test_recoverable_jobs_excludes_completed(self):
        self.assertEqual(len(list_recoverable_jobs(self.db)), 1)
        for stage in STAGES:
            begin_stage(self.job_id, stage, self.db)
            result = complete_stage(self.job_id, stage, {}, self.db)
        self.assertEqual(list_recoverable_jobs(self.db), [])


if __name__ == "__main__":
    unittest.main()
