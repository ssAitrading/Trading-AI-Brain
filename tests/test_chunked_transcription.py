import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import chunked_transcription


def fake_ffmpeg(command, **kwargs):
    Path(command[-1]).write_bytes(b"fake wav output")


class ChunkedTranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "source.wav"
        self.audio.write_bytes(b"test audio")
        self.checkpoints = self.root / "checkpoints"

    @patch("chunked_transcription._probe_duration", return_value=125.0)
    @patch("chunked_transcription._transcribe", return_value=[])
    @patch("chunked_transcription.subprocess.run", side_effect=fake_ffmpeg)
    def test_all_chunks_are_checkpointed_and_coverage_is_complete(
        self, run, transcribe, probe
    ):
        result = chunked_transcription.transcribe_audio_checkpointed(
            str(self.audio), self.checkpoints, chunk_seconds=60, overlap_seconds=3
        )
        self.assertTrue(result["coverage_complete"])
        self.assertEqual(result["chunk_count"], 3)
        self.assertEqual(result["completed_chunk_count"], 3)
        self.assertEqual(transcribe.call_count, 3)
        manifest = json.loads(Path(result["checkpoint_manifest"]).read_text())
        self.assertEqual(manifest["completed_chunks"], [0, 1, 2])
        self.assertTrue((self.checkpoints / "transcription.lock").is_file())

    @patch("chunked_transcription._probe_duration", return_value=125.0)
    @patch("chunked_transcription._transcribe", return_value=[])
    @patch("chunked_transcription.subprocess.run", side_effect=fake_ffmpeg)
    def test_retry_reuses_completed_chunk_outputs(
        self, run, transcribe, probe
    ):
        first = chunked_transcription.transcribe_audio_checkpointed(
            str(self.audio), self.checkpoints, chunk_seconds=60, overlap_seconds=3
        )
        second = chunked_transcription.transcribe_audio_checkpointed(
            str(self.audio), self.checkpoints, chunk_seconds=60, overlap_seconds=3
        )
        self.assertEqual(first["transcript"], second["transcript"])
        self.assertEqual(transcribe.call_count, 3)
        self.assertEqual(run.call_count, 3)

    @patch("chunked_transcription._probe_duration", return_value=125.0)
    @patch("chunked_transcription._transcribe", return_value=[])
    @patch("chunked_transcription.subprocess.run", side_effect=fake_ffmpeg)
    def test_corrupt_chunk_checkpoint_is_reprocessed(
        self, run, transcribe, probe
    ):
        chunked_transcription.transcribe_audio_checkpointed(
            str(self.audio), self.checkpoints, chunk_seconds=60, overlap_seconds=3
        )
        chunk_file = self.checkpoints / "chunks" / "chunk_000001.json"
        chunk_file.write_text("corrupted", encoding="utf-8")
        result = chunked_transcription.transcribe_audio_checkpointed(
            str(self.audio), self.checkpoints, chunk_seconds=60, overlap_seconds=3
        )
        self.assertTrue(result["coverage_complete"])
        self.assertEqual(transcribe.call_count, 4)
        self.assertEqual(run.call_count, 4)

    @patch("chunked_transcription._probe_duration", return_value=125.0)
    @patch("chunked_transcription.subprocess.run", side_effect=fake_ffmpeg)
    def test_changed_chunk_settings_reject_old_checkpoint(self, run, probe):
        self.checkpoints.mkdir()
        (self.checkpoints / "manifest.json").write_text(json.dumps({
            "audio_duration": 125.0,
            "chunk_seconds": 45,
            "overlap_seconds": 3.0,
            "expected_chunks": 3,
            "completed_chunks": [],
        }))
        with self.assertRaisesRegex(RuntimeError, "settings/source duration changed"):
            chunked_transcription.transcribe_audio_checkpointed(
                str(self.audio), self.checkpoints, chunk_seconds=60, overlap_seconds=3
            )
        run.assert_not_called()

    def test_reads_wav_duration_without_ffprobe(self):
        wav_path = self.root / "valid.wav"
        with wave.open(str(wav_path), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(16000)
            audio.writeframes(bytes(64000))
        self.assertEqual(chunked_transcription._probe_duration(wav_path), 2.0)

    def test_rejects_invalid_chunk_configuration(self):
        for seconds, overlap in ((5, 1), (60, 30), (60, -1), (True, 1)):
            with self.subTest(seconds=seconds, overlap=overlap):
                with self.assertRaises(ValueError):
                    chunked_transcription.transcribe_audio_checkpointed(
                        str(self.audio), self.checkpoints,
                        chunk_seconds=seconds, overlap_seconds=overlap
                    )


if __name__ == "__main__":
    unittest.main()
