import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

import cv2
import numpy as np
from unittest.mock import MagicMock, patch

from local_vlm_strategy_teacher import (
    DEFAULT_LOCAL_VLM_MODEL,
    _chat_completion,
    _encode_frame_for_vlm,
    _parse_json_object,
    _selected_frames,
    analyze_strategy_clip_local,
)


class LocalVLMTeacherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.video = self.root / "clip.mp4"
        self.video.write_bytes(b"test video")
        self.frames = []
        for index in range(4):
            path = self.root / f"frame_{index}.jpg"
            ok, encoded = cv2.imencode(".jpg", np.full((720, 1280, 3), index * 30, dtype=np.uint8))
            self.assertTrue(ok)
            path.write_bytes(encoded.tobytes())
            self.frames.append({
                "path": str(path),
                "clip_timestamp": index * 10,
                "source_timestamp": 120 + index * 10,
            })
        self.manifest = self.root / "clip_manifest.json"
        self.manifest.write_text(json.dumps({
            "clip_id": "clip_01",
            "source_start_seconds": 120,
            "source_end_seconds": 180,
            "market_type": "binary_options_live",
            "otc_allowed": False,
            "source_video_sha256": "a" * 64,
            "transcript_segments": [{
                "start": 10, "end": 12, "clip_start": 10, "clip_end": 12,
                "text": "price rejects support",
                "english_translation": "price rejects support",
                "translation_status": "machine_translated_unverified",
            }],
            "chart_frames": self.frames,
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_frame_sampling_is_deterministic_and_spans_clip(self):
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        selected = _selected_frames(manifest, self.manifest, 2)
        self.assertEqual([item["timestamp"] for item in selected], [0, 30])

    def test_single_frame_smoke_sampling_uses_temporal_midpoint(self):
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        selected = _selected_frames(manifest, self.manifest, 1)
        self.assertEqual([item["timestamp"] for item in selected], [20])

    def test_frame_encoding_downscales_and_jpeg_compresses(self):
        encoded = _encode_frame_for_vlm(Path(self.frames[0]["path"]))
        image = cv2.imdecode(np.frombuffer(encoded, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(image.shape[:2], (216, 384))
        self.assertLess(len(encoded), Path(self.frames[0]["path"]).stat().st_size)

    def test_relative_frame_paths_resolve_from_lesson_output_root(self):
        lesson_root = self.root / "lesson_output" / "job"
        manifest_dir = lesson_root / "strategy_clips" / "strategy_clip_0001"
        frames_dir = lesson_root / "frames"
        manifest_dir.mkdir(parents=True)
        frames_dir.mkdir(parents=True)
        frame = frames_dir / "frame_0.jpg"
        frame.write_bytes(b"fake jpeg bytes")
        manifest_path = manifest_dir / "clip_manifest.json"
        manifest = {"chart_frames": [{
            "path": "lesson_output/job/frames/frame_0.jpg",
            "clip_timestamp": 0,
        }]}
        selected = _selected_frames(manifest, manifest_path, 2)
        self.assertEqual(selected[0]["path"], frame.resolve())

    def test_http_400_surfaces_server_error_body_instead_of_claiming_server_unavailable(self):
        error = urllib.error.HTTPError(
            "http://127.0.0.1:8080/v1/chat/completions",
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"error":{"message":"unsupported image payload"}}'),
        )
        with patch("local_vlm_strategy_teacher.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(
                RuntimeError,
                r"rejected the chat-completions request \(HTTP 400\).*unsupported image payload",
            ):
                _chat_completion(
                    [{"role": "user", "content": "test"}],
                    base_url="http://127.0.0.1:8080/v1",
                    timeout=5,
                    max_tokens=32,
                )

    def test_inference_timeout_reports_server_stall_without_retrying(self):
        with patch("local_vlm_strategy_teacher.urllib.request.urlopen", side_effect=TimeoutError("timed out")) as request:
            with self.assertRaisesRegex(RuntimeError, r"inference timed out after 5s.*do not immediately retry"):
                _chat_completion(
                    [{"role": "user", "content": "test"}],
                    base_url="http://127.0.0.1:8080/v1",
                    timeout=5,
                    max_tokens=32,
                )
        self.assertEqual(request.call_count, 1)


    def test_chat_completion_defaults_to_the_actual_llama_model_id(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": '{"status":"ok"}'},
            }]
        }).encode("utf-8")
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("local_vlm_strategy_teacher.urllib.request.urlopen", return_value=response) as request,
        ):
            result = _chat_completion(
                [{"role": "user", "content": "test"}],
                base_url="http://127.0.0.1:8080/v1",
                timeout=5,
                max_tokens=32,
            )
        body = json.loads(request.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["model"], DEFAULT_LOCAL_VLM_MODEL)
        self.assertEqual(result, '{"status":"ok"}')

    def test_truncated_model_output_fails_fast_without_retry(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{
                "finish_reason": "length",
                "message": {"content": '{"status":"partial"'},
            }]
        }).encode("utf-8")
        with patch("local_vlm_strategy_teacher.urllib.request.urlopen", return_value=response) as request:
            with self.assertRaisesRegex(RuntimeError, "output was truncated at max_tokens=32"):
                _chat_completion(
                    [{"role": "user", "content": "test"}],
                    base_url="http://127.0.0.1:8080/v1",
                    timeout=5,
                    max_tokens=32,
                )
        self.assertEqual(request.call_count, 1)

    def test_parser_accepts_json_and_rejects_non_object(self):
        self.assertEqual(_parse_json_object('{"ok": true}'), {"ok": True})
        with self.assertRaises(ValueError):
            _parse_json_object("[1, 2]")

    def test_local_dossier_is_validated_and_never_approved(self):
        response = {
            "strategy_id": "local-chart-observation",
            "strategy_name": "Provisional chart observation",
            # The model must not control immutable dataset scope metadata.
            "market_type": "forex",
            "signal_scope": "unrestricted",
            "claims": [{
                "dimension": "chart_setup",
                "kind": "visual_observation",
                "statement": "A candle appears to reject the marked support area.",
                "confidence": 0.5,
                "evidence": [{
                    "clip_id": "clip_01",
                    "clip_start_seconds": 10,
                    "clip_end_seconds": 12,
                    "source_start_seconds": 130,
                    "source_end_seconds": 132,
                    "evidence_description": "Visible chart frame at clip second 10.",
                }],
            }],
            "clip_completeness": "unclear",
            "continuation_hints": [],
            "unresolved_questions": ["Does the teacher confirm this setup in the original audio?"],
        }
        output = self.root / "dossier.json"
        with patch(
            "local_vlm_strategy_teacher._chat_completion",
            return_value=json.dumps(response),
        ) as request:
            dossier = analyze_strategy_clip_local(
                self.video, self.manifest, output, max_frames=2,
            )
        self.assertEqual(request.call_count, 1)
        self.assertTrue(output.is_file())
        self.assertEqual(dossier["market_type"], "binary_options_live")
        self.assertEqual(dossier["signal_scope"], "binary_options_live")
        self.assertEqual(dossier["analysis_provider"], "local_llama_cpp_experimental")
        self.assertFalse(dossier["source_audio_reviewed_by_model"])
        self.assertFalse(dossier["human_verified"])
        self.assertTrue(dossier["needs_human_review"])
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_template_output_gets_one_corrective_retry_and_clip_identity_is_bound(self):
        response = {
            "strategy_id": "local-observation",
            "strategy_name": "Possible support rejection",
            "market_type": "binary_options_live",
            "signal_scope": "binary_options_live",
            "claims": [{
                "dimension": "chart_setup",
                "kind": "visual_observation",
                "statement": "The visible candle appears to reject the marked support area.",
                "confidence": 0.4,
                "evidence": [{
                    "clip_id": "model-guessed-clip",
                    "clip_start_seconds": 10,
                    "clip_end_seconds": 12,
                    "source_start_seconds": 130,
                    "source_end_seconds": 132,
                    "evidence_description": "Visible chart frame at clip second 10.",
                }],
            }],
            "clip_completeness": "unclear",
            "continuation_hints": [],
            "unresolved_questions": [],
        }
        template = {
            "strategy_id": "short-stable-id",
            "strategy_name": "provisional name",
            "market_type": "binary_options_live",
            "signal_scope": "binary_options_live",
            "claims": [{
                "dimension": "one allowed dimension",
                "kind": "teacher_stated | visual_observation | model_hypothesis",
                "statement": "one precise, cautious claim",
                "confidence": 0.0,
                "evidence": [{
                    "clip_id": "exact clip id",
                    "clip_start_seconds": 0,
                    "clip_end_seconds": 1,
                    "source_start_seconds": 120,
                    "source_end_seconds": 121,
                    "evidence_description": "specific visible screenshot or ASR segment",
                }],
            }],
            "clip_completeness": "unclear",
            "continuation_hints": [],
            "unresolved_questions": [],
        }
        output = self.root / "retried.json"
        with patch(
            "local_vlm_strategy_teacher._chat_completion",
            side_effect=[json.dumps(template), json.dumps(response)],
        ) as request:
            dossier = analyze_strategy_clip_local(
                self.video, self.manifest, output, max_frames=2,
            )
        self.assertEqual(request.call_count, 2)
        self.assertEqual(dossier["claims"][0]["evidence"][0]["clip_id"], "clip_01")
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_repeated_template_output_fails_closed_without_saving(self):
        template = {
            "strategy_id": "short-stable-id",
            "strategy_name": "provisional name",
            "market_type": "binary_options_live",
            "signal_scope": "binary_options_live",
            "claims": [],
            "clip_completeness": "unclear",
            "continuation_hints": [],
            "unresolved_questions": [],
        }
        output = self.root / "must_not_exist.json"
        with patch(
            "local_vlm_strategy_teacher._chat_completion",
            return_value=json.dumps(template),
        ) as request:
            with self.assertRaisesRegex(ValueError, "schema placeholders"):
                analyze_strategy_clip_local(
                    self.video, self.manifest, output, max_frames=2,
                )
        self.assertEqual(request.call_count, 2)
        self.assertFalse(output.exists())

    def test_malformed_json_gets_one_bounded_repair_attempt(self):
        response = {
            "strategy_id": "local-observation",
            "strategy_name": "Possible support rejection",
            "market_type": "binary_options_live",
            "signal_scope": "binary_options_live",
            "claims": [{
                "dimension": "chart_setup",
                "kind": "visual_observation",
                "statement": "A candle appears to reject the marked support area.",
                "confidence": 0.4,
                "evidence": [{
                    "clip_id": "clip_01",
                    "clip_start_seconds": 10,
                    "clip_end_seconds": 12,
                    "source_start_seconds": 130,
                    "source_end_seconds": 132,
                    "evidence_description": "Visible chart frame at clip second 10.",
                }],
            }],
            "clip_completeness": "unclear",
            "continuation_hints": [],
            "unresolved_questions": ["Does the teacher confirm this setup in the original audio?"],
        }
        output = self.root / "repaired.json"
        with patch(
            "local_vlm_strategy_teacher._chat_completion",
            side_effect=['{"claims": ["truncated', json.dumps(response)],
        ) as request:
            dossier = analyze_strategy_clip_local(
                self.video, self.manifest, output, max_frames=2, max_tokens=1024,
            )
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[1].kwargs["max_tokens"], 2048)
        self.assertTrue(output.is_file())
        self.assertFalse(dossier["human_verified"])
        self.assertFalse(dossier["approved_for_signal_engine"])

    def test_missing_frames_fail_closed(self):
        manifest = json.loads(self.manifest.read_text(encoding="utf-8"))
        manifest["chart_frames"] = []
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "no timestamped chart frames"):
            analyze_strategy_clip_local(
                self.video, self.manifest, self.root / "out.json",
            )


if __name__ == "__main__":
    unittest.main()
