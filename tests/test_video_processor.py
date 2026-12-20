import os
import sys
import types
import unittest
from unittest.mock import patch, Mock

cv2_stub = types.ModuleType("cv2")
cv2_stub.VideoCapture = object
cv2_stub.CAP_PROP_FPS = 1
cv2_stub.CAP_PROP_FRAME_COUNT = 2
cv2_stub.CAP_PROP_FRAME_WIDTH = 3
cv2_stub.CAP_PROP_FRAME_HEIGHT = 4
sys.modules.setdefault("cv2", cv2_stub)

import video_processor


class VideoProcessorTests(unittest.TestCase):
    def test_audio_stream_parser_lists_language_tracks(self):
        result = Mock(stderr=(
            "Stream #0:1[0x1](eng): Audio: aac, 48000 Hz\n"
            "Stream #0:2[0x2](urd): Audio: aac, 48000 Hz\n"
        ))
        with patch.object(video_processor, "_run_ffmpeg", return_value=result):
            tracks = video_processor.list_audio_tracks("lesson.mp4")
        self.assertEqual(len(tracks), 2)
        self.assertEqual(tracks[0]["language"], "eng")
        self.assertEqual(tracks[1]["language"], "urd")
        self.assertEqual(tracks[1]["track_index"], 1)
        self.assertEqual(tracks[1]["stream_index"], 2)

    def test_extract_audio_maps_selected_stream(self):
        tracks = [
            {"track_index": 0, "stream_index": 1},
            {"track_index": 1, "stream_index": 2},
        ]
        result = Mock(returncode=0, stderr="")
        with (
            patch.object(video_processor, "list_audio_tracks", return_value=tracks),
            patch.object(video_processor, "_run_ffmpeg", return_value=result) as run,
            patch.object(video_processor.os.path, "isfile", return_value=True),
        ):
            self.assertTrue(video_processor.extract_audio("lesson.mp4", "audio.wav", 1))
        self.assertIn("0:2", run.call_args.args[0])

    def test_extract_audio_rejects_invalid_or_missing_track(self):
        with patch.object(video_processor, "list_audio_tracks", return_value=[{"stream_index": 1}]):
            self.assertFalse(video_processor.extract_audio("lesson.mp4", "audio.wav", -1))
            self.assertFalse(video_processor.extract_audio("lesson.mp4", "audio.wav", 2))

    def test_extract_audio_fails_if_ffmpeg_fails(self):
        with (
            patch.object(video_processor, "list_audio_tracks", return_value=[{"stream_index": 1}]),
            patch.object(video_processor, "_run_ffmpeg", return_value=Mock(returncode=1, stderr="failed")),
            patch.object(video_processor.os.path, "isfile", return_value=False),
        ):
            self.assertFalse(video_processor.extract_audio("lesson.mp4", "audio.wav", 0))

    def test_video_info_releases_capture(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = [30.0, 600.0, 1280.0, 720.0]
        with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
            info = video_processor.get_video_info("lesson.mp4")
        self.assertEqual(info["fps"], 30.0)
        capture.release.assert_called_once()

    def test_video_info_rejects_invalid_fps(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = [float("nan"), 600.0, 1280.0, 720.0]
        with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
            self.assertIsNone(video_processor.get_video_info("bad.mp4"))
        capture.release.assert_called_once()

    def test_video_info_releases_unopened_capture(self):
        capture = Mock()
        capture.isOpened.return_value = False
        with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
            self.assertIsNone(video_processor.get_video_info("broken.mp4"))
        capture.release.assert_called_once()


if __name__ == "__main__":
    unittest.main()
