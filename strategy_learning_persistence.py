"""Persist synthesized teacher strategies as durable, unapproved learning records.

This is a knowledge-library write, not a signal-engine approval. Every record
keeps source transcript excerpts, source timestamps, chart-frame references,
and explicit human-review gates.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable


def _valid_span(start: Any, end: Any) -> bool:
    return (
        isinstance(start, (int, float)) and not isinstance(start, bool)
        and isinstance(end, (int, float)) and not isinstance(end, bool)
        and math.isfinite(start) and math.isfinite(end) and end > start >= 0
    )


def _load_manifest(item: dict[str, Any], index_path: Path) -> dict[str, Any] | None:
    value = item.get("manifest")
    if not isinstance(value, str):
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (index_path.parent / path).resolve()
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return manifest if isinstance(manifest, dict) else None


def persist_provisional_strategy_episodes(
    episodes: dict[str, Any],
    syntheses: list[dict[str, Any]],
    clip_index: dict[str, Any],
    clip_index_path: str | Path,
    *,
    saver: Callable[[dict[str, Any]], int] | None = None,
) -> dict[str, Any]:
    """Save complete, evidence-linked episode hypotheses to strategy_records.

    Records are always pending/unverified. Missing lesson IDs, source transcript
    excerpts, or valid source spans are reported as skipped rather than guessed.
    """
    if saver is None:
        from lesson_database import save_strategy_record
        saver = save_strategy_record

    index_path = Path(clip_index_path).expanduser().resolve()
    clips = clip_index.get("clips")
    if not isinstance(clips, list):
        raise ValueError("clip_index must contain a clips list.")
    manifests = {}
    for item in clips:
        if not isinstance(item, dict):
            continue
        clip_id = item.get("clip_id")
        manifest = _load_manifest(item, index_path)
        if isinstance(clip_id, str) and manifest:
            manifests[clip_id] = manifest

    synthesis_by_id = {
        str(item.get("strategy_episode_id")): item
        for item in syntheses
        if isinstance(item, dict) and item.get("strategy_episode_id")
    }
    saved = []
    skipped = []

    for episode in episodes.get("episodes", []):
        if not isinstance(episode, dict):
            skipped.append({"reason": "invalid_episode"})
            continue
        episode_id = str(episode.get("strategy_episode_id") or "")
        synthesis = synthesis_by_id.get(episode_id)
        if not synthesis:
            skipped.append({"episode_id": episode_id, "reason": "missing_synthesis"})
            continue

        raw_lesson_id = episode.get("lesson_id")
        try:
            lesson_id = int(raw_lesson_id)
        except (TypeError, ValueError, OverflowError):
            lesson_id = 0
        if lesson_id <= 0:
            skipped.append({"episode_id": episode_id, "reason": "invalid_source_lesson_id"})
            continue

        occurrences = []
        seen = set()
        for claim in episode.get("claims", []):
            if not isinstance(claim, dict):
                continue
            for evidence in claim.get("evidence", []):
                if not isinstance(evidence, dict):
                    continue
                clip_id = evidence.get("clip_id")
                manifest = manifests.get(str(clip_id))
                if not manifest or manifest.get("market_type") != "binary_options_live" or manifest.get("otc_allowed") is not False:
                    continue
                start = evidence.get("source_start_seconds")
                end = evidence.get("source_end_seconds")
                if not _valid_span(start, end):
                    continue
                key = (str(clip_id), float(start), float(end))
                if key in seen:
                    continue
                seen.add(key)

                transcript_parts = []
                for segment in manifest.get("transcript_segments", []):
                    if not isinstance(segment, dict):
                        continue
                    seg_start = segment.get("source_start", segment.get("start"))
                    seg_end = segment.get("source_end", segment.get("end"))
                    if not _valid_span(seg_start, seg_end):
                        continue
                    if seg_end > start and seg_start < end:
                        original = segment.get("text")
                        if isinstance(original, str) and original.strip():
                            transcript_parts.append(original.strip())
                excerpt = " ".join(transcript_parts).strip()
                if not excerpt:
                    continue

                clip_start = evidence.get("clip_start_seconds")
                clip_end = evidence.get("clip_end_seconds")
                related_frames = []
                for frame in manifest.get("chart_frames", []):
                    if not isinstance(frame, dict) or not isinstance(frame.get("path"), str):
                        continue
                    frame_time = frame.get("clip_timestamp")
                    if (
                        isinstance(frame_time, (int, float))
                        and not isinstance(frame_time, bool)
                        and math.isfinite(frame_time)
                        and (
                            not isinstance(clip_start, (int, float))
                            or not isinstance(clip_end, (int, float))
                            or clip_start <= frame_time <= clip_end
                        )
                    ):
                        related_frames.append({
                            "path": frame["path"],
                            "timestamp": frame.get("source_timestamp", start + frame_time),
                            "clip_timestamp": frame_time,
                        })
                occurrences.append({
                    "start": float(start),
                    "end": float(end),
                    "transcript_context": excerpt,
                    "clip_id": str(clip_id),
                    "related_frames": related_frames,
                })

        if not occurrences:
            skipped.append({"episode_id": episode_id, "reason": "no_timestamped_original_transcript_evidence"})
            continue

        source_excerpt = " ".join(dict.fromkeys(
            item["transcript_context"] for item in occurrences
        ))
        source_evidence = {
            "evidence_type": "machine_generated_teacher_episode",
            "start": min(item["start"] for item in occurrences),
            "end": max(item["end"] for item in occurrences),
            "source_excerpt": source_excerpt,
            "occurrences": occurrences,
            "related_frames": [
                frame for item in occurrences for frame in item["related_frames"]
            ],
            "source_video_sha256": episode.get("source_video_sha256"),
            "strategy_episode_id": episode_id,
            "evidence_checked": False,
        }
        name = str(synthesis.get("strategy_name") or "Unlabelled teacher strategy").strip()
        record = {
            "source_lesson_id": lesson_id,
            "source_rule_id": None,
            "source_rule_text": f"{name} [episode {episode_id}]",
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "source_evidence": source_evidence,
            "strategy_episode_id": episode_id,
            "strategy_episode": episode,
            "strategy_synthesis": synthesis,
            "human_verified": False,
            "needs_human_review": True,
            "understanding_status": "hypothesis_only",
            "approved_for_signal_engine": False,
            "assessment_status": "awaiting_independent_held_out_cases",
        }
        record_id = saver(record)
        saved.append({"episode_id": episode_id, "strategy_record_id": record_id})

    return {
        "saved_count": len(saved),
        "saved": saved,
        "skipped_count": len(skipped),
        "skipped": skipped,
        "all_saved_records_unapproved": True,
    }
