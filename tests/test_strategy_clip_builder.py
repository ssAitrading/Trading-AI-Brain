import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from strategy_clip_builder import build_strategy_clips, propose_teaching_windows, _probe_duration


class StrategyClipBuilderTests(unittest.TestCase):
    def test_reads_selected_wav_duration_without_ffprobe(self):
        with tempfile.TemporaryDirectory() as temp:
            audio_path = Path(temp) / "selected.wav"
            with wave.open(str(audio_path), "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(b"\\x00\\x00" * 48000)
            with patch("strategy_clip_builder.shutil.which", return_value=None):
                self.assertEqual(_probe_duration(audio_path, "a:0", "ffprobe"), 3.0)

    def test_reads_video_duration_with_opencv_without_ffprobe(self):
        class FakeVideo:
            def isOpened(self):
                return True
            def get(self, prop):
                import cv2
                return {
                    cv2.CAP_PROP_FPS: 25.0,
                    cv2.CAP_PROP_FRAME_COUNT: 100.0,
                }[prop]
            def release(self):
                pass

        with tempfile.TemporaryDirectory() as temp:
            video_path = Path(temp) / "source.mp4"
            video_path.write_bytes(b"video")
            with patch("strategy_clip_builder.shutil.which", return_value=None), \\
                 patch("strategy_clip_builder.cv2.VideoCapture", return_value=FakeVideo()):
                self.assertEqual(_probe_duration(video_path, "v:0", "ffprobe"), 4.0)

    def test_proposes_full_coverage_review_windows(self):
        segments = [
            {"start": 0.0, "end": 30.0, "text": "Intro"},
            {"start": 35.0, "end": 70.0, "text": "Explanation"},
            {"start": 100.0, "end": 150.0, "text": "Chart example"},
        ]
        windows = propose_teaching_windows(
            segments, duration_seconds=160, max_window_seconds=60,
            max_silence_seconds=12, overlap_seconds=5,
        )
        self.assertGreaterEqual(len(windows), 3)
        self.assertEqual(windows[0]["start"], 0.0)
        self.assertTrue(all(w["status"] == "needs_semantic_review" for w in windows))
        self.assertTrue(all(w["is_strategy_label"] is False for w in windows))
        self.assertGreaterEqual(max(w["end"] for w in windows), 150.0)
        self.assertEqual(windows[-1]["end"], 160.0)
        for previous, current in zip(windows, windows[1:]):
            self.assertLessEqual(current["start"], previous["end"])

    def test_proposes_windows_even_when_asr_misses_the_entire_lesson(self):
        windows = propose_teaching_windows([], duration_seconds=125, max_window_seconds=60, overlap_seconds=5)
        self.assertTrue(windows)
        self.assertEqual(windows[0]["start"], 0.0)
        self.assertEqual(windows[-1]["end"], 125.0)
        self.assertTrue(all(w["includes_silent_or_untranscribed_intervals"] for w in windows))

    def test_rejects_invalid_windows_and_otc(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "lesson.mp4"
            source.write_bytes(b"fake video")
            with self.assertRaises(ValueError):
                build_strategy_clips(source, [{"start": 2, "end": 1}], [], Path(temp) / "out")
            with self.assertRaises(ValueError):
                build_strategy_clips(source, [{"start": 0, "end": 2}], [], Path(temp) / "out", market_type="otc")

    def test_uses_the_selected_audio_track_for_video_and_audio_clips(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "lesson.mp4"
            selected_audio = root / "selected_track.wav"
            source.write_bytes(b"fake video")
            selected_audio.write_bytes(b"selected audio track")
            commands = []

            def fake_run(command):
                commands.append(command)
                Path(command[-1]).write_bytes(b"generated media")

            with patch("strategy_clip_builder._run", side_effect=fake_run), \
                 patch("strategy_clip_builder._probe_duration", side_effect=[30.0, 30.0]):
                result = build_strategy_clips(
                    source, [{"clip_id": "selected_track", "start": 2, "end": 5}],
                    [], root / "clips", source_audio_path=selected_audio,
                )

            self.assertIn(str(selected_audio), commands[0])
            self.assertEqual(commands[1][commands[1].index("-i") + 1], str(selected_audio))
            manifest = json.loads(
                (root / "clips" / "selected_track" / "clip_manifest.json").read_text()
            )
            self.assertEqual(manifest["source_audio"], str(selected_audio.resolve()))
            self.assertTrue(manifest["source_audio_sha256"])
            self.assertEqual(result["clip_count"], 1)

    def test_rejects_duplicate_clip_ids_before_creating_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "lesson.mp4"
            source.write_bytes(b"fake video")
            output = root / "clips"
            with patch("strategy_clip_builder._probe_duration") as probe:
                with self.assertRaisesRegex(ValueError, "Duplicate clip_id"):
                    build_strategy_clips(
                        source,
                        [
                            {"clip_id": "duplicate", "start": 0, "end": 5},
                            {"clip_id": "duplicate", "start": 5, "end": 10},
                        ],
                        [], output,
                    )
            probe.assert_not_called()
            self.assertFalse(output.exists())

    def test_rejects_windows_beyond_source_video_or_selected_audio_duration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "lesson.mp4"
            selected_audio = root / "selected.wav"
            source.write_bytes(b"fake video")
            selected_audio.write_bytes(b"fake audio")
            with patch("strategy_clip_builder._probe_duration", side_effect=[10.0, 20.0]):
                with self.assertRaisesRegex(ValueError, "beyond source video duration"):
                    build_strategy_clips(
                        source, [{"clip_id": "too_long", "start": 0, "end": 12}],
                        [], root / "video_out",
                    )
            with patch("strategy_clip_builder._probe_duration", side_effect=[20.0, 8.0]):
                with self.assertRaisesRegex(ValueError, "beyond selected audio duration"):
                    build_strategy_clips(
                        source, [{"clip_id": "audio_too_short", "start": 0, "end": 10}],
                        [], root / "audio_out", source_audio_path=selected_audio,
                    )

    def test_builds_aligned_transcript_and_frame_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "lesson.mp4"
            source.write_bytes(b"fake video")
            output = root / "clips"

            def fake_run(command):
                Path(command[-1]).write_bytes(b"generated media")

            transcript = [
                {"start": 9.5, "end": 10.5, "text": "setup"},
                {"start": 12.0, "end": 13.0, "text": "entry"},
                {"start": 20.0, "end": 21.0, "text": "outside"},
            ]
            frames = [
                {"timestamp": 10.0, "path": "frame_10.jpg"},
                {"timestamp": 19.0, "path": "frame_19.jpg"},
                {"timestamp": 21.0, "path": "frame_21.jpg"},
            ]
            with patch("strategy_clip_builder._run", side_effect=fake_run), \
                 patch("strategy_clip_builder._probe_duration", return_value=30.0):
                result = build_strategy_clips(
                    source, [{"clip_id": "clip_a", "start": 10, "end": 20}],
                    transcript, output, frames, lesson_id="lesson-1",
                )

            self.assertEqual(result["clip_count"], 1)
            index = json.loads((output / "clip_index.json").read_text())
            self.assertEqual(index["clips"][0]["clip_id"], "clip_a")
            self.assertTrue(Path(index["clips"][0]["manifest"]).is_file())
            self.assertTrue(Path(index["clips"][0]["video"]).is_file())
            manifest = json.loads((output / "clip_a" / "clip_manifest.json").read_text())
            self.assertEqual(manifest["source_start_seconds"], 10.0)
            self.assertEqual(manifest["source_end_seconds"], 20.0)
            self.assertEqual(len(manifest["transcript_segments"]), 2)
            self.assertEqual(manifest["transcript_segments"][0]["clip_start"], 0.0)
            self.assertEqual(manifest["transcript_segments"][1]["clip_start"], 2.0)
            self.assertEqual(len(manifest["chart_frames"]), 2)
            self.assertEqual(manifest["chart_frames"][0]["clip_timestamp"], 0.0)
            self.assertEqual(manifest["understanding_status"], "not_performed")
            self.assertFalse(manifest["approved_for_signal_engine"])
            self.assertTrue((output / "clip_a" / "source_clip.mp4").is_file())
            self.assertTrue((output / "clip_a" / "source_audio.wav").is_file())


if __name__ == "__main__":
    unittest.main()
