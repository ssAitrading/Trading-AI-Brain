#!/usr/bin/env python3
"""Translate clip transcripts and analyze timestamped teacher clips."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from gemini_strategy_teacher import analyze_clip_index
from strategy_episode_builder import build_strategy_episodes, load_dossiers


def _atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def _translate_clip_manifests(index_path: Path, clip_index: dict, model=None) -> dict:
    """Add model- and transcript-bound English sidecar fields to clip manifests."""
    from bilingual_transcription import translate_audio_segments, transcript_sha256

    selected_model = model or os.getenv("TRADING_AI_WHISPER_MODEL", "small")
    translated_clips = 0
    translated_segments = 0
    uncertain_segments = 0

    for package in clip_index.get("clips", []):
        if not isinstance(package, dict) or not isinstance(package.get("manifest"), str):
            raise ValueError("Clip index contains a package without a manifest path.")
        manifest_path = Path(package["manifest"]).expanduser()
        if not manifest_path.is_absolute():
            manifest_path = (index_path.parent / manifest_path).resolve()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        segments = manifest.get("transcript_segments")
        if not isinstance(segments, list):
            raise ValueError(f"Clip manifest has no transcript segment list: {manifest_path}")
        if not segments:
            continue

        # Hash only the original transcript fields. Existing English sidecars
        # must not make a changed source transcript look unchanged.
        original_segments = [
            {
                key: value for key, value in segment.items()
                if key not in {
                    "english_translation", "translation_status",
                    "translation_uncertain_terms",
                }
            }
            for segment in segments
            if isinstance(segment, dict)
        ]
        source_transcript_hash = transcript_sha256(original_segments)
        sidecar_fingerprint = transcript_sha256([
            {
                "english_translation": segment.get("english_translation"),
                "translation_status": segment.get("translation_status"),
                "translation_uncertain_terms": segment.get("translation_uncertain_terms"),
            }
            for segment in segments if isinstance(segment, dict)
        ])
        translation_meta = manifest.get("transcript_translation", {})
        source_translation_current = (
            len(original_segments) == len(segments)
            and all(isinstance(segment.get("english_translation"), str)
                    and segment["english_translation"].strip() for segment in segments)
            and isinstance(translation_meta, dict)
            and translation_meta.get("source_transcript_sha256") == source_transcript_hash
            and translation_meta.get("original_transcript_preserved") is True
        )
        if source_translation_current and not translation_meta.get("translation_output_sha256"):
            # Backfill the integrity digest for manifests produced by the
            # earlier checkpoint version; do not retransmit already translated
            # segments or spend the user's limited free-tier quota.
            translation_meta["translation_output_sha256"] = sidecar_fingerprint
            manifest["transcript_translation"] = translation_meta
            _atomic_json(manifest_path, manifest)
            continue
        already_current = (
            source_translation_current
            and translation_meta.get("translation_output_sha256") == sidecar_fingerprint
        )
        if already_current:
            continue

        audio_value = package.get("audio") or manifest.get("source_audio_clip")
        if not isinstance(audio_value, str) or not audio_value.strip():
            raise ValueError(f"Clip package has no source audio path: {manifest_path}")
        audio_path = Path(audio_value).expanduser()
        if not audio_path.is_absolute():
            audio_path = (manifest_path.parent / audio_path).resolve()
        if not audio_path.is_file():
            raise FileNotFoundError(f"Clip audio is missing: {audio_path}")

        result = translate_audio_segments(
            str(audio_path), segments, model_size=selected_model,
            language=os.getenv("TRADING_AI_WHISPER_LANGUAGE", "ur"),
        )
        manifest["transcript_segments"] = result["segments"]
        translated_sidecar_fingerprint = transcript_sha256([
            {
                "english_translation": segment.get("english_translation"),
                "translation_status": segment.get("translation_status"),
                "translation_uncertain_terms": segment.get("translation_uncertain_terms"),
            }
            for segment in result["segments"]
        ])
        manifest["transcript_translation"] = {
            "schema_version": result["schema_version"],
            "source_transcript_sha256": source_transcript_hash,
            "translation_output_sha256": translated_sidecar_fingerprint,
            "translation_model": result["translation_model"],
            "translation_provider": "local_faster_whisper",
            "target_language": "en",
            "original_transcript_preserved": True,
            "status": "complete",
        }
        _atomic_json(manifest_path, manifest)
        translated_clips += 1
        translated_segments += len(result["segments"])
        uncertain_segments += sum(
            segment["translation_status"] == "uncertain"
            for segment in result["segments"]
        )

    return {
        "translated_clip_count": translated_clips,
        "translated_segment_count": translated_segments,
        "uncertain_segment_count": uncertain_segments,
        "original_transcript_preserved": True,
        "translation_model": selected_model,
    }


def _strategy_completeness_summary(episode_items: list[dict]) -> dict:
    """Explain incomplete episodes without promoting hypotheses or hiding evidence gaps."""
    missing_teacher_dimension_counts = {}
    episode_diagnostics = []
    for episode in episode_items:
        if not isinstance(episode, dict):
            raise ValueError("Strategy episode diagnostics must contain objects.")
        missing_teacher = episode.get("dimensions_missing_teacher_support", [])
        claims = episode.get("claims", [])
        conflicts = episode.get("conflicts", [])
        if not isinstance(missing_teacher, list) or not isinstance(claims, list) or not isinstance(conflicts, list):
            raise ValueError("Strategy episode diagnostics contain malformed collections.")
        for dimension in missing_teacher:
            if not isinstance(dimension, str) or not dimension.strip():
                raise ValueError("Missing teacher-support dimensions must be non-empty strings.")
            missing_teacher_dimension_counts[dimension] = (
                missing_teacher_dimension_counts.get(dimension, 0) + 1
            )
        claim_kind_counts = {}
        for claim in claims:
            if not isinstance(claim, dict):
                raise ValueError("Episode claims must be objects.")
            kind = claim.get("kind") or "missing"
            if not isinstance(kind, str):
                kind = "invalid"
            claim_kind_counts[kind] = claim_kind_counts.get(kind, 0) + 1
        episode_diagnostics.append({
            "strategy_episode_id": episode.get("strategy_episode_id"),
            "clip_ids": episode.get("clip_ids", []),
            "linked_clip_count": episode.get("linked_clip_count", 0),
            "link_status": episode.get("link_status"),
            "claim_count": len(claims),
            "claim_kind_counts": claim_kind_counts,
            "dimensions_with_evidence": episode.get("dimensions_with_evidence", []),
            "dimensions_missing_evidence": episode.get("dimensions_missing_evidence", []),
            "teacher_supported_dimensions": episode.get("teacher_supported_dimensions", []),
            "dimensions_missing_teacher_support": missing_teacher,
            "conflict_count": len(conflicts),
            "needs_human_review": episode.get("needs_human_review", True),
            "human_verified": episode.get("human_verified", False),
        })
    complete_count = sum(
        item.get("analysis_complete") is True for item in episode_items
    )
    return {
        "episode_count": len(episode_items),
        "teacher_backed_complete_episode_count": complete_count,
        "incomplete_episode_count": len(episode_items) - complete_count,
        "missing_teacher_support_frequency": dict(sorted(missing_teacher_dimension_counts.items())),
        "episode_diagnostics": episode_diagnostics,
        "all_episodes_complete": bool(episode_items) and complete_count == len(episode_items),
        "approved_for_signal_engine": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_index")
    parser.add_argument("--output-dir")
    parser.add_argument("--model", default=None)
    parser.add_argument("--force-reanalyse", action="store_true", help="Run fresh Gemini analysis in a separate checkpoint namespace; keep a backup of existing dossiers.")
    parser.add_argument(
        "--original-language-only",
        action="store_true",
        help="Skip local faster-whisper Urdu/Hindi-to-English audio translation.",
    )
    parser.add_argument("--translation-model", default=None, help="Local faster-whisper model size, e.g. small or medium.")
    args = parser.parse_args()
    index_path = Path(args.clip_index).expanduser().resolve()
    output = Path(args.output_dir).expanduser().resolve() if args.output_dir else index_path.parent / "strategy_dossiers"
    with index_path.open("r", encoding="utf-8") as stream:
        clip_index = json.load(stream)
    if not isinstance(clip_index, dict) or not isinstance(clip_index.get("clips"), list):
        raise ValueError("Clip index is invalid.")

    translation_summary = {"status": "skipped", "reason": "original-language-only"} if args.original_language_only else _translate_clip_manifests(
        index_path, clip_index, model=args.translation_model
    )
    summary = analyze_clip_index(
        index_path, output, model=args.model,
        preserve_completed_if_artifacts_verified=not args.force_reanalyse,
        force_reanalyse=args.force_reanalyse,
    )
    allowed_clip_ids = {
        str(item.get("clip_id")) for item in clip_index.get("clips", [])
        if item.get("clip_id")
    }
    episodes = build_strategy_episodes(
        load_dossiers(output, allowed_clip_ids), clip_index=clip_index,
    )
    episode_path = output / "strategy_episodes.json"
    temp = episode_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(episodes, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(episode_path)
    summary["bilingual_translation"] = translation_summary
    episode_items = episodes.get("episodes", [])
    summary["strategy_completeness"] = _strategy_completeness_summary(episode_items)
    summary["episode_build"] = {
        "episode_count": episodes["episode_count"],
        "analyzed_clip_count": episodes["analyzed_clip_count"],
        "expected_clip_count": episodes["expected_clip_count"],
        "missing_clip_ids": episodes["missing_clip_ids"],
        "analysis_coverage_complete": episodes["analysis_coverage_complete"],
        "output": str(episode_path),
        "approved_for_signal_engine": False,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
