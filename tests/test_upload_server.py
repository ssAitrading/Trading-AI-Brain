import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import BackgroundTasks, HTTPException

import upload_server


class UploadServerProcessingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.video_dir = Path(self.temp.name)
        (self.video_dir / "lesson.mp4").write_bytes(b"video")
        upload_server._ACTIVE_JOB_IDS.clear()
        self.job_id = "a" * 32
        self.job = {
            "job_id": self.job_id,
            "status": "queued",
            "current_stage": None,
            "error": None,
            "completed_stages": [],
            "next_stage": "inspect_video",
            "stages": [
                {
                    "stage_name": "inspect_video",
                    "status": "pending",
                    "attempts": 0,
                    "error": None,
                    "output": None,
                }
            ],
        }

    def test_upload_auth_requires_long_configured_token_and_exact_match(self):
        self.assertFalse(upload_server._is_upload_authorized("", "x" * 40))
        self.assertFalse(upload_server._is_upload_authorized("short", "short"))
        self.assertFalse(upload_server._is_upload_authorized("a" * 40, "b" * 40))
        self.assertTrue(upload_server._is_upload_authorized("a" * 40, "a" * 40))

    async def test_api_middleware_fails_closed_when_server_token_is_missing(self):
        request = SimpleNamespace(url=SimpleNamespace(path="/api/videos"), method="GET", headers={})
        with patch.dict("os.environ", {}, clear=True):
            response = await upload_server.require_upload_api_token(request, lambda _: None)
        self.assertEqual(response.status_code, 503)

    async def test_api_middleware_rejects_missing_or_incorrect_token(self):
        request = SimpleNamespace(url=SimpleNamespace(path="/api/videos"), method="GET",
                                  headers={"x-upload-token": "wrong"})
        with patch.dict("os.environ", {"TRADING_AI_UPLOAD_TOKEN": "s" * 40}, clear=True):
            response = await upload_server.require_upload_api_token(request, lambda _: None)
        self.assertEqual(response.status_code, 401)

    async def test_api_middleware_allows_exact_configured_token(self):
        request = SimpleNamespace(url=SimpleNamespace(path="/api/videos"), method="GET",
                                  headers={"x-upload-token": "s" * 40})
        async def next_handler(_):
            return "allowed"
        with patch.dict("os.environ", {"TRADING_AI_UPLOAD_TOKEN": "s" * 40}, clear=True):
            response = await upload_server.require_upload_api_token(request, next_handler)
        self.assertEqual(response, "allowed")

    def test_upload_page_uses_tab_scoped_token_and_never_local_storage_for_secret(self):
        self.assertIn("TRADING_AI_UPLOAD_TOKEN", upload_server.PAGE)
        self.assertIn("sessionStorage", upload_server.PAGE)
        self.assertIn("X-Upload-Token", upload_server.PAGE)
        self.assertNotIn('localStorage.setItem("trading-ai-upload-token"', upload_server.PAGE)

    def test_upload_page_explains_resume_and_supports_clearing_job_id(self):
        self.assertIn("same original video", upload_server.PAGE)
        self.assertIn("clearProcessingJob", upload_server.PAGE)
        self.assertIn("/api/jobs/", upload_server.PAGE)
        self.assertIn("Live Forex", upload_server.PAGE)
        self.assertIn("Live Binary Options", upload_server.PAGE)
        self.assertIn("not automatically converted", upload_server.PAGE)
        self.assertIn("audio-track", upload_server.PAGE)
        self.assertIn("/api/audio-tracks/", upload_server.PAGE)
        self.assertIn("/api/videos", upload_server.PAGE)
        self.assertIn("Use Existing Video", upload_server.PAGE)

    async def test_existing_codespaces_videos_can_be_listed_without_reupload(self):
        with patch.object(upload_server, "VIDEO_DIR", self.video_dir):
            result = await upload_server.list_uploaded_videos()
        self.assertEqual(len(result["videos"]), 1)
        self.assertEqual(result["videos"][0]["filename"], "lesson.mp4")
        self.assertGreater(result["videos"][0]["size_bytes"], 0)

    async def test_process_returns_job_id_and_schedules_background_work(self):
        tasks = BackgroundTasks()
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch.object(upload_server, "create_job", return_value=self.job) as create,
            patch("video_processor.list_audio_tracks", return_value=[{"track_index": 0}]),
        ):
            result = await upload_server.process_video(
                "lesson.mp4", "Test lesson", "binary_options_live", tasks
            )

        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["job_id"], self.job_id)
        self.assertEqual(len(tasks.tasks), 1)
        self.assertEqual(tasks.tasks[0].func, upload_server._run_background_lesson)
        self.assertEqual(tasks.tasks[0].args[2], self.job_id)
        create.assert_called_once()

    async def test_process_rejects_otc_before_creating_job(self):
        tasks = BackgroundTasks()
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch.object(upload_server, "create_job") as create,
            patch("video_processor.list_audio_tracks", return_value=[{"track_index": 0}]),
        ):
            with self.assertRaises(HTTPException) as raised:
                await upload_server.process_video(
                    "lesson.mp4", "OTC lesson", "otc", tasks
                )
        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("OTC is prohibited", raised.exception.detail)
        create.assert_not_called()

    async def test_existing_active_job_is_not_scheduled_twice(self):
        tasks = BackgroundTasks()
        upload_server._ACTIVE_JOB_IDS.add(self.job_id)
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch.object(upload_server, "get_job", return_value=self.job),
            patch("video_processor.list_audio_tracks", return_value=[{"track_index": 0}]),
        ):
            result = await upload_server.process_video(
                "lesson.mp4", "Test lesson", "binary_options_live", tasks, self.job_id
            )
        self.assertEqual(result["job_id"], self.job_id)
        self.assertEqual(result["status"], "queued")
        self.assertEqual(tasks.tasks, [])

    async def test_process_accepts_forex_teacher_source_and_saves_market_scope(self):
        tasks = BackgroundTasks()
        forex_job = {**self.job, "market_type": "forex"}
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch.object(upload_server, "create_job", return_value=forex_job) as create,
            patch("video_processor.list_audio_tracks", return_value=[{"track_index": 0}]),
        ):
            result = await upload_server.process_video(
                "lesson.mp4", "Forex teacher lesson", "forex", tasks
            )
        self.assertEqual(result["status"], "queued")
        create.assert_called_once_with(
            str(self.video_dir / "lesson.mp4"), "Forex teacher lesson",
            market_type="forex", audio_track_index=0,
        )

    async def test_process_rejects_nonexistent_audio_track(self):
        tasks = BackgroundTasks()
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch("video_processor.list_audio_tracks", return_value=[{"track_index": 0}]),
            patch.object(upload_server, "create_job") as create,
        ):
            with self.assertRaises(HTTPException) as raised:
                await upload_server.process_video("lesson.mp4", "Test", "binary_options_live",
                                                   tasks, audio_track_index=4)
        self.assertEqual(raised.exception.status_code, 400)
        create.assert_not_called()

    async def test_startup_recovers_queued_jobs_but_does_not_auto_retry_failed_jobs(self):
        queued = {
            **self.job,
            "status": "queued",
            "video_path": str(self.video_dir / "lesson.mp4"),
            "lesson_name": "Restart lesson",
            "source_sha256": "a" * 64,
            "audio_track_index": 2,
            "stages": [],
        }
        failed = {**queued, "job_id": "b" * 32, "status": "failed"}
        started = []

        class ImmediateThread:
            def __init__(self, target, args, daemon, name):
                self.target = target
                self.args = args
                self.name = name
            def start(self):
                started.append(self.name)
                self.target(*self.args)

        with (
            patch.object(upload_server, "list_recoverable_jobs", return_value=[queued, failed]),
            patch.object(upload_server, "validate_job_source"),
            patch.object(upload_server, "_run_background_lesson") as run_job,
            patch.object(upload_server.threading, "Thread", ImmediateThread),
        ):
            await upload_server.recover_interrupted_lesson_jobs()

        run_job.assert_called_once_with(
            queued["video_path"], "Restart lesson", self.job_id, 2
        )
        self.assertEqual(len(started), 1)
        self.assertNotIn(self.job_id, upload_server._ACTIVE_JOB_IDS)

    async def test_startup_recovers_failed_learning_job_when_retry_checkpoint_exists(self):
        failed_learning = {
            **self.job,
            "status": "failed",
            "current_stage": "understand_strategies",
            "source_sha256": "c" * 64,
            "video_path": str(self.video_dir / "lesson.mp4"),
            "lesson_name": "Retry learning",
            "audio_track_index": 0,
            "stages": [],
        }

        class ImmediateThread:
            def __init__(self, target, args, daemon, name):
                self.target = target
                self.args = args
            def start(self):
                self.target(*self.args)

        with (
            patch.object(upload_server, "list_recoverable_jobs", return_value=[failed_learning]),
            patch.object(upload_server, "next_checkpoint_available_at", return_value=9999999999),
            patch.object(upload_server, "validate_job_source"),
            patch.object(upload_server, "_run_background_lesson") as run_job,
            patch.object(upload_server.threading, "Thread", ImmediateThread),
        ):
            await upload_server.recover_interrupted_lesson_jobs()

        run_job.assert_called_once_with(
            failed_learning["video_path"], "Retry learning", self.job_id, 0
        )
        self.assertNotIn(self.job_id, upload_server._ACTIVE_JOB_IDS)

    async def test_status_endpoint_returns_only_progress_fields(self):
        with patch.object(upload_server, "get_job", return_value=self.job):
            result = await upload_server.processing_job_status(self.job_id)
        self.assertEqual(result["job_id"], self.job_id)
        self.assertEqual(result["next_stage"], "inspect_video")
        self.assertEqual(result["stages"][0]["stage_name"], "inspect_video")
        self.assertIs(result["worker_active"], False)
        self.assertNotIn("video_path", result)
        self.assertNotIn("source_sha256", result)

    async def test_status_endpoint_reports_active_worker(self):
        upload_server._ACTIVE_JOB_IDS.add(self.job_id)
        with patch.object(upload_server, "get_job", return_value=self.job):
            result = await upload_server.processing_job_status(self.job_id)
        self.assertIs(result["worker_active"], True)

    async def test_background_worker_retries_learning_stage_from_persisted_deadline(self):
        learning_job = {
            **self.job,
            "status": "failed",
            "current_stage": "understand_strategies",
            "source_sha256": "a" * 64,
        }
        calls = []

        def process(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                return False, "temporary quota failure", self.job_id
            return True, "completed", self.job_id

        upload_server._ACTIVE_JOB_IDS.add(self.job_id)
        with (
            patch.object(upload_server, "get_job", side_effect=[learning_job, learning_job, learning_job]),
            patch("lesson_job_runner.process_lesson_resumable", side_effect=process),
            patch.object(upload_server, "next_checkpoint_available_at", return_value=0),
            patch.object(upload_server, "fail_job") as fail,
        ):
            upload_server._run_background_lesson(
                "lesson.mp4", "Test lesson", self.job_id
            )
        self.assertEqual(len(calls), 2)
        fail.assert_not_called()
        self.assertNotIn(self.job_id, upload_server._ACTIVE_JOB_IDS)

    async def test_background_failure_is_saved_and_active_lock_released(self):
        upload_server._ACTIVE_JOB_IDS.add(self.job_id)
        with (
            patch.object(upload_server, "get_job", return_value=self.job),
            patch("lesson_job_runner.process_lesson_resumable",
                  return_value=(False, "test failure", self.job_id)),
            patch.object(upload_server, "fail_job") as fail,
        ):
            upload_server._run_background_lesson(
                "lesson.mp4", "Test lesson", self.job_id
            )
        fail.assert_called_once_with(self.job_id, "test failure")
        self.assertNotIn(self.job_id, upload_server._ACTIVE_JOB_IDS)


if __name__ == "__main__":
    unittest.main()
