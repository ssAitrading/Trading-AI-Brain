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
import shutil
import wave
from pathlib import Path

import cv2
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
    """Tile the complete source-video timeline into overlapping review windows.

    Transcript quality must not decide which parts of the lesson are examined:
    silent chart demonstrations and ASR-missed speech are retained too. These
    windows are review units, never detected strategy labels. Overlap protects
    explanations that cross a boundary.
    """
    duration = _number(duration_seconds, "duration_seconds")
    maximum = _number(max_window_seconds, "max_window_seconds")
    silence = _number(max_silence_seconds, "max_silence_seconds")
    overlap = _number(overlap_seconds, "overlap_seconds")
    if duration <= 0 or maximum <= 0 or silence < 0 or overlap < 0 or overlap >= maximum:
        raise ValueError("Invalid teaching-window settings.")

    # Validate/inspect transcript spans without using them to drop any video
    # interval. Transcript gaps can be ASR omissions or silent chart teaching.
    valid_segment_count = sum(
        1 for segment in transcript_segments
        if isinstance(segment, dict) and _segment_bounds(segment) is not None
    )

    windows = []
    cursor = 0.0
    while cursor < duration:
        window_end = min(duration, cursor + maximum)
        if window_end <= cursor:
            break
        windows.append({
            "window_id": f"review_window_{len(windows) + 1:04d}",
            "start": round(cursor, 3),
            "end": round(window_end, 3),
            "kind": "complete_video_timeline_review_window",
            "status": "needs_semantic_review",
            "is_strategy_label": False,
            "includes_silent_or_untranscribed_intervals": True,
        })
        if window_end >= duration:
            break
        cursor = max(cursor + 0.001, window_end - overlap)

    if windows:
        windows[0]["valid_transcript_segment_count"] = valid_segment_count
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


def _probe_duration(path: Path, stream_selector: str, ffprobe: str) -> float:
    """Read media duration, using native OpenCV/WAV metadata when ffprobe is absent."""
    if shutil.which(ffprobe) or (Path(ffprobe).is_file() and os.access(ffprobe, os.X_OK)):
        result = subprocess.run(
            [
                ffprobe, "-v", "error", "-select_streams", stream_selector,
                "-show_entries", "stream=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path),
            ],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        values = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not values:
            raise ValueError(f"Could not determine {stream_selector} duration for {path}.")
        duration = _number(values[0], f"{stream_selector} duration")
    elif stream_selector.startswith("a:"):
        try:
            with wave.open(str(path), "rb") as audio:
                rate = audio.getframerate()
                duration = audio.getnframes() / float(rate) if rate else 0.0
        except (wave.Error, EOFError) as error:
            raise ValueError(f"Could not read WAV duration for {path} without ffprobe.") from error
    elif stream_selector.startswith("v:"):
        video = cv2.VideoCapture(str(path))
        if not video.isOpened():
            video.release()
            raise ValueError(f"Could not open video to determine duration: {path}")
        try:
            fps = float(video.get(cv2.CAP_PROP_FPS))
            frames = float(video.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = frames / fps if fps > 0 and frames > 0 else 0.0
        finally:
            video.release()
    else:
        raise ValueError(f"Unsupported media stream selector without ffprobe: {stream_selector}")
    duration = _number(duration, f"{stream_selector} duration")
    if duration <= 0:
        raise ValueError(f"{stream_selector} duration must be positive for {path}.")
    return duration


def build_strategy_clips(
    video_path: str | Path,
    windows: list[dict],
    transcript_segments: list[dict],
    output_dir: str | Path,
    frames: list[dict] | None = None,
    market_type: str = "binary_options_live",
    lesson_id: str | None = None,
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
    source_audio_path: str | Path | None = None,
) -> dict:
    """Create MP4 + WAV + timestamped transcript/frame links per source interval.

    When supplied, source_audio_path must be the exact audio track selected and
    extracted by the lesson pipeline. This prevents clip audio from silently
    switching to a different stream in multi-track teacher videos.
    """
    source = Path(video_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    selected_audio = Path(source_audio_path).expanduser().resolve() if source_audio_path else None
    if selected_audio is not None and not selected_audio.is_file():
        raise FileNotFoundError(selected_audio)
    if market_type not in {"binary_options_live", "forex"}:
        raise ValueError("Only live Binary Options or live Forex lesson sources are allowed; OTC is disabled.")
    if not windows:
        raise ValueError("At least one explicit or proposed review window is required.")

    prepared_windows = []
    seen_clip_ids = set()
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
        if clip_id in seen_clip_ids:
            raise ValueError(f"Duplicate clip_id would overwrite an earlier evidence package: {clip_id}")
        seen_clip_ids.add(clip_id)
        prepared_windows.append((window, start, end, clip_id))

    source_video_duration = _probe_duration(source, "v:0", ffprobe)
    audio_source = selected_audio if selected_audio is not None else source
    selected_audio_duration = _probe_duration(audio_source, "a:0", ffprobe)
    for window, start, end, clip_id in prepared_windows:
        if end > source_video_duration + 0.001:
            raise ValueError(
                f"Window {clip_id} ends at {end:.3f}s, beyond source video duration {source_video_duration:.3f}s."
            )
        if end > selected_audio_duration + 0.001:
            raise ValueError(
                f"Window {clip_id} ends at {end:.3f}s, beyond selected audio duration {selected_audio_duration:.3f}s."
            )

    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    source_hash = _sha256(source)
    selected_audio_hash = _sha256(selected_audio) if selected_audio is not None else None
    packages = []

    for index, (window, start, end, clip_id) in enumerate(prepared_windows, 1):
        clip_dir = output / clip_id
        clip_dir.mkdir(parents=True, exist_ok=True)
        video_out = clip_dir / "source_clip.mp4"
        audio_out = clip_dir / "source_audio.wav"

        # Output seeking after inputs preserves the same source-relative interval.
        video_command = [ffmpeg, "-y", "-v", "error", "-i", str(source)]
        if selected_audio is not None:
            video_command.extend(["-i", str(selected_audio)])
        video_command.extend([
            "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
            "-map", "0:v:0",
        ])
        if selected_audio is not None:
            video_command.extend(["-map", "1:a:0"])
        else:
            video_command.extend(["-map", "0:a:0?"])
        video_command.extend([
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-c:a", "aac", "-movflags", "+faststart", str(video_out),
        ])
        _run(video_command)

        audio_source = selected_audio if selected_audio is not None else source
        audio_command = [ffmpeg, "-y", "-v", "error", "-i", str(audio_source)]
        if selected_audio is None:
            audio_command.extend(["-map", "0:a:0"])
        audio_command.extend([
            "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
            "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(audio_out),
        ])
        _run(audio_command)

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
            "source_audio": str(selected_audio) if selected_audio is not None else None,
            "source_audio_sha256": selected_audio_hash,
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
    parser.add_argument("--ffprobe", default="ffprobe")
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
        ffprobe=args.ffprobe,
    )
    print(json.dumps({
        "status": "success",
        "clip_count": result["clip_count"],
        "output_index": str(Path(args.output) / "clip_index.json"),
        "understanding_status": "not_performed",
    }, indent=2))


if __name__ == "__main__":
    main()
