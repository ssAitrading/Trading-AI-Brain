import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from teacher_learning_pipeline import run_teacher_learning


class LocalVLMTeacherPipelineTests(unittest.TestCase):
    def test_local_provider_avoids_gemini_clip_analysis_and_synthesis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_sha = "d" * 64
            manifest = root / "clip_manifest.json"
            manifest.write_text(json.dumps({
                "clip_id": "clip-local",
                "source_video_sha256": source_sha,
                "market_type": "binary_options_live",
                "otc_allowed": False,
            }), encoding="utf-8")
            index = root / "clip_index.json"
            index.write_text(json.dumps({
                "market_type": "binary_options_live",
                "otc_allowed": False,
                "source_video_sha256": source_sha,
                "clips": [{"clip_id": "clip-local", "manifest": str(manifest)}],
            }), encoding="utf-8")
            episode = {
                "strategy_episode_id": "episode-local",
                "source_video_sha256": source_sha,
                "claims": [],
            }
            episode_result = {
                "analysis_coverage_complete": True,
                "episode_count": 1,
                "episodes": [episode],
            }
            with (
                patch.dict(os.environ, {"TRADING_AI_TEACHER_PROVIDER": "local_llama_cpp"}, clear=False),
                patch("scripts.analyze_strategy_clips._translate_clip_manifests", return_value={"translated_clip_count": 1}) as translate,
                patch("local_vlm_strategy_teacher.analyze_clip_index_local", return_value={
                    "failed": 0, "waiting": 0, "hypotheses_saved": 1,
                }) as local_analyze,
                patch("local_vlm_strategy_teacher.synthesize_episode_local", return_value={
                    "strategy_episode_id": "episode-local",
                    "human_verified": False,
                    "needs_human_review": True,
                    "approved_for_signal_engine": False,
                }) as local_synthesize,
                patch("gemini_strategy_teacher.analyze_clip_index") as gemini_analyze,
                patch("teacher_learning_pipeline.load_dossiers", return_value=[{}]),
                patch("teacher_learning_pipeline.build_strategy_episodes", return_value=episode_result),
                patch("teacher_learning_pipeline.extract_strategy_video_clips", return_value={"status": "completed", "episodes": [], "clip_count": 0}),
                patch("teacher_learning_pipeline.synthesize_episode") as gemini_synthesize,
            ):
                result = run_teacher_learning(
                    index, root / "learning",
                    market_type="binary_options_live",
                    translation_model="gemini-3.8-flash",
                    request_gate_db_path=root / "request-gate.sqlite3",
                )
            self.assertEqual(result["analysis_provider"], "local_llama_cpp")
            self.assertFalse(result["approved_for_signal_engine"])
            local_analyze.assert_called_once()
            local_synthesize.assert_called_once()
            gemini_analyze.assert_not_called()
            gemini_synthesize.assert_not_called()
            # The legacy Gemini translation-model argument must never be sent to Whisper.
            self.assertIsNone(translate.call_args.kwargs["model"])


if __name__ == "__main__":
    unittest.main()
