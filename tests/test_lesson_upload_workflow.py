import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lesson_upload_workflow import process_uploaded_lesson


class LessonUploadWorkflowTests(unittest.TestCase):
    def test_upload_uses_resumable_binary_options_learning_pipeline(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "teacher.mp4"
            video.write_bytes(b"synthetic lesson")
            with patch("lesson_job_runner.process_lesson_resumable") as runner:
                runner.return_value = (True, "completed", "a" * 32)
                result = process_uploaded_lesson(
                    str(video), "Teacher Lesson", "binary_options_live", 0,
                )
        self.assertEqual(result, (True, "completed", "a" * 32))
        runner.assert_called_once_with(
            str(video),
            "Teacher Lesson",
            market_type="binary_options_live",
            audio_track_index=0,
        )

    def test_upload_preserves_selected_audio_track(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "teacher.mp4"
            video.write_bytes(b"synthetic lesson")
            with patch("lesson_job_runner.process_lesson_resumable") as runner:
                runner.return_value = (False, "paused", "b" * 32)
                process_uploaded_lesson(
                    str(video), "Urdu Lesson", "binary_options_live", 1,
                )
        self.assertEqual(runner.call_args.kwargs["audio_track_index"], 1)


if __name__ == "__main__":
    unittest.main()
