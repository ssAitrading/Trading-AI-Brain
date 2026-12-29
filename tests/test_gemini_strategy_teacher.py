import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from gemini_strategy_teacher import (
    ANALYSIS_PIPELINE_VERSION, DEFAULT_MODEL, DOSSIER_PROMPT,
    _clip_context,
    _validate_model_dossier,
    analyze_clip_index,
    analyze_strategy_clip,
)
from strategy_understanding_contract import StrategyUnderstandingError
from learning_checkpoints import (
    claim_checkpoint, complete_checkpoint, ensure_checkpoint, fail_checkpoint, get_checkpoint,
)


def valid_response():
    return {
        "strategy_id": "teacher-candle-rejection",
        "strategy_name": "Candle rejection at a level",
        "market_type": "binary_options_live",
        "signal_scope": "binary_options_live",
        "claims": [{
            "dimension": "chart_setup",
            "kind": "teacher_stated",
            "statement": "Wait for a rejection candle at the marked level.",
            "confidence": 0.91,
            "evidence": [{
                "clip_id": "clip_01",
                "clip_start_seconds": 10.0,
                "clip_end_seconds": 14.0,
                "source_start_seconds": 130.0,
                "source_end_seconds": 134.0,
                "evidence_description": "Teacher explains the marked level and shows the rejection candle.",
            }],
        }],
        "clip_completeness": "complete",
        "continuation_hints": [],
        "unresolved_questions": [],
    }


class FakeFiles:
    def __init__(self):
        self.deleted = []
        self.uploaded = SimpleNamespace(name="files/clip-1", state="ACTIVE")

    def upload(self, file):
        self.upload_path = file
        return self.uploaded

    def get(self, name):
        return self.uploaded

    def delete(self, name):
        self.deleted.append(name)


class FakeModels:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=json.dumps(self.response))


class FakeClient:
    def __init__(self, response):
        self.files = FakeFiles()
        self.models = FakeModels(response)


class GeminiStrategyTeacherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.video = self.root / "clip.mp4"
        self.video.write_bytes(b"synthetic mp4")
        self.manifest = self.root / "clip_manifest.json"
        self.manifest.write_text(json.dumps({
            "clip_id": "clip_01",
            "lesson_id": "lesson-1",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "duration_seconds": 60.0,
            "market_type": "binary_options_live",
            "otc_allowed": False,
            "source_video_sha256": "a" * 64,
            "transcript_segments": [{"start": 10, "end": 14, "text": "rejection candle"}],
            "chart_frames": [],
            "strategy_episode_id": "teacher-marked-episode-1",
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_clip_context_requires_explicit_live_binary_options_and_otc_disabled(self):
        base = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
            "otc_allowed": False,
            "source_video_sha256": "a" * 64,
        }
        self.assertEqual(_clip_context(base)["market_type"], "binary_options_live")
        self.assertFalse(_clip_context(base)["otc_allowed"])
        for field in ("market_type", "otc_allowed", "source_video_sha256"):
            invalid = dict(base)
            invalid.pop(field)
            with self.subTest(field=field), self.assertRaises(StrategyUnderstandingError):
                _clip_context(invalid)
        invalid = dict(base, market_type="forex")
        with self.assertRaises(StrategyUnderstandingError):
            _clip_context(invalid)
        invalid = dict(base, otc_allowed=True)
        with self.assertRaises(StrategyUnderstandingError):
            _clip_context(invalid)

    def test_clip_context_rejects_boolean_timestamps_and_invalid_fingerprint(self):
        base = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
            "otc_allowed": False,
            "source_video_sha256": "a" * 64,
        }
        invalid = dict(base, source_start_seconds=True)
        with self.assertRaises(StrategyUnderstandingError):
            _clip_context(invalid)
        invalid = dict(base, source_video_sha256="not-a-sha256")
        with self.assertRaises(StrategyUnderstandingError):
            _clip_context(invalid)

    def test_missing_claim_provenance_is_downgraded_to_model_hypothesis(self):
        response = valid_response()
        del response["claims"][0]["kind"]
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }
        dossier = _validate_model_dossier(response, context)
        self.assertEqual(dossier["claims"][0]["kind"], "model_hypothesis")
        self.assertEqual(len(dossier["provenance_normalization_warnings"]), 1)
        self.assertEqual(
            dossier["contract_validation"]["teacher_supported_dimensions"], []
        )
        self.assertFalse(dossier["contract_validation"]["analysis_complete"])
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_claim_without_timestamped_evidence_is_excluded_not_fatal(self):
        response = valid_response()
        response["claims"].append({
            "dimension": "entry_trigger_and_timing",
            "kind": "teacher_stated",
            "statement": "Unsupported claim without evidence.",
            "confidence": 0.8,
            "evidence": [],
        })
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }

        dossier = _validate_model_dossier(response, context)

        self.assertEqual(len(dossier["claims"]), 1)
        self.assertEqual(len(dossier["rejected_claims"]), 1)
        self.assertEqual(
            dossier["rejected_claims"][0]["reason"],
            "claim has no timestamped clip evidence",
        )
        self.assertTrue(dossier["needs_human_review"])
        self.assertFalse(dossier["human_verified"])
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_model_claims_are_saved_as_unapproved_hypothesis(self):
        client = FakeClient(valid_response())
        output = self.root / "dossier.json"
        with patch("google.genai.types.GenerateContentConfig") as config:
            dossier = analyze_strategy_clip(
                self.video, self.manifest, output,
                client=client, model="gemini-3.8-flash",
                request_gate_db_path=self.root / "request-gate.sqlite3",
            )
        self.assertTrue(output.is_file())
        self.assertEqual(dossier["understanding_status"], "evidence_grounded_hypothesis")
        self.assertEqual(dossier["clip_id"], "clip_01")
        self.assertEqual(dossier["lesson_id"], "lesson-1")
        self.assertEqual(dossier["strategy_episode_id"], "teacher-marked-episode-1")
        self.assertTrue(dossier["needs_human_review"])
        self.assertFalse(dossier["human_verified"])
        self.assertFalse(dossier["approved_for_signal_engine"])
        self.assertEqual(client.files.deleted, ["files/clip-1"])
        self.assertEqual(client.models.calls[0]["model"], "gemini-3.8-flash")
        config.assert_called_once()

    def test_teacher_analysis_falls_back_after_retryable_primary_model_failure(self):
        client = FakeClient(valid_response())
        output = self.root / "fallback-dossier.json"
        attempted_models = []

        def call_with_model_fallback(operation, *, model, **kwargs):
            attempted_models.append(model)
            if model == "gemini-3.8-flash":
                raise RuntimeError("503 UNAVAILABLE: model is experiencing high demand")
            return operation()

        with (
            patch.dict("os.environ", {"GEMINI_FALLBACK_MODELS": "gemini-3.5-flash-lite"}),
            patch("google.genai.types.GenerateContentConfig"),
            patch("gemini_strategy_teacher.call_gemini", side_effect=call_with_model_fallback),
        ):
            dossier = analyze_strategy_clip(
                self.video, self.manifest, output,
                client=client, model="gemini-3.8-flash",
            )

        self.assertEqual(attempted_models, ["gemini-3.8-flash", "gemini-3.5-flash-lite"])
        self.assertEqual(dossier["model"], "gemini-3.5-flash-lite")
        self.assertFalse(dossier["approved_for_signal_engine"])
        self.assertEqual(client.models.calls[0]["model"], "gemini-3.5-flash-lite")

    def test_teacher_model_candidates_are_unique_and_configurable(self):
        from gemini_strategy_teacher import _teacher_model_candidates
        with patch.dict("os.environ", {
            "GEMINI_FALLBACK_MODELS": "gemini-3.5-flash-lite, gemini-3.1-flash-lite,gemini-3.5-flash-lite"
        }):
            self.assertEqual(
                _teacher_model_candidates("gemini-3.8-flash"),
                ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
            )

    def test_recovers_source_seconds_misreported_as_clip_relative_seconds(self):
        response = valid_response()
        evidence = response["claims"][0]["evidence"][0]
        evidence.update({
            "clip_start_seconds": 130.0,
            "clip_end_seconds": 134.0,
            "source_start_seconds": 130.0,
            "source_end_seconds": 134.0,
        })
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }
        dossier = _validate_model_dossier(response, context)
        recovered = dossier["claims"][0]["evidence"][0]
        self.assertEqual(recovered["clip_start_seconds"], 10.0)
        self.assertEqual(recovered["clip_end_seconds"], 14.0)
        self.assertEqual(recovered["source_start_seconds"], 130.0)
        self.assertEqual(recovered["source_end_seconds"], 134.0)
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_recovers_reversed_clip_and_source_timestamp_fields(self):
        response = valid_response()
        evidence = response["claims"][0]["evidence"][0]
        evidence.update({
            "clip_start_seconds": 130.0,
            "clip_end_seconds": 134.0,
            "source_start_seconds": 10.0,
            "source_end_seconds": 14.0,
        })
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }
        dossier = _validate_model_dossier(response, context)
        recovered = dossier["claims"][0]["evidence"][0]
        self.assertEqual(recovered["clip_start_seconds"], 10.0)
        self.assertEqual(recovered["clip_end_seconds"], 14.0)
        self.assertEqual(recovered["source_start_seconds"], 130.0)
        self.assertEqual(recovered["source_end_seconds"], 134.0)
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_recovers_bad_clip_offsets_from_source_interval_inside_manifest_window(self):
        response = valid_response()
        evidence = response["claims"][0]["evidence"][0]
        evidence.update({
            "clip_start_seconds": 211.0,
            "clip_end_seconds": 216.0,
            "source_start_seconds": 2247.0,
            "source_end_seconds": 2252.0,
        })
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 2236.0,
            "source_end_seconds": 2416.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }
        dossier = _validate_model_dossier(response, context)
        recovered = dossier["claims"][0]["evidence"][0]
        self.assertEqual(recovered["clip_start_seconds"], 11.0)
        self.assertEqual(recovered["clip_end_seconds"], 16.0)
        self.assertEqual(recovered["source_start_seconds"], 2247.0)
        self.assertEqual(recovered["source_end_seconds"], 2252.0)
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_does_not_guess_when_timestamp_coordinate_system_is_ambiguous(self):
        response = valid_response()
        evidence = response["claims"][0]["evidence"][0]
        evidence.update({
            "clip_start_seconds": 130.0,
            "clip_end_seconds": 134.0,
            "source_start_seconds": 129.0,
            "source_end_seconds": 134.0,
        })
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
        }
        with self.assertRaises(StrategyUnderstandingError):
            _validate_model_dossier(response, context)

    def test_rejects_source_timestamps_that_do_not_align(self):
        response = valid_response()
        response["claims"][0]["evidence"][0]["source_start_seconds"] = 2.0
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
        }
        with self.assertRaises(StrategyUnderstandingError):
            _validate_model_dossier(response, context)

    def test_rejects_forex_or_otc_scope_for_binary_options_teacher_learning(self):
        response = valid_response()
        response["market_type"] = "forex"
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 120.0,
            "source_end_seconds": 180.0,
            "market_type": "binary_options_live",
        }
        with self.assertRaises(StrategyUnderstandingError):
            _validate_model_dossier(response, context)

    def test_dossier_checkpoint_restores_missing_file_and_invalidates_changed_video(self):
        video = self.root / "indexed_clip.mp4"
        video.write_bytes(b"original video bytes")
        manifest = self.root / "indexed_manifest.json"
        manifest.write_text(json.dumps({
            "clip_id": "indexed-clip",
            "source_video_sha256": "c" * 64,
            "market_type": "binary_options_live",
            "otc_allowed": False,
        }), encoding="utf-8")
        index = self.root / "clip_index.json"
        index.write_text(json.dumps({
            "clips": [{
                "clip_id": "indexed-clip",
                "manifest": str(manifest),
                "video": str(video),
            }]
        }), encoding="utf-8")
        output = self.root / "dossiers"
        fake_dossier = {
            "clip_id": "indexed-clip",
            "approved_for_signal_engine": False,
            "human_verified": False,
        }
        with patch("gemini_strategy_teacher.analyze_strategy_clip", return_value=fake_dossier) as analyze:
            first = analyze_clip_index(index, output, model="gemini-3.8-flash")
            target = output / "indexed-clip_dossier.json"
            target.unlink()
            second = analyze_clip_index(index, output, model="gemini-3.8-flash")
            video.write_bytes(b"changed video bytes")
            third = analyze_clip_index(index, output, model="gemini-3.8-flash")

        self.assertEqual(first["hypotheses_saved"], 1)
        self.assertEqual(second["already_analyzed"], 1)
        self.assertTrue(target.is_file())
        self.assertEqual(third["hypotheses_saved"], 1)
        self.assertEqual(analyze.call_count, 2)

    def test_missing_key_fails_before_upload(self):
        client = FakeClient(valid_response())
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                analyze_strategy_clip(self.video, self.manifest, self.root / "out.json", client=None)
        self.assertFalse(hasattr(client.files, "upload_path"))


    def test_prompt_update_reuses_completed_dossier_after_strict_revalidation(self):
        manifest_data = json.loads(self.manifest.read_text(encoding="utf-8"))
        index = self.root / "clip_index.json"
        index.write_text(json.dumps({
            "clips": [{
                "clip_id": "clip_01",
                "manifest": str(self.manifest),
                "video": str(self.video),
            }]
        }), encoding="utf-8")
        old_fingerprint = hashlib.sha256(b"previous dossier prompt").hexdigest()
        source_key = manifest_data["source_video_sha256"]
        checkpoint_db = self.root / "processing_jobs.sqlite3"
        dossier = _validate_model_dossier(
            valid_response(), _clip_context(manifest_data),
        )
        dossier.update({
            "model": "gemini-3.5-flash-lite",
            "clip_manifest_path": str(self.manifest.resolve()),
            "clip_video_sha256": manifest_data.get("clip_video_sha256"),
            "analysis_status": "hypothesis_saved_needs_human_review",
        })
        ensure_checkpoint(
            source_key, "strategy_clip_analysis", "clip_01",
            old_fingerprint, db_path=checkpoint_db,
        )
        claim_checkpoint(
            source_key, "strategy_clip_analysis", "clip_01",
            db_path=checkpoint_db,
        )
        complete_checkpoint(
            source_key, "strategy_clip_analysis", "clip_01",
            dossier, db_path=checkpoint_db,
        )

        with (
            patch.dict("os.environ", {"GEMINI_FALLBACK_MODELS": "gemini-3.5-flash-lite"}),
            patch("gemini_strategy_teacher.analyze_strategy_clip") as analyze,
        ):
            summary = analyze_clip_index(
                index, self.root / "dossiers", model="gemini-3.8-flash",
                preserve_completed_if_artifacts_verified=True,
            )

        analyze.assert_not_called()
        self.assertEqual(summary["already_analyzed"], 1)
        self.assertEqual(summary["failed"], 0)
        checkpoint = get_checkpoint(
            source_key, "strategy_clip_analysis", "clip_01",
            db_path=checkpoint_db,
        )
        self.assertEqual(checkpoint["status"], "completed")
        self.assertNotEqual(checkpoint["input_sha256"], old_fingerprint)
        self.assertEqual(
            checkpoint["output"]["_learning_input_sha256"],
            checkpoint["input_sha256"],
        )


    def test_pipeline_version_change_retries_old_terminal_failure(self):
        video = self.root / "retry_clip.mp4"
        video.write_bytes(b"retry video bytes")
        manifest = self.root / "retry_manifest.json"
        manifest_data = {
            "clip_id": "retry-clip",
            "source_start_seconds": 2236.0,
            "source_end_seconds": 2416.0,
            "market_type": "binary_options_live",
            "otc_allowed": False,
            "source_video_sha256": "d" * 64,
        }
        manifest.write_text(json.dumps(manifest_data), encoding="utf-8")
        index = self.root / "retry_index.json"
        index.write_text(json.dumps({"clips": [{
            "clip_id": "retry-clip",
            "manifest": str(manifest),
            "video": str(video),
        }]}), encoding="utf-8")
        db = self.root / "processing_jobs.sqlite3"

        # Recreate the exact pre-versioning fingerprint stored by older runs.
        video_hash = hashlib.sha256(video.read_bytes()).hexdigest()
        old_fingerprint = hashlib.sha256(json.dumps({
            "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "video_sha256": video_hash,
            "model": DEFAULT_MODEL,
            "prompt_sha256": hashlib.sha256(DOSSIER_PROMPT.encode("utf-8")).hexdigest(),
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        ensure_checkpoint(
            manifest_data["source_video_sha256"], "strategy_clip_analysis",
            "retry-clip", old_fingerprint, db_path=db,
        )
        claim_checkpoint(
            manifest_data["source_video_sha256"], "strategy_clip_analysis",
            "retry-clip", db_path=db,
        )
        fail_checkpoint(
            manifest_data["source_video_sha256"], "strategy_clip_analysis",
            "retry-clip", "old terminal timestamp validation failure",
            db_path=db, retryable=False,
        )

        saved = {
            "clip_id": "retry-clip",
            "approved_for_signal_engine": False,
            "human_verified": False,
        }
        with patch("gemini_strategy_teacher.analyze_strategy_clip", return_value=saved) as analyze:
            summary = analyze_clip_index(index, self.root / "retry_dossiers")

        analyze.assert_called_once()
        self.assertEqual(summary["hypotheses_saved"], 1)
        self.assertEqual(summary["failed"], 0)
        checkpoint = get_checkpoint(
            manifest_data["source_video_sha256"], "strategy_clip_analysis",
            "retry-clip", db_path=db,
        )
        self.assertEqual(checkpoint["status"], "completed")
        self.assertEqual(checkpoint["attempts"], 1)
        self.assertEqual(ANALYSIS_PIPELINE_VERSION, 6)


    def test_rejects_out_of_clip_claim_but_preserves_independently_valid_claims(self):
        response = valid_response()
        response["claims"][0]["evidence"][0].update({
            "clip_start_seconds": 10.0,
            "clip_end_seconds": 14.0,
            "source_start_seconds": 2246.0,
            "source_end_seconds": 2250.0,
        })
        bad_claim = json.loads(json.dumps(response["claims"][0]))
        bad_claim["statement"] = "Unsupported claim from outside the uploaded clip."
        bad_claim["evidence"][0].update({
            "clip_start_seconds": 212.0,
            "clip_end_seconds": 215.0,
            "source_start_seconds": 2448.0,
            "source_end_seconds": 2451.0,
        })
        response["claims"].append(bad_claim)
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 2236.0,
            "source_end_seconds": 2416.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }

        dossier = _validate_model_dossier(response, context)

        self.assertEqual(len(dossier["claims"]), 1)
        self.assertEqual(len(dossier["rejected_claims"]), 1)
        self.assertIn("outside this clip", dossier["rejected_claims"][0]["reason"])
        self.assertTrue(dossier["needs_human_review"])
        self.assertFalse(dossier["human_verified"])
        self.assertFalse(dossier["approved_for_signal_engine"])
        self.assertTrue(any("excluded" in q for q in dossier["unresolved_questions"]))

    def test_rejects_dossier_when_every_claim_is_outside_clip(self):
        response = valid_response()
        evidence = response["claims"][0]["evidence"][0]
        evidence.update({
            "clip_start_seconds": 212.0,
            "clip_end_seconds": 215.0,
            "source_start_seconds": 2448.0,
            "source_end_seconds": 2451.0,
        })
        context = {
            "clip_id": "clip_01",
            "source_start_seconds": 2236.0,
            "source_end_seconds": 2416.0,
            "market_type": "binary_options_live",
            "lesson_id": "lesson-1",
            "source_video_sha256": "a" * 64,
        }

        with self.assertRaisesRegex(StrategyUnderstandingError, "All 1 model claim"):
            _validate_model_dossier(response, context)

if __name__ == "__main__":
    unittest.main()
