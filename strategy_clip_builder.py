"""Build synchronized, timestamped strategy-teaching clips from source lessons.

This module creates evidence packages; it does not claim to understand or approve a
strategy. Window proposals are broad review windows, not semantic strategy labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field} must be a finite number")
    if not math.isfinite(result):
        raise ValueError(f"{field} must be a finite number")
    return result


def _segment_bounds(segment: dict) -> tuple[float, float] | None:
    try:
        start = _number(segment["start"], "segment.start")
        end = _number(segment["end"], "segment.end")
    except (KeyError, ValueError):
        return None
    if start < 0 or end <= start:
        return None
    return start, end


def propose_teaching_windows(
    transcript_segments: list[dict],
    duration_seconds: float,
    max_window_seconds: float = 180.0,
    max_silence_seconds: float = 12.0,
    overlap_seconds: float = 8.0,
) -> list[dict]:
    """Propose broad speech-continuity windows over the whole lesson.

    These are deliberately labelled review windows, not detected strategies.
    All source speech is covered; long stretches are split with overlap so
    explanations crossing a boundary are not silently truncated.
    """
    duration = _number(duration_seconds, "duration_seconds")
    maximum = _number(max_window_seconds, "max_window_seconds")
    silence = _number(max_silence_seconds, "max_silence_seconds")
    overlap = _number(overlap_seconds, "overlap_seconds")
    if duration <= 0 or maximum <= 0 or silence < 0 or overlap < 0 or overlap >= maximum:
        raise ValueError("Invalid teaching-window settings.")

    bounds = []
    for segment in transcript_segments:
        if not isinstance(segment, dict):
            continue
        item = _segment_bounds(segment)
        if item and item[0] < duration:
            bounds.append((max(0.0, item[0]), min(duration, item[1])))
    bounds.sort()
    if not bounds:
        return []

    speech_ranges = []
    start, end = bounds[0]
    for next_start, next_end in bounds[1:]:
        if next_start - end <= silence:
            end = max(end, next_end)
        else:
            speech_ranges.append((start, end))
            start, end = next_start, next_end
    speech_ranges.append((start, end))

    windows = []
    for range_start, range_end in speech_ranges:
        cursor = range_start
        while cursor < range_end:
            window_end = min(range_end, cursor + maximum)
            if window_end <= cursor:
                break
            windows.append({
                "window_id": f"review_window_{len(windows) + 1:04d}",
                "start": round(cursor, 3),
                "end": round(window_end, 3),
                "kind": "speech_continuity_review_window",
                "status": "needs_semantic_review",
                "is_strategy_label": False,
            })
            if window_end >= range_end:
                break
            cursor = max(cursor + 0.001, window_end - overlap)
    return windows


def _load_json(path: str | Path):
    with Path(path).open("r", encoding="utf-8") as stream:
        return json.load(stream)


def _atomic_json(path: Path, value: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _run(command: list[str]):
    subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def build_strategy_clips(
    video_path: str | Path,
    windows: list[dict],
    transcript_segments: list[dict],
    output_dir: str | Path,
    frames: list[dict] | None = None,
    market_type: str = "binary_options_live",
    lesson_id: str | None = None,
    ffmpeg: str = "ffmpeg",
) -> dict:
    """Create MP4 + WAV + timestamped transcript/frame links per source interval."""
    source = Path(video_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if market_type not in {"binary_options_live", "forex"}:
        raise ValueError("Only live Binary Options or live Forex lesson sources are allowed; OTC is disabled.")
    if not windows:
        raise ValueError("At least one explicit or proposed review window is required.")

    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    source_hash = _sha256(source)
    packages = []

    for index, window in enumerate(windows, 1):
        if not isinstance(window, dict):
            raise ValueError("Each window must be an object.")
        start = _number(window.get("start"), "window.start")
        end = _number(window.get("end"), "window.end")
        if start < 0 or end <= start:
            raise ValueError("Each window must have start >= 0 and end > start.")
        clip_id = str(window.get("clip_id") or f"strategy_clip_{index:04d}")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", clip_id):
            raise ValueError(f"Unsafe clip_id: {clip_id!r}")
        clip_dir = output / clip_id
        clip_dir.mkdir(parents=True, exist_ok=True)
        video_out = clip_dir / "source_clip.mp4"
        audio_out = clip_dir / "source_audio.wav"

        # Seeking after input preserves the exact source-relative interval.
        _run([
            ffmpeg, "-y", "-v", "error", "-i", str(source),
            "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
            "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "18", "-c:a", "aac",
            "-movflags", "+faststart", str(video_out),
        ])
        _run([
            ffmpeg, "-y", "-v", "error", "-i", str(source),
            "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
            "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(audio_out),
        ])

        selected_transcript = []
        for segment in transcript_segments:
            if not isinstance(segment, dict):
                continue
            bounds = _segment_bounds(segment)
            if not bounds:
                continue
            seg_start, seg_end = bounds
            if seg_end <= start or seg_start >= end:
                continue
            item = dict(segment)
            item["source_start"] = seg_start
            item["source_end"] = seg_end
            item["clip_start"] = round(max(0.0, seg_start - start), 3)
            item["clip_end"] = round(min(end, seg_end) - start, 3)
            selected_transcript.append(item)

        selected_frames = []
        for frame in frames or []:
            if not isinstance(frame, dict):
                continue
            raw_ts = frame.get("timestamp", frame.get("time_seconds"))
            try:
                ts = _number(raw_ts, "frame.timestamp")
            except ValueError:
                continue
            if start <= ts <= end:
                item = dict(frame)
                item["source_timestamp"] = ts
                item["clip_timestamp"] = round(ts - start, 3)
                selected_frames.append(item)

        manifest = {
            "schema_version": 1,
            "clip_id": clip_id,
            "lesson_id": lesson_id,
            "source_video": str(source),
            "source_video_sha256": source_hash,
            "market_type": market_type,
            "otc_allowed": False,
            "source_start_seconds": round(start, 3),
            "source_end_seconds": round(end, 3),
            "duration_seconds": round(end - start, 3),
            "window_kind": window.get("kind", "teacher_selected_strategy_window"),
            "window_status": window.get("status", "needs_semantic_review"),
            "strategy_episode_id": window.get("strategy_episode_id"),
            "source_video_clip": video_out.name,
            "source_audio_clip": audio_out.name,
            "transcript_segments": selected_transcript,
            "chart_frames": selected_frames,
            "evidence_status": "extracted_not_semantically_verified",
            "understanding_status": "not_performed",
            "approved_for_signal_engine": False,
        }
        _atomic_json(clip_dir / "clip_manifest.json", manifest)
        packages.append({
            "clip_id": clip_id,
            "directory": str(clip_dir),
            "manifest": str(clip_dir / "clip_manifest.json"),
            "video": str(video_out),
            "audio": str(audio_out),
            "transcript_segment_count": len(selected_transcript),
            "chart_frame_count": len(selected_frames),
            "source_start_seconds": round(start, 3),
            "source_end_seconds": round(end, 3),
        })

    index_data = {
        "schema_version": 1,
        "lesson_id": lesson_id,
        "source_video": str(source),
        "source_video_sha256": source_hash,
        "market_type": market_type,
        "otc_allowed": False,
        "clip_count": len(packages),
        "clips": packages,
        "note": "Clip extraction is evidence packaging only; it does not mean a strategy was understood or learned.",
    }
    _atomic_json(output / "clip_index.json", index_data)
    return index_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video")
    parser.add_argument("--transcript", required=True, help="JSON array of timestamped transcript segments")
    parser.add_argument("--output", required=True)
    parser.add_argument("--windows", help="JSON array of explicit time windows; omit to propose broad review windows")
    parser.add_argument("--frames", help="Optional JSON array of timestamped chart-frame metadata")
    parser.add_argument("--duration", type=float, help="Required when proposing windows without --windows")
    parser.add_argument("--market-type", choices=("binary_options_live", "forex"), default="binary_options_live")
    parser.add_argument("--lesson-id")
    args = parser.parse_args()

    transcript_data = _load_json(args.transcript)
    transcript = transcript_data.get("segments", transcript_data) if isinstance(transcript_data, dict) else transcript_data
    if not isinstance(transcript, list):
        raise ValueError("Transcript JSON must contain a list of segments.")
    frames = _load_json(args.frames) if args.frames else []
    if isinstance(frames, dict):
        frames = frames.get("frames", [])
    if args.windows:
        windows = _load_json(args.windows)
        if isinstance(windows, dict):
            windows = windows.get("windows", [])
    else:
        if args.duration is None:
            parser.error("--duration is required when --windows is omitted")
        windows = propose_teaching_windows(transcript, args.duration)
        _atomic_json(Path(args.output) / "proposed_review_windows.json", windows)

    result = build_strategy_clips(
        args.video, windows, transcript, args.output, frames,
        market_type=args.market_type, lesson_id=args.lesson_id,
    )
    print(json.dumps({
        "status": "success",
        "clip_count": result["clip_count"],
        "output_index": str(Path(args.output) / "clip_index.json"),
        "understanding_status": "not_performed",
    }, indent=2))


if __name__ == "__main__":
    main()
