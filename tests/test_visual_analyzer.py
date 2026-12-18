import os
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


cv2_stub = types.ModuleType("cv2")
cv2_stub.CAP_PROP_FPS = 1
cv2_stub.VideoCapture = object
cv2_stub.imwrite = lambda path, frame: True
cv2_stub.putText = lambda frame, *args: frame
cv2_stub.imwrite = lambda path, frame: True
sys.modules.setdefault("cv2", cv2_stub)
cv2_module = sys.modules["cv2"]
cv2_module.CAP_PROP_FPS = 1
cv2_module.VideoCapture = object
cv2_module.imwrite = lambda path, frame: True
cv2_module.putText = lambda frame, *args: frame

import visual_analyzer


class FakeCapture:
    def __init__(self, fps=2.0, frames=None, opened=True):
        self.fps = fps
        self.frames = list(frames or [])
        self.opened = opened
        self.released = False

    def isOpened(self):
        return self.opened

    def get(self, prop):
        return self.fps

    def read(self):
        if not self.frames:
            return False, None
        return True, self.frames.pop(0)

    def release(self):
        self.released = True


class VisualAnalyzerTests(unittest.TestCase):
    def test_extracts_frames_with_timestamp_metadata(self):
        capture = FakeCapture(fps=2, frames=["f0", "f1", "f2", "f3", "f4"])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture), \
                 patch.object(visual_analyzer.cv2, "imwrite", return_value=True):
                result = visual_analyzer.extract_frames(
                    "lesson.mp4", folder, interval=1, include_metadata=True
                )

        self.assertEqual([item["frame_number"] for item in result], [0, 2, 4])
        self.assertEqual([item["timestamp"] for item in result], [0.0, 1.0, 2.0])
        self.assertTrue(all(os.path.dirname(item["path"]) == folder for item in result))
        self.assertTrue(capture.released)

    def test_reports_frame_sampling_coverage_diagnostics(self):
        capture = FakeCapture(fps=2, frames=["f0", "f1", "f2", "f3", "f4", "f5"])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture):
                with patch.object(visual_analyzer.cv2, "imwrite", return_value=True):
                    result = visual_analyzer.extract_frames(
                        "lesson.mp4", folder, interval=1,
                        include_metadata=True, include_diagnostics=True
                    )

        self.assertEqual(len(result["frames"]), 3)
        self.assertTrue(result["diagnostics"]["coverage_complete"])
        self.assertEqual(result["diagnostics"]["expected_sample_count"], 3)
        self.assertEqual(result["diagnostics"]["fixed_interval_sample_count"], 3)
        self.assertEqual(result["diagnostics"]["actual_sample_count"], 3)
        self.assertIn("fixed-interval", result["diagnostics"]["coverage_basis"])
        self.assertEqual(result["diagnostics"]["max_sample_gap_seconds"], 1.0)
        self.assertIn("miss brief chart events", result["diagnostics"]["limitations"])
        self.assertTrue(capture.released)

    def test_coverage_count_uses_actual_rounded_frame_interval_for_fractional_fps(self):
        # At 29.97 FPS, round(29.97 * 5) is 150 frames. A 150-frame
        # clip contains exactly one fixed-interval sample (frame zero).
        capture = FakeCapture(fps=29.97, frames=["f"] * 150)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture):
                with patch.object(visual_analyzer.cv2, "imwrite", return_value=True):
                    result = visual_analyzer.extract_frames(
                        "lesson.mp4", folder, interval=5,
                        include_metadata=True, include_diagnostics=True,
                        adaptive_scene_sampling=False
                    )

        diagnostics = result["diagnostics"]
        self.assertEqual(diagnostics["fixed_interval_sample_count"], 1)
        self.assertEqual(diagnostics["expected_sample_count"], 1)
        self.assertTrue(diagnostics["coverage_complete"])
        self.assertTrue(capture.released)

    def test_preserves_legacy_list_of_paths_return(self):
        capture = FakeCapture(fps=1, frames=["f0", "f1"])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture), \
                 patch.object(visual_analyzer.cv2, "imwrite", return_value=True):
                result = visual_analyzer.extract_frames("lesson.mp4", folder, interval=1)

        self.assertTrue(all(isinstance(path, str) for path in result))
        self.assertEqual(len(result), 2)
        self.assertTrue(capture.released)

    def test_adaptive_sampling_adds_significant_scene_changes(self):
        capture = FakeCapture(fps=1, frames=["f0", "f1", "f2", "f3", "f4"])
        scores = iter([25.0, 2.0, 30.0, 3.0])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture):
                with patch.object(visual_analyzer.cv2, "imwrite", return_value=True):
                    with patch.object(
                        visual_analyzer, "_scene_change_score",
                        side_effect=lambda *_: next(scores)
                    ):
                        result = visual_analyzer.extract_frames(
                            "lesson.mp4", folder, interval=3, include_metadata=True,
                            include_diagnostics=True, adaptive_scene_sampling=True,
                            min_scene_gap=1
                        )

        self.assertEqual([item["frame_number"] for item in result["frames"]], [0, 1, 3])
        self.assertEqual(result["diagnostics"]["scene_change_sample_count"], 1)
        self.assertEqual(result["frames"][1]["sample_reason"], "scene_change")
        self.assertEqual(result["frames"][2]["sample_reason"], "fixed_interval_and_scene_change")
        self.assertTrue(capture.released)

    def test_adaptive_sampling_can_be_disabled_for_legacy_fixed_intervals(self):
        capture = FakeCapture(fps=1, frames=["f0", "f1", "f2", "f3"])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture):
                with patch.object(visual_analyzer.cv2, "imwrite", return_value=True):
                    with patch.object(
                        visual_analyzer, "_scene_change_score",
                        side_effect=AssertionError("must not score")
                    ):
                        result = visual_analyzer.extract_frames(
                            "lesson.mp4", folder, interval=2, include_metadata=True,
                            adaptive_scene_sampling=False
                        )

        self.assertEqual([item["frame_number"] for item in result], [0, 2])

    def test_invalid_scene_sampling_settings_are_rejected_before_opening_video(self):
        invalid = (
            {"scene_threshold": 0},
            {"scene_threshold": float("nan")},
            {"min_scene_gap": -1},
            {"adaptive_scene_sampling": "yes"},
        )
        for settings in invalid:
            with self.subTest(settings=settings):
                with patch.object(visual_analyzer.cv2, "VideoCapture") as capture:
                    with self.assertRaises(ValueError):
                        visual_analyzer.extract_frames("lesson.mp4", **settings)
                capture.assert_not_called()

    def test_invalid_interval_is_rejected(self):
        with self.assertRaises(ValueError):
            visual_analyzer.extract_frames("lesson.mp4", interval=0)

    def test_non_finite_and_malformed_intervals_are_rejected_before_opening_video(self):
        for interval in (float("nan"), float("inf"), float("-inf"), "invalid", None, True):
            with self.subTest(interval=interval):
                with patch.object(visual_analyzer.cv2, "VideoCapture") as capture:
                    with self.assertRaises(ValueError):
                        visual_analyzer.extract_frames("lesson.mp4", interval=interval)
                capture.assert_not_called()

    def test_invalid_fps_returns_empty_and_releases_capture(self):
        for fps in (0, float("nan"), float("inf"), None, "invalid"):
            with self.subTest(fps=fps):
                capture = FakeCapture(fps=fps, frames=["f0"])
                with tempfile.TemporaryDirectory() as folder:
                    with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture):
                        result = visual_analyzer.extract_frames("lesson.mp4", folder)

                self.assertEqual(result, [])
                self.assertTrue(capture.released)

    def test_failed_frame_write_raises_and_releases_capture(self):
        capture = FakeCapture(fps=1, frames=["f0"])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture), \
                 patch.object(visual_analyzer.cv2, "imwrite", return_value=False):
                with self.assertRaises(OSError):
                    visual_analyzer.extract_frames("lesson.mp4", folder)

        self.assertTrue(capture.released)


    def test_every_saved_frame_gets_a_visible_timestamp_overlay(self):
        capture = FakeCapture(fps=2, frames=["f0", "f1", "f2"])
        labels = []

        def record_text(frame, label, *args):
            labels.append(label)
            return frame

        with tempfile.TemporaryDirectory() as folder:
            with patch.object(visual_analyzer.cv2, "VideoCapture", return_value=capture), \\
                 patch.object(visual_analyzer.cv2, "imwrite", return_value=True), \\
                 patch.object(visual_analyzer.cv2, "putText", side_effect=record_text):
                result = visual_analyzer.extract_frames(
                    "lesson.mp4", folder, interval=1, include_metadata=True,
                    adaptive_scene_sampling=False
                )

        self.assertEqual(labels, [
            "00:00:00.000", "00:00:00.000",
            "00:00:01.000", "00:00:01.000",
        ])
        self.assertTrue(all(item["timestamp_burned_in"] for item in result))
        self.assertEqual(
            [item["timestamp_label"] for item in result],
            ["00:00:00.000", "00:00:01.000"]
        )
        self.assertTrue(capture.released)

    def test_timestamp_format_handles_hour_boundary_and_milliseconds(self):
        self.assertEqual(visual_analyzer._format_timestamp(3661.234), "01:01:01.234")


if __name__ == "__main__":
    unittest.main()
