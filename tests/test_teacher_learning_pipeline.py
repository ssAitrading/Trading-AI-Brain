import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from teacher_learning_pipeline import run_teacher_learning


class TeacherLearningPipelineTests(unittest.TestCase):
    def test_forex_source_is_quarantined_without_calling_gemini(self):
        result = run_teacher_learning(
            "missing-clip-index.json",
            "unused-output",
            market_type="forex",
        )
        self.assertEqual(result["status"], "quarantined_non_binary_options_source")
        self.assertFalse(result["approved_for_signal_engine"])
        self.assertEqual(result["assessment_status"], "not_applicable")

    def test_pipeline_resumes_synthesis_without_repeating_completed_episode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index_path = root / "clip_index.json"
            source_sha = "a" * 64
            manifest_path = root / "clip_manifest.json"
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01",
                "source_video_sha256": source_sha,
                "market_type": "binary_options_live",
                "otc_allowed": False,
            }), encoding="utf-8")
            index_path.write_text(json.dumps({
                "market_type": "binary_options_live",
                "otc_allowed": False,
                "source_video_sha256": source_sha,
                "clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}],
            }), encoding="utf-8")
            episode = {
                "strategy_episode_id": "episode-01",
                "source_video_sha256": source_sha,
                "claims": [],
            }
            episodes = {
                "analysis_coverage_complete": True,
                "episode_count": 1,
                "episodes": [episode],
            }
            with (
                patch.dict("os.environ", {"TRADING_AI_TEACHER_PROVIDER": "gemini"}),
                patch("scripts.analyze_strategy_clips._translate_clip_manifests", return_value={"translated_clip_count": 1}),
                patch("gemini_strategy_teacher.analyze_clip_index", return_value={"failed": 0, "hypotheses_saved": 1}),
                patch("teacher_learning_pipeline.load_dossiers", return_value=[{}]),
                patch("teacher_learning_pipeline.build_strategy_episodes", return_value=episodes),
                patch("teacher_learning_pipeline.extract_strategy_video_clips", return_value={"status": "completed", "episodes": [], "clip_count": 0}),
                patch("teacher_learning_pipeline.synthesize_episode", return_value={
                    "strategy_episode_id": "episode-01",
                    "human_verified": False,
                    "needs_human_review": True,
                    "approved_for_signal_engine": False,
                }) as synthesize,
            ):
                first = run_teacher_learning(
                    index_path, root / "learning", market_type="binary_options_live",
                    request_gate_db_path=root / "request-gate.sqlite3",
                )
                (root / "learning" / "strategy_episode_syntheses" / "episode-01_synthesis.json").unlink()
                second = run_teacher_learning(
                    index_path, root / "learning", market_type="binary_options_live",
                    request_gate_db_path=root / "request-gate.sqlite3",
                )
            self.assertEqual(first["synthesis_count"], 1)
            self.assertEqual(second["synthesis_count"], 1)
            self.assertFalse(first["approved_for_signal_engine"])
            self.assertEqual(first["assessment_status"], "awaiting_independent_held_out_cases")
            synthesize.assert_called_once()

    def test_changed_episode_fingerprint_does_not_reuse_stale_synthesis_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index_path = root / "clip_index.json"
            source_sha = "b" * 64
            manifest_path = root / "clip_manifest.json"
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01", "source_video_sha256": source_sha,
                "market_type": "binary_options_live", "otc_allowed": False,
            }), encoding="utf-8")
            index_path.write_text(json.dumps({
                "market_type": "binary_options_live", "otc_allowed": False,
                "source_video_sha256": source_sha,
                "clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}],
            }), encoding="utf-8")
            first_episode = {
                "strategy_episode_id": "episode-01", "source_video_sha256": source_sha,
                "claims": [{"claim_id": "claim-1", "statement": "first"}],
            }
            changed_episode = {
                "strategy_episode_id": "episode-01", "source_video_sha256": source_sha,
                "claims": [{"claim_id": "claim-1", "statement": "changed"}],
            }
            episodes = iter((
                {"analysis_coverage_complete": True, "episode_count": 1, "episodes": [first_episode]},
                {"analysis_coverage_complete": True, "episode_count": 1, "episodes": [changed_episode]},
            ))
            with (
                patch.dict("os.environ", {"TRADING_AI_TEACHER_PROVIDER": "gemini"}),
                patch("scripts.analyze_strategy_clips._translate_clip_manifests", return_value={}),
                patch("gemini_strategy_teacher.analyze_clip_index", return_value={"failed": 0}),
                patch("teacher_learning_pipeline.load_dossiers", return_value=[{}]),
                patch("teacher_learning_pipeline.build_strategy_episodes", side_effect=lambda *a, **k: next(episodes)),
                patch("teacher_learning_pipeline.extract_strategy_video_clips", return_value={"status": "completed", "episodes": [], "clip_count": 0}),
                patch("teacher_learning_pipeline.synthesize_episode", side_effect=lambda episode, **kwargs: {
                    "strategy_episode_id": "episode-01",
                    "human_verified": False, "needs_human_review": True,
                    "approved_for_signal_engine": False,
                }) as synthesize,
            ):
                run_teacher_learning(index_path, root / "learning", market_type="binary_options_live")
                run_teacher_learning(index_path, root / "learning", market_type="binary_options_live")
            self.assertEqual(synthesize.call_count, 2)

    def test_episode_synthesis_pauses_when_clip_analysis_is_waiting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_sha = "c" * 64
            manifest_path = root / "clip_manifest.json"
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01", "source_video_sha256": source_sha,
                "market_type": "binary_options_live", "otc_allowed": False,
            }), encoding="utf-8")
            index_path = root / "clip_index.json"
            index_path.write_text(json.dumps({
                "market_type": "binary_options_live", "otc_allowed": False,
                "source_video_sha256": source_sha,
                "clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}],
            }), encoding="utf-8")
            with (
                patch.dict("os.environ", {"TRADING_AI_TEACHER_PROVIDER": "gemini"}),
                patch("scripts.analyze_strategy_clips._translate_clip_manifests", return_value={}),
                patch("gemini_strategy_teacher.analyze_clip_index", return_value={
                    "failed": 0, "waiting": 1,
                }),
                patch("teacher_learning_pipeline.synthesize_episode") as synthesize,
            ):
                with self.assertRaisesRegex(RuntimeError, "stale dossier files cannot be reused"):
                    run_teacher_learning(index_path, root / "learning", market_type="binary_options_live")
            synthesize.assert_not_called()

    def test_unknown_market_type_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "explicit Live Binary Options"):
            run_teacher_learning(
                "missing-clip-index.json",
                "unused-output",
                market_type="unknown",
            )


    def test_local_provider_runs_clip_analysis_and_episode_synthesis_without_gemini(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_sha = "d" * 64
            manifest_path = root / "clip_manifest.json"
            manifest_path.write_text(json.dumps({
                "clip_id": "clip-01",
                "source_video_sha256": source_sha,
                "market_type": "binary_options_live",
                "otc_allowed": False,
            }), encoding="utf-8")
            index_path = root / "clip_index.json"
            index_path.write_text(json.dumps({
                "market_type": "binary_options_live",
                "otc_allowed": False,
                "source_video_sha256": source_sha,
                "clips": [{"clip_id": "clip-01", "manifest": str(manifest_path)}],
            }), encoding="utf-8")
            episode = {
                "strategy_episode_id": "episode-local-01",
                "source_video_sha256": source_sha,
                "claims": [{
                    "claim_id": "claim-01",
                    "statement": "Wait for a confirmed retest.",
                    "evidence": [],
                }],
            }
            episodes = {
                "analysis_coverage_complete": True,
                "episode_count": 1,
                "episodes": [episode],
            }
            analysis = {
                "provider": "local_llama_cpp_experimental",
                "failed": 0,
                "waiting": 0,
                "hypotheses_saved": 1,
                "already_analyzed": 0,
                "approved_for_signal_engine": False,
            }
            synthesis = {
                "strategy_episode_id": "episode-local-01",
                "human_verified": False,
                "needs_human_review": True,
                "approved_for_signal_engine": False,
            }
            with (
                patch.dict("os.environ", {
                    "TRADING_AI_TEACHER_PROVIDER": "local_llama_cpp",
                    "TRADING_AI_LOCAL_VLM_MODEL": "local-smolvlm",
                }),
                patch("scripts.analyze_strategy_clips._translate_clip_manifests", return_value={
                    "translated_clip_count": 0,
                    "translated_segment_count": 0,
                    "uncertain_segment_count": 0,
                    "original_transcript_preserved": True,
                }),
                patch("local_vlm_strategy_teacher.analyze_clip_index_local", return_value=analysis) as analyze_local,
                patch("local_vlm_strategy_teacher.synthesize_episode_local", return_value=synthesis) as synthesize_local,
                patch("gemini_strategy_teacher.analyze_clip_index") as analyze_gemini,
                patch("teacher_learning_pipeline.synthesize_episode") as synthesize_gemini,
                patch("teacher_learning_pipeline.load_dossiers", return_value=[{}]),
                patch("teacher_learning_pipeline.build_strategy_episodes", return_value=episodes),
                patch("teacher_learning_pipeline.extract_strategy_video_clips", return_value={
                    "status": "completed", "episodes": [], "clip_count": 0,
                }),
                patch("teacher_learning_pipeline.persist_provisional_strategy_episodes", return_value={
                    "saved_count": 1, "updated_count": 0,
                }),
            ):
                result = run_teacher_learning(
                    index_path,
                    root / "learning",
                    market_type="binary_options_live",
                    request_gate_db_path=root / "request-gate.sqlite3",
                )

            self.assertEqual(result["analysis_provider"], "local_llama_cpp")
            self.assertEqual(result["analysis"]["hypotheses_saved"], 1)
            self.assertEqual(result["synthesis_count"], 1)
            self.assertEqual(result["understanding_status"], "hypothesis_only")
            self.assertFalse(result["human_verified"])
            self.assertTrue(result["needs_human_review"])
            self.assertFalse(result["approved_for_signal_engine"])
            analyze_local.assert_called_once()
            synthesize_local.assert_called_once()
            analyze_gemini.assert_not_called()
            synthesize_gemini.assert_not_called()
            saved = json.loads(
                (root / "learning" / "strategy_episode_syntheses" / "episode-local-01_synthesis.json")
                .read_text(encoding="utf-8")
            )
            self.assertFalse(saved["human_verified"])
            self.assertFalse(saved["approved_for_signal_engine"])


if __name__ == "__main__":
    unittest.main()
