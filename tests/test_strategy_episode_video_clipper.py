import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strategy_episode_video_clipper import extract_strategy_video_clips


class StrategyEpisodeVideoClipperTests(unittest.TestCase):
    def test_extracts_focused_mp4_for_timestamped_strategy_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "lesson.mp4"
            source.write_bytes(b"source-video")
            import hashlib
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            episodes = {"episodes": [{
                "strategy_episode_id": "episode-01",
                "claims": [
                    {"evidence": [{
                        "source_start_seconds": 30.0,
                        "source_end_seconds": 38.0,
                    }]},
                    {"evidence": [{
                        "source_start_seconds": 37.0,
                        "source_end_seconds": 42.0,
                    }]},
                ],
            }]}
            calls = []

            def fake_run(command, **kwargs):
                calls.append(command)
                if command[0] == "ffprobe":
                    return type("Result", (), {"stdout": "120.0"})()
                Path(command[-1]).write_bytes(b"fake-mp4")
                return type("Result", (), {"stdout": ""})()

            with patch("strategy_episode_video_clipper.subprocess.run", side_effect=fake_run):
                result = extract_strategy_video_clips(
                    episodes,
                    {
                        "source_video": str(source),
                        "source_video_sha256": digest,
                        "market_type": "binary_options_live",
                        "otc_allowed": False,
                    },
                    root / "strategy_video_clips",
                )

            self.assertEqual(result["clip_count"], 1)
            self.assertEqual(result["episode_count"], 1)
            clip = episodes["episodes"][0]["strategy_video_clips"][0]
            self.assertEqual(clip["source_start_seconds"], 28.0)
            self.assertEqual(clip["source_end_seconds"], 44.0)
            self.assertTrue(clip["contains_original_audio"])
            self.assertTrue(Path(clip["path"]).is_file())
            self.assertIn("-map", calls[1])
            self.assertIn("0:a:0?", calls[1])

    def test_skips_episode_without_timestamped_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "lesson.mp4"
            source.write_bytes(b"source-video")
            import hashlib
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            with patch(
                "strategy_episode_video_clipper.subprocess.run",
                return_value=type("Result", (), {"stdout": "120.0"})(),
            ):
                result = extract_strategy_video_clips(
                    {"episodes": [{"strategy_episode_id": "episode-02", "claims": []}]},
                    {
                        "source_video": str(source),
                        "source_video_sha256": digest,
                        "market_type": "binary_options_live",
                        "otc_allowed": False,
                    },
                    root / "clips",
                )
            self.assertEqual(result["clip_count"], 0)
            self.assertEqual(result["skipped"][0]["reason"], "missing_timestamped_video_evidence")


if __name__ == "__main__":
    unittest.main()
