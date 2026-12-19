import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from completed_job_integrity import verify_completed_job
from processing_jobs import ProcessingJobError


class CompletedJobIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.previous_cwd = os.getcwd()
        os.chdir(self.temp.name)
        self.addCleanup(os.chdir, self.previous_cwd)
        self.job_id = "a" * 32
        self.lesson_id = 17
        self.artifact = Path("lesson_output") / self.job_id / "lesson_data.json"
        self.artifact.parent.mkdir(parents=True)
        self.job = {
            "status": "completed",
            "stages": [{
                "stage_name": "save_lesson",
                "status": "completed",
                "output": {
                    "lesson_id": self.lesson_id,
                    "lesson_data_path": str(self.artifact),
                },
            }],
        }
        self.lesson_data = {
            "processing_job_id": self.job_id,
            "lesson_id": self.lesson_id,
            "transcript": [{"text": "sample"}],
            "frames": [{"timestamp": 1.0}],
        }
        self.write_artifact()
        self.refresh_expected_sha256()

    def refresh_expected_sha256(self):
        self.job["stages"][0]["output"]["lesson_data_sha256"] = hashlib.sha256(
            self.artifact.read_bytes()
        ).hexdigest()

    def write_artifact(self):
        self.artifact.write_text(
            json.dumps(self.lesson_data), encoding="utf-8"
        )

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_completed_job_requires_matching_artifact_and_database_record(self, lookup):
        self.assertEqual(verify_completed_job(self.job, self.job_id), self.lesson_id)
        lookup.assert_called_once_with(self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_valid_json_modified_after_completion_is_rejected_by_checksum(self, _lookup):
        self.lesson_data["transcript"][0]["text"] = "tampered but valid JSON"
        self.write_artifact()
        with self.assertRaisesRegex(ProcessingJobError, "SHA-256 mismatch"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_missing_artifact_checksum_is_rejected(self, _lookup):
        self.job["stages"][0]["output"].pop("lesson_data_sha256")
        with self.assertRaisesRegex(ProcessingJobError, "missing or invalid SHA-256"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_malformed_artifact_checksum_is_rejected(self, _lookup):
        self.job["stages"][0]["output"]["lesson_data_sha256"] = "not-a-sha256"
        with self.assertRaisesRegex(ProcessingJobError, "missing or invalid SHA-256"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_missing_final_artifact_is_rejected(self, _lookup):
        self.artifact.unlink()
        with self.assertRaisesRegex(ProcessingJobError, "artifact is missing"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_corrupt_final_artifact_is_rejected(self, _lookup):
        self.artifact.write_text("{broken", encoding="utf-8")
        with self.assertRaisesRegex(ProcessingJobError, "corrupt"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=17)
    def test_artifact_for_another_job_is_rejected(self, _lookup):
        self.lesson_data["processing_job_id"] = "b" * 32
        self.write_artifact()
        self.refresh_expected_sha256()
        with self.assertRaisesRegex(ProcessingJobError, "does not match"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=None)
    def test_missing_database_lesson_is_rejected(self, _lookup):
        with self.assertRaisesRegex(ProcessingJobError, "database record is missing"):
            verify_completed_job(self.job, self.job_id)

    @patch("completed_job_integrity.get_lesson_id_by_processing_job_id", return_value=99)
    def test_mismatched_database_lesson_id_is_rejected(self, _lookup):
        with self.assertRaisesRegex(ProcessingJobError, "database record is missing"):
            verify_completed_job(self.job, self.job_id)


if __name__ == "__main__":
    unittest.main()
