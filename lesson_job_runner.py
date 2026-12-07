"""Restartable orchestration for the real lesson-learning pipeline."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from chunked_transcription import transcribe_audio_checkpointed
from evidence_alignment import summarize_evidence_alignment
from lesson_database import (\n    get_lesson_id_by_processing_job_id, initialize_database, save_lesson_with_rules,\n)
from lesson_processor import _link_transcript_to_frames
from processing_jobs import (
    STAGES, ProcessingJobError, begin_stage, complete_stage, create_job,
    fail_stage, get_job, resume_job, validate_job_source,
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


def _normalize_market_type(market_type):
    """Accept only normal Forex lessons; OTC is intentionally out of scope."""
    if market_type is None:
        return None
    if not isinstance(market_type, str) or market_type.casefold().strip() != "forex":
        raise ValueError("Only normal Forex lessons are supported; OTC is disabled.")
    return "forex"



def _verify_completed_job(job, job_id):
    """Fail closed unless the final artifact and database lesson both verify."""
    stages = job.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ProcessingJobError("Completed job has no valid stage ledger.")
    save_stage = next(
        (item for item in stages if item.get("stage_name") == "save_lesson"),
        None,
    )
    if not isinstance(save_stage, dict) or save_stage.get("status") != "completed":
        raise ProcessingJobError("Job is marked completed but its save stage is not complete.")

    output = save_stage.get("output")
    if not isinstance(output, dict):
        raise ProcessingJobError("Completed job has no valid saved lesson checkpoint.")
    lesson_id = output.get("lesson_id")
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ProcessingJobError("Completed job has an invalid lesson ID.")

    expected_path = Path("lesson_output") / job_id / "lesson_data.json"
    recorded_path = output.get("lesson_data_path")
    if not isinstance(recorded_path, str) or Path(recorded_path) != expected_path:
        raise ProcessingJobError("Completed job points to an unexpected lesson artifact path.")
    if not expected_path.is_file():
        raise ProcessingJobError("Completed lesson artifact is missing; integrity check failed.")

    try:
        lesson_data = _read_json(expected_path)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ProcessingJobError(
            "Completed lesson artifact is unreadable or corrupt; integrity check failed."
        ) from error

    if (
        not isinstance(lesson_data, dict)
        or lesson_data.get("processing_job_id") != job_id
        or lesson_data.get("lesson_id") != lesson_id
        or not isinstance(lesson_data.get("transcript"), list)
        or not isinstance(lesson_data.get("frames"), list)
    ):
        raise ProcessingJobError(
            "Completed lesson artifact does not match its job checkpoint."
        )

    database_lesson_id = get_lesson_id_by_processing_job_id(job_id)
    if database_lesson_id != lesson_id:
        raise ProcessingJobError(
            "Completed lesson database record is missing or mismatched; integrity check failed."
        )
    return lesson_id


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
    try:
        market_type = _normalize_market_type(market_type)
    except ValueError as error:
        return False, str(error), None

    initialize_database()
    try:
        if job_id is None:
            job = create_job(video_path, lesson_name)
            job_id = job["job_id"]
            try:
                video_path = validate_job_source(job, video_path)
            except ProcessingJobError as error:
                return False, str(error), job_id
        else:
            job = get_job(job_id)
            if job is None:
                return False, "Processing job was not found.", job_id
            try:
                video_path = validate_job_source(job, video_path)
            except ProcessingJobError as error:
                return False, str(error), job_id
            if job["status"] != "completed":
                resume_job(job_id)

        job = get_job(job_id)
        if job["status"] == "completed":
            lesson_id = _verify_completed_job(job, job_id)
            return True, f"Lesson already completed. Lesson ID: {lesson_id}", job_id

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
