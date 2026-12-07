"""Restartable orchestration for the real lesson-learning pipeline."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from chunked_transcription import transcribe_audio_checkpointed
from lesson_database import initialize_database, save_lesson_with_rules
from lesson_processor import _link_transcript_to_frames
from processing_jobs import (
    STAGES, ProcessingJobError, begin_stage, complete_stage, create_job,
    fail_stage, get_job, resume_job,
)
from rule_extractor import extract_rule_candidates
from video_processor import extract_audio, get_video_info
from visual_analyzer import extract_frames


def _write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, target)
    return str(target)


def _read_json(path):
    with open(path, "r", encoding="utf-8") as stream:
        return json.load(stream)


def _run_stage(job_id, stage, operation):
    current = get_job(job_id)
    record = next(item for item in current["stages"] if item["stage_name"] == stage)
    if record["status"] == "completed":
        output = record.get("output")
        if not isinstance(output, dict):
            raise ProcessingJobError(f"Saved output for {stage} is missing or invalid.")
        return output

    begin_stage(job_id, stage)
    try:
        output = operation()
        if not isinstance(output, dict):
            raise ProcessingJobError(f"Stage {stage} did not return a checkpoint object.")
        complete_stage(job_id, stage, output)
        return output
    except Exception as error:
        try:
            fail_stage(job_id, stage, str(error))
        except ProcessingJobError:
            pass
        raise


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def summarize_evidence_alignment(linked_transcript):
    """Summarize temporal links without implying that proximity proves relevance."""
    counts = {
        "segments_total": 0,
        "segments_with_frames": 0,
        "within_segment": 0,
        "nearest_fallback": 0,
        "segments_without_frames": 0,
    }
    fallback_offsets = []
    for segment in linked_transcript if isinstance(linked_transcript, list) else []:
        if not isinstance(segment, dict):
            continue
        counts["segments_total"] += 1
        related = segment.get("related_frames")
        if not isinstance(related, list) or not related:
            counts["segments_without_frames"] += 1
            continue
        counts["segments_with_frames"] += 1
        for frame in related:
            if not isinstance(frame, dict):
                continue
            match_type = frame.get("match_type")
            if match_type == "within_segment":
                counts["within_segment"] += 1
            elif match_type == "nearest_fallback":
                counts["nearest_fallback"] += 1
                offset = frame.get("offset_from_segment_midpoint_seconds")
                if isinstance(offset, (int, float)) and not isinstance(offset, bool):
                    fallback_offsets.append(abs(float(offset)))
    counts["fallback_max_abs_offset_seconds"] = (
        round(max(fallback_offsets), 3) if fallback_offsets else None
    )
    counts["fallback_mean_abs_offset_seconds"] = (
        round(sum(fallback_offsets) / len(fallback_offsets), 3)
        if fallback_offsets else None
    )
    counts["interpretation"] = (
        "Temporal proximity only; a linked frame does not prove that it depicts "
        "the chart event described in the speech."
    )
    return counts


def process_lesson_resumable(
    video_path,
    lesson_name="Trading Lesson",
    market_type=None,
    job_id=None,
):
    """Run or resume the actual lesson pipeline using durable stage checkpoints.

    The caller may retain job_id and pass it again after an interruption.
    Completed stages are reused only when their persisted artifacts still exist.
    """
    if not isinstance(video_path, str) or not os.path.isfile(video_path):
        return False, "Video file does not exist.", None
    if market_type is not None:
        if not isinstance(market_type, str) or market_type.casefold().strip() not in ("forex", "otc"):
            return False, "Market type must be forex, otc, or unspecified.", None
        market_type = market_type.casefold().strip()

    initialize_database()
    try:
        if job_id is None:
            job = create_job(video_path, lesson_name)
            job_id = job["job_id"]
        else:
            job = get_job(job_id)
            if job is None:
                return False, "Processing job was not found.", job_id
            saved_video_path = job["video_path"]
            if not os.path.isfile(saved_video_path):
                return False, "Original video for this job is missing; safe resume is not possible.", job_id
            if _sha256_file(video_path) != _sha256_file(saved_video_path):
                return False, "Selected video does not match this processing job.", job_id
            video_path = saved_video_path
            if job["status"] != "completed":
                resume_job(job_id)

        job = get_job(job_id)
        if job["status"] == "completed":
            last = job["stages"][-1].get("output") or {}
            return True, f"Lesson already completed. Lesson ID: {last.get('lesson_id')}", job_id

        output_dir = Path("lesson_output") / job_id
        frames_dir = output_dir / "frames"
        audio_path = output_dir / "lesson_audio.wav"
        transcript_path = output_dir / "transcript.json"
        frames_path = output_dir / "frames.json"
        linked_path = output_dir / "linked_transcript.json"
        rules_path = output_dir / "rule_candidates.json"
        lesson_data_path = output_dir / "lesson_data.json"
        output_dir.mkdir(parents=True, exist_ok=True)
        frames_dir.mkdir(parents=True, exist_ok=True)

        def inspect():
            info = get_video_info(video_path)
            if not isinstance(info, dict):
                raise RuntimeError("Video could not be opened or metadata is invalid.")
            return {"video_info": info}

        info = _run_stage(job_id, "inspect_video", inspect)["video_info"]

        def extract_sound():
            if not extract_audio(video_path, str(audio_path)):
                raise RuntimeError("Audio extraction failed or the video has no audio.")
            return {"audio_path": str(audio_path)}

        audio_result = _run_stage(job_id, "extract_audio", extract_sound)
        audio_file = audio_result["audio_path"]
        if not os.path.isfile(audio_file):
            raise RuntimeError("Saved audio checkpoint is missing; refusing to skip extraction.")

        def transcribe():
            chunked = transcribe_audio_checkpointed(
                audio_file, output_dir / "transcription_checkpoints",
                chunk_seconds=60, overlap_seconds=3
            )
            transcript = chunked["transcript"]
            if not isinstance(transcript, list) or not transcript:
                raise RuntimeError("Transcription returned no valid speech segments.")
            return {
                "transcript_path": _write_json(transcript_path, transcript),
                "segment_count": len(transcript),
                "audio_duration": chunked["audio_duration"],
                "chunk_count": chunked["chunk_count"],
                "completed_chunk_count": chunked["completed_chunk_count"],
                "coverage_complete": chunked["coverage_complete"],
                "checkpoint_manifest": chunked["checkpoint_manifest"],
            }

        transcript_result = _run_stage(job_id, "transcribe_audio", transcribe)
        if transcript_result.get("coverage_complete") is not True:
            raise RuntimeError("Audio transcription coverage is not confirmed complete.")
        transcript_file = transcript_result["transcript_path"]
        transcript = None
        if os.path.isfile(transcript_file):
            try:
                transcript = _read_json(transcript_file)
            except (OSError, json.JSONDecodeError):
                transcript = None
        if not isinstance(transcript, list) or not transcript:
            # The aggregate JSON can be rebuilt from individually completed
            # audio chunks without running Whisper again.
            rebuilt = transcribe_audio_checkpointed(
                audio_file, output_dir / "transcription_checkpoints",
                chunk_seconds=60, overlap_seconds=3
            )
            if rebuilt.get("coverage_complete") is not True or not rebuilt["transcript"]:
                raise RuntimeError("Saved transcript is invalid and chunk checkpoints cannot rebuild it.")
            transcript = rebuilt["transcript"]
            _write_json(transcript_file, transcript)

        def sample_frames():
            frame_result = extract_frames(
                video_path, output_folder=str(frames_dir),
                interval=5, include_metadata=True, include_diagnostics=True
            )
            if not isinstance(frame_result, dict):
                raise RuntimeError("Frame extraction did not return coverage diagnostics.")
            frames = frame_result.get("frames")
            diagnostics = frame_result.get("diagnostics")
            if not isinstance(frames, list) or not frames:
                raise RuntimeError("No video frames could be extracted.")
            if not isinstance(diagnostics, dict) or diagnostics.get("coverage_complete") is not True:
                raise RuntimeError("Frame extraction coverage could not be confirmed.")
            return {
                "frames_path": _write_json(frames_path, frames),
                "frame_count": len(frames),
                "frame_diagnostics": diagnostics,
            }

        frames_result = _run_stage(job_id, "extract_frames", sample_frames)
        if not os.path.isfile(frames_result["frames_path"]):
            raise RuntimeError("Saved frame checkpoint is missing.")
        frames = _read_json(frames_result["frames_path"])
        if not isinstance(frames, list) or not frames:
            raise RuntimeError("Saved frame checkpoint is invalid.")

        # Persist frame coverage metadata alongside the frame manifest for audit.
        _write_json(output_dir / "frame_coverage.json", frames_result.get("frame_diagnostics", {}))

        def link_evidence():
            linked_segments = _link_transcript_to_frames(transcript, frames)
            diagnostics = summarize_evidence_alignment(linked_segments)
            return {
                "linked_path": _write_json(linked_path, linked_segments),
                "alignment_diagnostics": diagnostics,
                "diagnostics_path": _write_json(
                    output_dir / "evidence_alignment.json", diagnostics
                ),
            }

        linked_result = _run_stage(job_id, "link_evidence", link_evidence)
        linked = _read_json(linked_result["linked_path"])
        alignment_diagnostics = linked_result.get("alignment_diagnostics")
        if not isinstance(alignment_diagnostics, dict):
            alignment_diagnostics = summarize_evidence_alignment(linked)
            _write_json(output_dir / "evidence_alignment.json", alignment_diagnostics)

        rules_result = _run_stage(
            job_id, "extract_candidates",
            lambda: {"rules_path": _write_json(
                rules_path, extract_rule_candidates(linked)
            )}
        )
        rules = _read_json(rules_result["rules_path"])

        video_metadata = dict(info)
        video_metadata["market_type"] = market_type or "unknown"
        video_metadata["transcription_review_status"] = "needs_audio_review"
        video_metadata["lesson_artifacts"] = {
            "artifact_directory": str(output_dir),
            "audio_path": audio_file,
            "lesson_data_path": str(lesson_data_path),
            "processing_job_id": job_id,
        }

        def save():
            lesson_id = save_lesson_with_rules(
                lesson_name, linked, video_metadata, frames, rules,
                market_type, processing_job_id=job_id
            )
            result = {
                "lesson_id": lesson_id,
                "processing_job_id": job_id,
                "lesson_name": lesson_name,
                "video": os.path.abspath(video_path),
                "video_info": video_metadata,
                "transcript": linked,
                "frames": frames,
                "rules": rules,
                "artifacts": {
                    "directory": str(output_dir),
                    "audio": audio_file,
                    "data": str(lesson_data_path),
                },
            }
            _write_json(lesson_data_path, result)
            return {"lesson_id": lesson_id, "lesson_data_path": str(lesson_data_path)}

        saved = _run_stage(job_id, "save_lesson", save)
        return True, f"Lesson processed successfully. Lesson ID: {saved['lesson_id']}", job_id

    except Exception as error:
        return False, f"Lesson processing paused/failed: {error} (Job ID: {job_id})", job_id
