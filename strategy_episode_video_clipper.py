"""Extract short, strategy-specific MP4 evidence clips from synthesized episodes."""
from __future__ import annotations

import hashlib
import math
import re
import subprocess
from pathlib import Path
from typing import Any


def _number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{label} must be a finite number") from error
    if not math.isfinite(result):
        raise ValueError(f"{label} must be a finite number")
    return result


def _source_spans(episode: dict[str, Any]) -> list[tuple[float, float]]:
    spans = []
    for claim in episode.get("claims", []):
        if not isinstance(claim, dict):
            continue
        for evidence in claim.get("evidence", []):
            if not isinstance(evidence, dict):
                continue
            start = evidence.get("source_start_seconds")
            end = evidence.get("source_end_seconds")
            try:
                start_value = _number(start, "source_start_seconds")
                end_value = _number(end, "source_end_seconds")
            except ValueError:
                continue
            if start_value >= 0 and end_value > start_value:
                spans.append((start_value, end_value))
    return sorted(set(spans))


def _merge_spans(spans: list[tuple[float, float]], gap_seconds: float) -> list[tuple[float, float]]:
    merged: list[list[float]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1] + gap_seconds:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def extract_strategy_video_clips(
    episodes: dict[str, Any],
    clip_index: dict[str, Any],
    output_dir: str | Path,
    *,
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
    context_seconds: float = 2.0,
) -> dict[str, Any]:
    """Cut short MP4s around each episode's timestamped teacher evidence.

    The broad review windows remain intact. These additional clips are the
    focused strategy moments and retain original video/audio with source times.
    """
    source_value = clip_index.get("source_video")
    if not isinstance(source_value, str) or not source_value.strip():
        raise ValueError("clip_index is missing source_video")
    source = Path(source_value).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if clip_index.get("market_type") != "binary_options_live" or clip_index.get("otc_allowed") is not False:
        raise ValueError("Strategy video clips require Live Binary Options with OTC disabled")
    context = _number(context_seconds, "context_seconds")
    if context < 0 or context > 15:
        raise ValueError("context_seconds must be between 0 and 15")

    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(source)],
        check=True, capture_output=True, text=True,
    )
    duration = _number(probe.stdout.strip().splitlines()[0], "source video duration")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    source_hash = digest.hexdigest()
    if clip_index.get("source_video_sha256") != source_hash:
        raise ValueError("Source video SHA-256 does not match clip_index")

    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    extracted = []
    skipped = []
    for episode in episodes.get("episodes", []):
        if not isinstance(episode, dict):
            skipped.append({"reason": "invalid_episode"})
            continue
        episode_id = str(episode.get("strategy_episode_id") or "")
        if not episode_id:
            skipped.append({"reason": "missing_episode_id"})
            continue
        spans = _source_spans(episode)
        if not spans:
            skipped.append({"episode_id": episode_id, "reason": "missing_timestamped_video_evidence"})
            continue
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", episode_id)[:60]
        episode_dir = destination / safe_id
        episode_dir.mkdir(parents=True, exist_ok=True)
        clips = []
        for index, (raw_start, raw_end) in enumerate(_merge_spans(spans, 3.0), 1):
            start = max(0.0, raw_start - context)
            end = min(duration, raw_end + context)
            if end <= start:
                continue
            output = episode_dir / f"strategy_moment_{index:02d}.mp4"
            command = [
                ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}",
                "-i", str(source), "-t", f"{end - start:.3f}",
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-c:a", "aac", "-movflags", "+faststart", str(output),
            ]
            subprocess.run(command, check=True, capture_output=True, text=True)
            if not output.is_file() or output.stat().st_size <= 0:
                raise RuntimeError(f"FFmpeg did not create a valid strategy clip: {output}")
            clips.append({
                "path": str(output),
                "source_start_seconds": round(start, 3),
                "source_end_seconds": round(end, 3),
                "duration_seconds": round(end - start, 3),
                "evidence_start_seconds": round(raw_start, 3),
                "evidence_end_seconds": round(raw_end, 3),
                "contains_original_audio": True,
            })
        if not clips:
            skipped.append({"episode_id": episode_id, "reason": "no_valid_strategy_clip_windows"})
            continue
        episode["strategy_video_clips"] = clips
        extracted.append({"episode_id": episode_id, "clips": clips})

    return {
        "status": "completed",
        "source_video_sha256": source_hash,
        "episode_count": len(extracted),
        "clip_count": sum(len(item["clips"]) for item in extracted),
        "episodes": extracted,
        "skipped": skipped,
    }
