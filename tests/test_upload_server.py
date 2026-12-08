import tempfile
import unittest
from pathlib import Path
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

    def test_upload_page_explains_resume_and_supports_clearing_job_id(self):
        self.assertIn("same original video", upload_server.PAGE)
        self.assertIn("clearProcessingJob", upload_server.PAGE)
        self.assertIn("/api/jobs/", upload_server.PAGE)

    async def test_process_returns_job_id_and_schedules_background_work(self):
        tasks = BackgroundTasks()
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch.object(upload_server, "create_job", return_value=self.job) as create,
        ):
            result = await upload_server.process_video(
                "lesson.mp4", "Test lesson", "forex", tasks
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
        ):
            with self.assertRaises(HTTPException) as raised:
                await upload_server.process_video(
                    "lesson.mp4", "OTC lesson", "otc", tasks
                )
        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("Only normal Forex", raised.exception.detail)
        create.assert_not_called()

    async def test_existing_active_job_is_not_scheduled_twice(self):
        tasks = BackgroundTasks()
        upload_server._ACTIVE_JOB_IDS.add(self.job_id)
        with (
            patch.object(upload_server, "VIDEO_DIR", self.video_dir),
            patch.object(upload_server, "get_job", return_value=self.job),
        ):
            result = await upload_server.process_video(
                "lesson.mp4", "Test lesson", "forex", tasks, self.job_id
            )
        self.assertEqual(result["job_id"], self.job_id)
        self.assertEqual(result["status"], "queued")
        self.assertEqual(tasks.tasks, [])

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

    async def test_background_failure_is_saved_and_active_lock_released(self):
        upload_server._ACTIVE_JOB_IDS.add(self.job_id)
        with (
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
