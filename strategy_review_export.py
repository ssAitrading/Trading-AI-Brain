"""Build a compact, source-bound evidence pack for reviewing one lesson.

The export contains short original-audio clips around pending rule candidates,
their timestamped transcript context, and only chart frames linked to those
candidates. It never changes candidate or verification status.
"""
import io
import json
import math
import os
import wave
import zipfile

from lesson_database import get_lesson_evidence, get_pending_rule_candidates


def _valid_time(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value >= 0
    )


def _safe_child_path(path, root):
    if not isinstance(path, str) or not path.strip():
        return None
    absolute = os.path.abspath(path)
    root = os.path.abspath(root)
    try:
        if os.path.commonpath([absolute, root]) != root:
            return None
    except ValueError:
        return None
    return absolute if os.path.isfile(absolute) else None


def _wav_clip_bytes(audio_path, start, end):
    with wave.open(audio_path, "rb") as source:
        params = source.getparams()
        if params.comptype != "NONE":
            raise ValueError("Compressed WAV audio is not supported for evidence clipping.")
        frame_rate = params.framerate
        total_frames = params.nframes
        first = max(0, min(total_frames, int(start * frame_rate)))
        last = max(first, min(total_frames, int(end * frame_rate)))
        source.setpos(first)
        audio_frames = source.readframes(last - first)
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setparams(params)
        target.writeframes(audio_frames)
    return output.getvalue()


def build_strategy_review_pack(lesson_id):
    """Return (zip_bytes, summary) for a confirmed Live Binary Options lesson."""
    lesson = get_lesson_evidence(lesson_id)
    if not isinstance(lesson, dict):
        raise ValueError("Selected lesson was not found.")
    video_info = lesson.get("video_info", {})
    if not isinstance(video_info, dict):
        raise ValueError("Lesson metadata is invalid.")
    if video_info.get("market_type") != "binary_options_live":
        raise ValueError("Only explicitly classified Live Binary Options lessons can be exported.")
    if video_info.get("market_type_explicitly_confirmed") is not True:
        raise ValueError("This lesson's Live Binary Options source confirmation is missing.")

    artifacts = video_info.get("lesson_artifacts", {})
    if not isinstance(artifacts, dict):
        raise ValueError("Lesson artifact metadata is missing.")
    artifact_root = artifacts.get("artifact_directory")
    audio_path = artifacts.get("audio_path")
    if not isinstance(artifact_root, str) or not artifact_root.strip():
        raise ValueError("Lesson artifact directory is unavailable.")
    artifact_root = os.path.abspath(artifact_root)
    if not os.path.isdir(artifact_root):
        raise ValueError("Lesson artifact directory is not present in this workspace.")
    audio_path = _safe_child_path(audio_path, artifact_root)
    if not audio_path:
        raise ValueError("Original extracted audio is unavailable inside this lesson's artifact directory.")

    candidates = [
        item for item in get_pending_rule_candidates()
        if item.get("source_lesson_id") == lesson_id
    ]
    if not candidates:
        raise ValueError("No pending rule candidates exist for this lesson.")

    transcript = lesson.get("transcript", [])
    if not isinstance(transcript, list):
        transcript = []
    frames_to_copy = {}
    audio_clips = []
    candidate_manifest = []

    for candidate in candidates:
        evidence = candidate.get("evidence", {})
        if not isinstance(evidence, dict):
            evidence = {}
        occurrences = evidence.get("occurrences") or [evidence]
        if not isinstance(occurrences, list):
            occurrences = [evidence]
        occurrence_manifest = []

        for index, occurrence in enumerate(occurrences, start=1):
            if not isinstance(occurrence, dict):
                continue
            start = occurrence.get("start")
            end = occurrence.get("end")
            if _valid_time(start) and _valid_time(end) and end > start:
                clip_start = max(0.0, float(start) - 8.0)
                clip_end = float(end) + 8.0
                clip_name = f"audio/candidate_{candidate['id']}_occurrence_{index}.wav"
                audio_clips.append((clip_name, clip_start, clip_end))
                occurrence_manifest.append({
                    "occurrence": index,
                    "source_start_seconds": start,
                    "source_end_seconds": end,
                    "audio_clip": clip_name,
                    "clip_start_seconds": clip_start,
                    "clip_end_seconds": clip_end,
                    "timestamp_precision": occurrence.get("timestamp_precision"),
                    "transcript_context": occurrence.get("transcript_context", ""),
                    "source_segment_index": occurrence.get("source_segment_index"),
                    "transcription_diagnostics": occurrence.get("transcription_diagnostics", {}),
                })

            frame_list = occurrence.get("related_frames", [])
            if isinstance(frame_list, list):
                for frame in frame_list:
                    if not isinstance(frame, dict):
                        continue
                    frame_path = _safe_child_path(frame.get("path"), artifact_root)
                    if frame_path:
                        frames_to_copy[frame_path] = {
                            "timestamp": frame.get("timestamp"),
                            "candidate_id": candidate["id"],
                            "occurrence": index,
                        }

        top_frames = evidence.get("related_frames", [])
        if isinstance(top_frames, list):
            for frame in top_frames:
                if not isinstance(frame, dict):
                    continue
                frame_path = _safe_child_path(frame.get("path"), artifact_root)
                if frame_path:
                    frames_to_copy[frame_path] = {
                        "timestamp": frame.get("timestamp"),
                        "candidate_id": candidate["id"],
                        "occurrence": "candidate_level",
                    }

        candidate_manifest.append({
            "candidate_id": candidate["id"],
            "source_lesson_id": lesson_id,
            "lesson_name": candidate.get("lesson_name"),
            "rule_text": candidate.get("rule_text"),
            "created_at": candidate.get("created_at"),
            "transcription_review_status": candidate.get("transcription_review_status"),
            "occurrences": occurrence_manifest,
        })

    if not audio_clips:
        raise ValueError("Pending candidates have no valid audio timestamps; no review pack was created.")

    transcript_payload = {
        "lesson_id": lesson_id,
        "transcription_review_status": video_info.get("transcription_review_status"),
        "segments": transcript,
    }
    source_payload = {
        "lesson_id": lesson_id,
        "lesson_name": video_info.get("lesson_name"),
        "market_type": video_info.get("market_type"),
        "duration_seconds": video_info.get("duration"),
        "audio_track_index": video_info.get("audio_track_index"),
        "source_video_sha256": artifacts.get("source_video_sha256"),
        "transcription_review_status": video_info.get("transcription_review_status"),
        "warning": (
            "This pack supports evidence review only. ASR text, time-linked frames, "
            "and candidate labels are not proof of teacher intent or chart meaning. "
            "No rule is approved or marked verified by creating this pack."
        ),
    }

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", (
            "TRADING AI BRAIN — STRATEGY REVIEW PACK\n"
            "Contains candidate-level original audio clips, timestamped transcript, "
            "and linked chart frames.\n"
            "Review each spoken statement against audio and inspect the actual chart. "
            "A timestamp match is not semantic chart verification.\n"
            "No verification status is changed by this export.\n"
            "OTC is excluded; this pack is for the explicitly confirmed Live Binary Options lesson.\n"
        ))
        archive.writestr(
            "source_metadata.json",
            json.dumps(source_payload, ensure_ascii=False, indent=2, allow_nan=False),
        )
        archive.writestr(
            "transcript.json",
            json.dumps(transcript_payload, ensure_ascii=False, indent=2, allow_nan=False),
        )
        archive.writestr(
            "pending_candidates.json",
            json.dumps(candidate_manifest, ensure_ascii=False, indent=2, allow_nan=False),
        )

        for clip_name, clip_start, clip_end in audio_clips:
            archive.writestr(
                clip_name,
                _wav_clip_bytes(audio_path, clip_start, clip_end),
            )

        frame_manifest = []
        for frame_index, (frame_path, metadata) in enumerate(sorted(frames_to_copy.items()), start=1):
            extension = os.path.splitext(frame_path)[1].lower()
            if extension not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            archive_name = f"frames/frame_{frame_index:03d}{extension}"
            archive.write(frame_path, archive_name)
            frame_manifest.append({"file": archive_name, **metadata})
        archive.writestr(
            "frame_manifest.json",
            json.dumps(frame_manifest, ensure_ascii=False, indent=2, allow_nan=False),
        )

    return output.getvalue(), {
        "candidate_count": len(candidates),
        "audio_clip_count": len(audio_clips),
        "frame_count": len(frame_manifest),
        "size_bytes": output.tell(),
    }
