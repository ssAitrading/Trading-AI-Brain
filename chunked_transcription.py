"""Chunked, checkpointed audio transcription for long lesson recordings."""
from __future__ import annotations

import hashlib
import fcntl
import json
import math
import os
import subprocess
import wave
from pathlib import Path
from video_processor import FFMPEG_EXE



def _transcribe(path):
    # Lazy import keeps pure checkpoint tests independent of the Whisper runtime.
    from transcription import transcribe_audio
    return transcribe_audio(path)


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _probe_duration(audio_path):
    """Read WAV duration from its header; no external ffprobe binary required."""
    try:
        with wave.open(str(audio_path), "rb") as source:
            frames = source.getnframes()
            rate = source.getframerate()
            duration = frames / float(rate) if rate else 0.0
    except (wave.Error, EOFError) as error:
        raise RuntimeError(
            "Audio duration cannot be read from the extracted WAV header."
        ) from error
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError("Audio duration is invalid.")
    return duration


def _chunk_ranges(duration, chunk_seconds, overlap_seconds):
    count = math.ceil(duration / chunk_seconds)
    return [
        {
            "index": index,
            "core_start": round(index * chunk_seconds, 3),
            "core_end": round(min(duration, (index + 1) * chunk_seconds), 3),
            "extract_start": round(max(0.0, index * chunk_seconds - overlap_seconds), 3),
            "extract_end": round(min(duration, (index + 1) * chunk_seconds + overlap_seconds), 3),
        }
        for index in range(count)
    ]


def _transcribe_audio_checkpointed_unlocked(
    audio_path,
    checkpoint_dir,
    chunk_seconds=60,
    overlap_seconds=3,
):
    """Transcribe every audio interval once, preserving completed chunk files on retry.

    Overlap supplies boundary context, while midpoint ownership ensures each
    timestamped segment is emitted by exactly one core interval.
    """
    if not isinstance(chunk_seconds, int) or isinstance(chunk_seconds, bool) or chunk_seconds < 10:
        raise ValueError("chunk_seconds must be an integer of at least 10.")
    if not isinstance(overlap_seconds, (int, float)) or isinstance(overlap_seconds, bool):
        raise ValueError("overlap_seconds must be numeric.")
    if not math.isfinite(float(overlap_seconds)) or overlap_seconds < 0 or overlap_seconds >= chunk_seconds / 2:
        raise ValueError("overlap_seconds must be non-negative and less than half a chunk.")
    if not os.path.isfile(audio_path):
        raise FileNotFoundError(audio_path)

    root = Path(checkpoint_dir)
    chunks_dir = root / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    duration = _probe_duration(audio_path)
    audio_sha256 = _file_sha256(audio_path)
    ranges = _chunk_ranges(duration, chunk_seconds, float(overlap_seconds))
    manifest_path = root / "manifest.json"

    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            manifest.get("audio_duration") != duration
            or manifest.get("audio_sha256") != audio_sha256
            or manifest.get("chunk_seconds") != chunk_seconds
            or manifest.get("overlap_seconds") != float(overlap_seconds)
        ):
            raise RuntimeError("Audio checkpoint settings/source duration changed; refusing unsafe reuse.")
    else:
        manifest = {
            "audio_duration": duration,
            "audio_sha256": audio_sha256,
            "chunk_seconds": chunk_seconds,
            "overlap_seconds": float(overlap_seconds),
            "expected_chunks": len(ranges),
            "completed_chunks": [],
            "chunk_hashes": {},
        }
        _atomic_json(manifest_path, manifest)

    completed = set(manifest.get("completed_chunks", []))
    segments_by_chunk = {}
    for item in ranges:
        index = item["index"]
        chunk_json = chunks_dir / f"chunk_{index:06d}.json"
        chunk_audio = chunks_dir / f"chunk_{index:06d}.wav"
        expected_chunk_hash = manifest.get("chunk_hashes", {}).get(str(index))
        if index in completed and chunk_json.is_file() and expected_chunk_hash and _file_sha256(chunk_json) == expected_chunk_hash:
            pass
        else:
            completed.discard(index)
            if chunk_json.exists():
                chunk_json.unlink()
            start = item["extract_start"]
            length = item["extract_end"] - start
            try:
                chunk_audio.unlink()
            except FileNotFoundError:
                pass
            subprocess.run(
                [FFMPEG_EXE, "-y", "-v", "error", "-ss", str(start), "-i", audio_path,
                 "-t", str(length), "-vn", "-ac", "1", "-ar", "16000", str(chunk_audio)],
                check=True, capture_output=True,
            )
            if not chunk_audio.is_file() or chunk_audio.stat().st_size == 0:
                raise RuntimeError(
                    f"Audio extraction for chunk {index} completed without creating a usable WAV."
                )
            local_segments = _transcribe(str(chunk_audio))
            if not isinstance(local_segments, list):
                raise RuntimeError(f"Transcription chunk {index} returned an invalid result.")
            owned = []
            for segment in local_segments:
                if not isinstance(segment, dict):
                    continue
                try:
                    local_start = float(segment["start"])
                    local_end = float(segment["end"])
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                if not math.isfinite(local_start) or not math.isfinite(local_end):
                    continue
                global_start = local_start + start
                global_end = local_end + start
                midpoint = (global_start + global_end) / 2
                if item["core_start"] <= midpoint < item["core_end"] or (
                    index == len(ranges) - 1 and midpoint <= item["core_end"]
                ):
                    normalized = dict(segment)
                    normalized["start"] = round(global_start, 3)
                    normalized["end"] = round(max(global_start, global_end), 3)
                    normalized["audio_chunk_index"] = index
                    normalized["chunk_boundary_policy"] = "overlap_midpoint_owner"
                    owned.append(normalized)
            _atomic_json(chunk_json, owned)
            completed.add(index)
            manifest["completed_chunks"] = sorted(completed)
            manifest.setdefault("chunk_hashes", {})[str(index)] = _file_sha256(chunk_json)
            _atomic_json(manifest_path, manifest)
            try:
                chunk_audio.unlink()
            except OSError:
                pass

        segments_by_chunk[index] = json.loads(chunk_json.read_text(encoding="utf-8"))
        if not isinstance(segments_by_chunk[index], list):
            raise RuntimeError(f"Saved transcription chunk {index} is corrupt.")

    if len(completed) != len(ranges) or sorted(completed) != list(range(len(ranges))):
        raise RuntimeError("Audio transcription coverage is incomplete; lesson cannot continue.")

    transcript = [
        segment
        for index in range(len(ranges))
        for segment in segments_by_chunk[index]
    ]
    transcript.sort(key=lambda segment: (segment["start"], segment["end"]))
    if any(segment["start"] < 0 or segment["end"] > duration + 0.5 for segment in transcript):
        raise RuntimeError("Transcript timestamps exceed the source audio duration.")
    return {
        "transcript": transcript,
        "audio_duration": duration,
        "chunk_count": len(ranges),
        "completed_chunk_count": len(completed),
        "coverage_complete": True,
        "checkpoint_manifest": str(manifest_path),
    }


def transcribe_audio_checkpointed(
    audio_path,
    checkpoint_dir,
    chunk_seconds=60,
    overlap_seconds=3,
):
    """Serialize access to a lesson checkpoint directory across processes."""
    root = Path(checkpoint_dir)
    root.mkdir(parents=True, exist_ok=True)
    lock_path = root / "transcription.lock"
    with lock_path.open("a+b") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            return _transcribe_audio_checkpointed_unlocked(
                audio_path, checkpoint_dir,
                chunk_seconds=chunk_seconds,
                overlap_seconds=overlap_seconds,
            )
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
