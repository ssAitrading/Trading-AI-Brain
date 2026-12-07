import json
import tempfile
import unittest
from pathlib import Path

from lesson_job_runner import (
    _seal_stage_artifacts,
    _verify_stage_artifacts,
)
from processing_jobs import ProcessingJobError


class StageArtifactIntegrityTests(unittest.TestCase):
    @staticmethod
    def _job_dir(directory):
        job_dir = Path(directory) / ("f" * 32)
        job_dir.mkdir()
        return job_dir

    def test_seal_and_verify_file_backed_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = self._job_dir(directory) / "transcript.json"
            artifact.write_text('[{"text":"teacher"}]', encoding="utf-8")
            sealed = _seal_stage_artifacts({"transcript_path": str(artifact)})
            self.assertEqual(len(sealed["artifact_sha256"]["transcript_path"]), 64)
            _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_modified_file_backed_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = self._job_dir(directory) / "transcript.json"
            artifact.write_text('[{"text":"teacher"}]', encoding="utf-8")
            sealed = _seal_stage_artifacts({"transcript_path": str(artifact)})
            artifact.write_text('[{"text":"changed"}]', encoding="utf-8")
            with self.assertRaisesRegex(ProcessingJobError, "missing or changed"):
                _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_missing_file_backed_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = self._job_dir(directory) / "frames.json"
            artifact.write_text("[]", encoding="utf-8")
            sealed = _seal_stage_artifacts({"frames_path": str(artifact)})
            artifact.unlink()
            with self.assertRaisesRegex(ProcessingJobError, "missing or changed"):
                _verify_stage_artifacts(sealed, "extract_frames")

    def test_legacy_file_checkpoint_without_digest_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "linked.json"
            artifact.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ProcessingJobError, "no integrity checkpoint"):
                _verify_stage_artifacts(
                    {"linked_path": str(artifact)}, "link_evidence"
                )

    def test_transcription_manifest_is_sealed_and_verified(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._job_dir(directory) / "manifest.json"
            manifest.write_text('{"completed_chunks":[0]}', encoding="utf-8")
            sealed = _seal_stage_artifacts(
                {"checkpoint_manifest": str(manifest)}
            )
            self.assertIn("checkpoint_manifest", sealed["artifact_sha256"])
            _verify_stage_artifacts(sealed, "transcribe_audio")
            manifest.write_text('{"completed_chunks":[1]}', encoding="utf-8")
            with self.assertRaisesRegex(ProcessingJobError, "missing or changed"):
                _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_missing_transcription_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = self._job_dir(directory) / "manifest.json"
            manifest.write_text("{}", encoding="utf-8")
            sealed = _seal_stage_artifacts(
                {"checkpoint_manifest": str(manifest)}
            )
            manifest.unlink()
            with self.assertRaisesRegex(ProcessingJobError, "missing or changed"):
                _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_chart_images_are_sealed_and_verified_with_frames_json(self):
        with tempfile.TemporaryDirectory() as directory:
            job_dir = Path(directory) / "lesson_output" / ("a" * 32)
            frames_dir = job_dir / "frames"
            frames_dir.mkdir(parents=True)
            frame = frames_dir / "frame_0.jpg"
            frame.write_bytes(b"chart image bytes")
            frames_json = job_dir / "frames.json"
            frames_json.write_text(
                json.dumps([{"path": str(frame), "timestamp": 0.0}]),
                encoding="utf-8",
            )
            sealed = _seal_stage_artifacts({"frames_path": str(frames_json)})
            self.assertEqual(len(sealed["nested_artifact_sha256"]), 1)
            _verify_stage_artifacts(sealed, "extract_frames")
            frame.write_bytes(b"changed chart image")
            with self.assertRaisesRegex(ProcessingJobError, "Nested chart/image artifacts"):
                _verify_stage_artifacts(sealed, "extract_frames")

    def test_missing_nested_chart_image_fails_when_sealing(self):
        with tempfile.TemporaryDirectory() as directory:
            job_dir = Path(directory) / "lesson_output" / ("b" * 32)
            job_dir.mkdir(parents=True)
            frames_json = job_dir / "frames.json"
            missing_frame = job_dir / "frames" / "missing.jpg"
            frames_json.write_text(
                json.dumps([{"path": str(missing_frame), "timestamp": 0.0}]),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ProcessingJobError, "Nested stage artifact"):
                _seal_stage_artifacts({"frames_path": str(frames_json)})

    def test_nested_chart_image_cannot_reference_another_job_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "lesson_output"
            job_dir = root / ("d" * 32)
            other_job = root / ("e" * 32)
            job_dir.mkdir(parents=True)
            other_job.mkdir(parents=True)
            foreign_frame = other_job / "frame.jpg"
            foreign_frame.write_bytes(b"another job's chart")
            frames_json = job_dir / "frames.json"
            frames_json.write_text(
                json.dumps([{"path": str(foreign_frame), "timestamp": 0.0}]),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ProcessingJobError, "escapes its job directory"):
                _seal_stage_artifacts({"frames_path": str(frames_json)})

    def test_nested_chart_image_path_cannot_escape_job_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            job_dir = Path(directory) / "lesson_output" / ("c" * 32)
            job_dir.mkdir(parents=True)
            frames_json = job_dir / "frames.json"
            outside = Path(directory) / "outside.jpg"
            outside.write_bytes(b"not a job artifact")
            frames_json.write_text(
                json.dumps([{"path": str(outside), "timestamp": 0.0}]),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ProcessingJobError, "escapes its job directory"):
                _seal_stage_artifacts({"frames_path": str(frames_json)})

    def test_non_file_checkpoint_needs_no_file_digest(self):
        _verify_stage_artifacts({"video_info": {"duration": 12}}, "inspect_video")


if __name__ == "__main__":
    unittest.main()
