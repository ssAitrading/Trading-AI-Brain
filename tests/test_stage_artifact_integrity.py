import tempfile
import unittest
from pathlib import Path

from lesson_job_runner import (
    _seal_stage_artifacts,
    _verify_stage_artifacts,
)
from processing_jobs import ProcessingJobError


class StageArtifactIntegrityTests(unittest.TestCase):
    def test_seal_and_verify_file_backed_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "transcript.json"
            artifact.write_text('[{"text":"teacher"}]', encoding="utf-8")
            sealed = _seal_stage_artifacts({"transcript_path": str(artifact)})
            self.assertEqual(len(sealed["artifact_sha256"]["transcript_path"]), 64)
            _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_modified_file_backed_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "transcript.json"
            artifact.write_text('[{"text":"teacher"}]', encoding="utf-8")
            sealed = _seal_stage_artifacts({"transcript_path": str(artifact)})
            artifact.write_text('[{"text":"changed"}]', encoding="utf-8")
            with self.assertRaisesRegex(ProcessingJobError, "missing or changed"):
                _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_missing_file_backed_checkpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "frames.json"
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
            manifest = Path(directory) / "manifest.json"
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
            manifest = Path(directory) / "manifest.json"
            manifest.write_text("{}", encoding="utf-8")
            sealed = _seal_stage_artifacts(
                {"checkpoint_manifest": str(manifest)}
            )
            manifest.unlink()
            with self.assertRaisesRegex(ProcessingJobError, "missing or changed"):
                _verify_stage_artifacts(sealed, "transcribe_audio")

    def test_non_file_checkpoint_needs_no_file_digest(self):
        _verify_stage_artifacts({"video_info": {"duration": 12}}, "inspect_video")


if __name__ == "__main__":
    unittest.main()
