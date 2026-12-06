import sys
import types
import unittest
from unittest.mock import patch


# Media dependencies are mocked because these tests verify resource handling,
# not native codec behavior.
cv2_stub = types.ModuleType("cv2")
moviepy_stub = types.ModuleType("moviepy")
moviepy_stub.VideoFileClip = object
sys.modules.setdefault("cv2", cv2_stub)
sys.modules.setdefault("moviepy", moviepy_stub)

import video_processor


class FakeClip:
    def __init__(self, audio=True, fail_write=False):
        self.audio = self if audio else None
        self.fail_write = fail_write
        self.closed = False
        self.written_to = None

    def write_audiofile(self, path):
        self.written_to = path
        if self.fail_write:
            raise RuntimeError("codec failure")

    def close(self):
        self.closed = True


class VideoProcessorTests(unittest.TestCase):
    def test_audio_extraction_closes_clip_on_success(self):
        clip = FakeClip()
        with patch.object(video_processor, "VideoFileClip", return_value=clip):
            self.assertTrue(video_processor.extract_audio("lesson.mp4", "audio.wav"))

        self.assertTrue(clip.closed)
        self.assertEqual(clip.written_to, "audio.wav")

    def test_audio_extraction_closes_clip_when_write_fails(self):
        clip = FakeClip(fail_write=True)
        with patch.object(video_processor, "VideoFileClip", return_value=clip):
            self.assertFalse(video_processor.extract_audio("lesson.mp4", "audio.wav"))

        self.assertTrue(clip.closed)

    def test_audio_extraction_closes_clip_when_no_audio_exists(self):
        clip = FakeClip(audio=False)
        with patch.object(video_processor, "VideoFileClip", return_value=clip):
            self.assertFalse(video_processor.extract_audio("silent.mp4"))

        self.assertTrue(clip.closed)

    def test_video_info_releases_capture(self):
        capture = unittest.mock.Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = [30.0, 600.0, 1280.0, 720.0]

        cv2 = sys.modules["cv2"]
        cv2.VideoCapture = object
        cv2.CAP_PROP_FPS = 1
        cv2.CAP_PROP_FRAME_COUNT = 2
        cv2.CAP_PROP_FRAME_WIDTH = 3
        cv2.CAP_PROP_FRAME_HEIGHT = 4

        with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
            info = video_processor.get_video_info("lesson.mp4")

        self.assertEqual(info["fps"], 30.0)
        capture.release.assert_called_once()


    def test_video_info_rejects_non_finite_or_malformed_frame_rate(self):
        for fps in (float("nan"), float("inf"), None, "invalid"):
            with self.subTest(fps=fps):
                capture = unittest.mock.Mock()
                capture.isOpened.return_value = True
                capture.get.side_effect = [fps, 600.0, 1280.0, 720.0]

                cv2 = sys.modules["cv2"]
                cv2.VideoCapture = object
                cv2.CAP_PROP_FPS = 1
                cv2.CAP_PROP_FRAME_COUNT = 2

                with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
                    info = video_processor.get_video_info("invalid-fps.mp4")

                self.assertIsNone(info)
                capture.release.assert_called_once()

    def test_video_info_rejects_non_finite_dimensions(self):
        capture = unittest.mock.Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = [30.0, 600.0, float("nan"), 720.0]

        cv2 = sys.modules["cv2"]
        cv2.VideoCapture = object
        cv2.CAP_PROP_FPS = 1
        cv2.CAP_PROP_FRAME_COUNT = 2
        cv2.CAP_PROP_FRAME_WIDTH = 3
        cv2.CAP_PROP_FRAME_HEIGHT = 4

        with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
            info = video_processor.get_video_info("invalid-dimensions.mp4")

        self.assertIsNone(info)
        capture.release.assert_called_once()

    def test_video_info_returns_none_and_releases_unopened_capture(self):
        capture = unittest.mock.Mock()
        capture.isOpened.return_value = False

        cv2 = sys.modules["cv2"]
        cv2.VideoCapture = object

        with patch.object(video_processor.cv2, "VideoCapture", return_value=capture):
            info = video_processor.get_video_info("broken.mp4")

        self.assertIsNone(info)
        capture.release.assert_called_once()

    def test_audio_extraction_returns_false_when_clip_cannot_open(self):
        with patch.object(
            video_processor,
            "VideoFileClip",
            side_effect=RuntimeError("cannot open video")
        ):
            self.assertFalse(video_processor.extract_audio("broken.mp4"))


if __name__ == "__main__":
    unittest.main()
