"""Durable end-to-end teacher strategy learning over extracted clip evidence.

Local llama.cpp is the default analysis provider; Gemini is opt-in only.
All provider outputs remain unverified hypotheses, never signal-engine rules.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from gemini_request_gate import gemini_retry_delay_seconds, is_retryable_gemini_error
from learning_checkpoints import (
    claim_checkpoint, complete_checkpoint, ensure_checkpoint, fail_checkpoint,
)
from gemini_strategy_episode_synthesizer import SYNTHESIS_PROMPT, synthesize_episode
from strategy_episode_builder import build_strategy_episodes, load_dossiers
from strategy_learning_persistence import persist_provisional_strategy_episodes
from strategy_episode_video_clipper import extract_strategy_video_clips
from video_processor import FFMPEG_EXE


def _atomic_json(path: Path, value: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return str(path)


def _source_key(clip_index: dict[str, Any], index_path: Path) -> str:
    for clip in clip_index.get("clips", []):
        manifest_value = clip.get("manifest") if isinstance(clip, dict) else None
        if not isinstance(manifest_value, str):
            continue
        manifest_path = Path(manifest_value)
        if not manifest_path.is_absolute():
            manifest_path = (index_path.parent / manifest_path).resolve()
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        digest = manifest.get("source_video_sha256")
        if isinstance(digest, str) and len(digest) == 64:
            return digest
    return hashlib.sha256(index_path.read_bytes()).hexdigest()


def _validate_binary_options_clip_package(clip_index: dict[str, Any], index_path: Path) -> None:
    if clip_index.get("market_type") != "binary_options_live":
        raise ValueError("Clip package market_type must be binary_options_live.")
    if clip_index.get("otc_allowed") is not False:
        raise ValueError("Clip package must explicitly disable OTC.")
    expected_source = clip_index.get("source_video_sha256")
    if not isinstance(expected_source, str) or len(expected_source) != 64:
        raise ValueError("Clip package is missing its source-video SHA-256.")
    for item in clip_index["clips"]:
        if not isinstance(item, dict) or not isinstance(item.get("manifest"), str):
            raise ValueError("Clip package contains an invalid manifest reference.")
        manifest_path = Path(item["manifest"]).expanduser()
        if not manifest_path.is_absolute():
            manifest_path = (index_path.parent / manifest_path).resolve()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("market_type") != "binary_options_live"
            or manifest.get("otc_allowed") is not False
            or manifest.get("source_video_sha256") != expected_source
        ):
            raise ValueError(
                f"Clip manifest {manifest_path} does not match Live Binary Options-only source scope."
            )


def run_teacher_learning(
    clip_index_path: str | Path,
    output_dir: str | Path,
    *,
    market_type: str,
    analysis_model: str | None = None,
    translation_model: str | None = None,
    request_gate_db_path: str | Path = "processing_jobs.sqlite3",
    clip_artifacts_verified: bool = False,
) -> dict[str, Any]:
    """Translate, analyze, group, and synthesize all clips with durable item checkpoints."""
    if market_type == "forex":
        return {
            "status": "quarantined_non_binary_options_source",
            "reason": "Only Live Binary Options lessons may enter strategy learning.",
            "approved_for_signal_engine": False,
            "assessment_status": "not_applicable",
        }
    if market_type != "binary_options_live":
        raise ValueError("Teacher learning requires an explicit Live Binary Options or Live Forex source.")

    from scripts.analyze_strategy_clips import _translate_clip_manifests

    index_path = Path(clip_index_path).expanduser().resolve()
    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    clip_index = json.loads(index_path.read_text(encoding="utf-8"))
    if not isinstance(clip_index, dict) or not isinstance(clip_index.get("clips"), list):
        raise ValueError("Strategy clip index is invalid.")
    _validate_binary_options_clip_package(clip_index, index_path)

    source_key = _source_key(clip_index, index_path)
    # Translation is now local faster-whisper. Never pass the legacy
    # GEMINI_TRANSLATION_MODEL value as a Whisper model name.
    translation_summary = _translate_clip_manifests(
        index_path, clip_index,
        model=os.getenv("TRADING_AI_WHISPER_MODEL"),
    )

    dossier_dir = destination / "strategy_dossiers"
    provider = os.getenv("TRADING_AI_TEACHER_PROVIDER", "local_llama_cpp").strip().lower()
    if provider == "local_llama_cpp":
        from local_vlm_strategy_teacher import (
            DEFAULT_LOCAL_VLM_MODEL,
            analyze_clip_index_local,
            synthesize_episode_local,
        )
        analysis_summary = analyze_clip_index_local(
            index_path, dossier_dir,
            base_url=os.getenv("TRADING_AI_LOCAL_VLM_URL"),
        )
        synthesis_callable = synthesize_episode_local
        selected_synthesis_model = os.getenv(
            "TRADING_AI_LOCAL_VLM_MODEL", DEFAULT_LOCAL_VLM_MODEL
        )
    elif provider == "gemini":
        from gemini_strategy_teacher import analyze_clip_index
        analysis_summary = analyze_clip_index(
            index_path, dossier_dir, model=analysis_model,
            preserve_completed_if_artifacts_verified=clip_artifacts_verified,
        )
        synthesis_callable = None
        selected_synthesis_model = analysis_model or os.environ.get(
            "GEMINI_MODEL", "gemini-3.8-flash"
        )
    else:
        raise ValueError(
            "TRADING_AI_TEACHER_PROVIDER must be 'gemini' or 'local_llama_cpp'."
        )
    if analysis_summary.get("failed", 0):
        raise RuntimeError(
            f"Strategy analysis is incomplete: {analysis_summary['failed']} clip(s) failed. "
            "Completed clip checkpoints are preserved for resume."
        )
    if analysis_summary.get("waiting", 0):
        raise RuntimeError(
            f"Strategy analysis has {analysis_summary['waiting']} clip(s) waiting for a retry "
            "or active worker. Episode synthesis is paused so stale dossier files cannot be reused."
        )

    allowed_clip_ids = {
        str(item.get("clip_id")) for item in clip_index["clips"]
        if isinstance(item, dict) and item.get("clip_id")
    }
    episodes = build_strategy_episodes(
        load_dossiers(dossier_dir, allowed_clip_ids), clip_index=clip_index,
    )
    strategy_video_clip_summary = extract_strategy_video_clips(
        episodes, clip_index, destination / "strategy_video_clips",
        ffmpeg=FFMPEG_EXE,
    )
    if strategy_video_clip_summary.get("skipped"):
        raise RuntimeError(
            "Some learned strategy episodes could not be cut into focused MP4 evidence clips: "
            + json.dumps(strategy_video_clip_summary["skipped"], ensure_ascii=False)
        )
    episode_path = Path(_atomic_json(destination / "strategy_episodes.json", episodes))
    if episodes.get("analysis_coverage_complete") is not True:
        raise RuntimeError(
            "Strategy episode coverage is incomplete; no strategy synthesis is marked complete."
        )
    if not episodes.get("episode_count"):
        raise RuntimeError("No evidence-linked strategy episodes were found; learning cannot be marked complete.")

    synthesis_dir = destination / "strategy_episode_syntheses"
    synthesis_dir.mkdir(parents=True, exist_ok=True)
    synthesis_results = []
    checkpoint_db = index_path.parent / "processing_jobs.sqlite3"
    for episode in episodes.get("episodes", []):
        episode_id = str(episode.get("strategy_episode_id", "unknown"))
        target = synthesis_dir / f"{episode_id}_synthesis.json"
        fingerprint = hashlib.sha256(json.dumps(
            {
                "episode": episode,
                "model": selected_synthesis_model,
                "prompt_sha256": hashlib.sha256(SYNTHESIS_PROMPT.encode("utf-8")).hexdigest(),
            },
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        checkpoint = ensure_checkpoint(
            source_key, "strategy_episode_synthesis", episode_id, fingerprint,
            db_path=checkpoint_db,
        )

        if checkpoint["status"] == "completed":
            saved = checkpoint.get("output")
            if not isinstance(saved, dict) or saved.get("strategy_episode_id") != episode_id:
                raise RuntimeError(
                    f"Completed synthesis checkpoint for {episode_id} has invalid saved output."
                )
            saved = dict(saved)
            saved["_learning_input_sha256"] = fingerprint
            _atomic_json(target, saved)
            synthesis_results.append({"episode_id": episode_id, "status": "already_synthesized"})
            continue

        claim = claim_checkpoint(
            source_key, "strategy_episode_synthesis", episode_id,
            db_path=checkpoint_db, lease_seconds=900, max_attempts=5,
        )
        if claim is None:
            terminal = checkpoint["status"] == "failed" and not checkpoint.get("retryable", 0)
            synthesis_results.append({
                "episode_id": episode_id,
                "status": "terminal_failure" if terminal else "waiting_for_retry_or_active_worker",
                "error": checkpoint.get("error") if terminal else None,
            })
            continue

        # Recover if the synthesis file was atomically saved immediately before
        # a process interruption prevented the checkpoint completion write.
        if target.is_file():
            try:
                existing = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, ValueError, json.JSONDecodeError):
                existing = None
            if (
                isinstance(existing, dict)
                and existing.get("_learning_input_sha256") == fingerprint
                and existing.get("strategy_episode_id") == episode_id
                and existing.get("approved_for_signal_engine") is False
            ):
                complete_checkpoint(
                    source_key, "strategy_episode_synthesis", episode_id, existing,
                    db_path=checkpoint_db,
                )
                synthesis_results.append({"episode_id": episode_id, "status": "recovered_synthesis"})
                continue

        try:
            if provider == "local_llama_cpp":
                result = synthesis_callable(
                    episode,
                    base_url=os.getenv("TRADING_AI_LOCAL_VLM_URL"),
                )
            else:
                result = synthesize_episode(
                    episode, model=selected_synthesis_model,
                    request_gate_db_path=request_gate_db_path,
                )
            result["_learning_input_sha256"] = fingerprint
            _atomic_json(target, result)
            complete_checkpoint(
                source_key, "strategy_episode_synthesis", episode_id, result,
                db_path=checkpoint_db,
            )
            synthesis_results.append({"episode_id": episode_id, "status": "hypothesis_saved"})
        except Exception as error:
            retryable = provider == "local_llama_cpp" or is_retryable_gemini_error(error)
            fail_checkpoint(
                source_key, "strategy_episode_synthesis", episode_id, error,
                db_path=checkpoint_db, retryable=retryable,
                retry_after_seconds=gemini_retry_delay_seconds(error),
            )
            raise

    terminal_syntheses = sum(
        item["status"] == "terminal_failure" for item in synthesis_results
    )
    waiting_syntheses = sum(
        item["status"] == "waiting_for_retry_or_active_worker" for item in synthesis_results
    )
    if terminal_syntheses:
        raise RuntimeError(
            f"{terminal_syntheses} strategy episode synthesis item(s) exhausted their retry limit "
            "and need review before the workflow can continue."
        )
    if waiting_syntheses:
        raise RuntimeError(
            f"{waiting_syntheses} strategy episode synthesis item(s) are waiting for a durable retry "
            "or active worker."
        )

    synthesis_paths = sorted(str(path) for path in synthesis_dir.glob("*_synthesis.json"))
    dossier_paths = sorted(str(path) for path in dossier_dir.glob("*_dossier.json"))
    synthesis_documents = [
        json.loads(Path(path).read_text(encoding="utf-8"))
        for path in synthesis_paths
    ]
    persistence_summary = persist_provisional_strategy_episodes(
        episodes, synthesis_documents, clip_index, index_path,
    )
    summary = {
        "status": "evidence_grounded_hypotheses_saved_needs_human_review",
        "source_market_type": market_type,
        "analysis_provider": provider,
        "translation": translation_summary,
        "analysis": analysis_summary,
        "episode_count": episodes.get("episode_count", 0),
        "synthesis_count": len(synthesis_paths),
        "strategy_persistence": persistence_summary,
        "strategy_video_clips": strategy_video_clip_summary,
        "episode_path": str(episode_path),
        "artifact_paths": [
            str(episode_path), *dossier_paths, *synthesis_paths,
            *[
                clip["path"]
                for item in strategy_video_clip_summary.get("episodes", [])
                for clip in item.get("clips", [])
                if isinstance(clip, dict) and isinstance(clip.get("path"), str)
            ],
        ],
        "human_verified": False,
        "needs_human_review": True,
        "understanding_status": "hypothesis_only",
        "approved_for_signal_engine": False,
        "assessment_status": "awaiting_independent_held_out_cases",
    }
    summary["summary_path"] = _atomic_json(destination / "learning_summary.json", summary)
    summary["artifact_paths"].append(summary["summary_path"])
    return summary
