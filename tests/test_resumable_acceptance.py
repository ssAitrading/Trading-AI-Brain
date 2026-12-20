import tempfile
import unittest
from pathlib import Path

from scripts.smoke_test_resumable_lesson import _check_frames, _check_transcript


class ResumableAcceptanceHelperTests(unittest.TestCase):
    def test_transcript_requires_nonempty_text_and_valid_in_range_timestamps(self):
        valid = [
            {"start": 0.0, "end": 1.5, "text": "Wait for the retest."},
            {"start": 1.5, "end": 2.0, "text": "Confirm the close."},
        ]
        self.assertEqual(
            _check_transcript(valid, 2.0),
            (True, "valid timestamped transcript"),
        )

    def test_transcript_rejects_empty_text_and_out_of_range_timestamp(self):
        self.assertFalse(_check_transcript(
            [{"start": 0.0, "end": 1.0, "text": "  "}], 2.0
        )[0])
        self.assertFalse(_check_transcript(
            [{"start": 0.0, "end": 3.0, "text": "Late segment"}], 2.0
        )[0])

    def test_transcript_rejects_boolean_and_nonfinite_timestamps(self):
        self.assertFalse(_check_transcript(
            [{"start": False, "end": 1.0, "text": "Invalid"}], 2.0
        )[0])
        self.assertFalse(_check_transcript(
            [{"start": 0.0, "end": float("nan"), "text": "Invalid"}], 2.0
        )[0])

    def test_frames_require_existing_files_and_in_range_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            frame_path = Path(directory) / "frame.jpg"
            frame_path.write_bytes(b"synthetic frame")
            valid = [{"path": str(frame_path), "timestamp": 1.0}]
            self.assertEqual(
                _check_frames(valid, 2.0),
                (True, "all frame files and timestamps are valid"),
            )

    def test_frames_reject_missing_files_and_out_of_range_timestamps(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.jpg"
            self.assertFalse(_check_frames(
                [{"path": str(missing), "timestamp": 1.0}], 2.0
            )[0])
            existing = Path(directory) / "frame.jpg"
            existing.write_bytes(b"synthetic frame")
            self.assertFalse(_check_frames(
                [{"path": str(existing), "timestamp": 3.0}], 2.0
            )[0])


if __name__ == "__main__":
    unittest.main()
