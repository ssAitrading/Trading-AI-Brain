"""Run the resumable lesson pipeline against one local Live Forex or Binary Options source lesson.

This is an owner acceptance helper, not a transcript-accuracy benchmark.
It uses an isolated temporary working directory and never copies the source
video into the repository.

Usage:
    python scripts/smoke_test_resumable_lesson.py /path/to/lesson.mp4 --market-type forex --audio-track-index 0
    python scripts/smoke_test_resumable_lesson.py /path/to/lesson.mp4 --market-type forex --audio-track-index 0 --keep-artifacts
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from completed_job_integrity import verify_completed_job
import lesson_job_runner
from lesson_job_runner import process_lesson_resumable
from processing_jobs import STAGES, get_job
from video_processor import FFMPEG_EXE, list_audio_tracks


def _finite_number(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _check_transcript(transcript, audio_duration):
    if not isinstance(transcript, list) or not transcript:
        return False, "transcript is empty or invalid"
    for index, segment in enumerate(transcript):
        if not isinstance(segment, dict):
            return False, f"transcript segment {index} is not an object"
        start, end = segment.get("start"), segment.get("end")
        if (
            not _finite_number(start)
            or not _finite_number(end)
            or start < 0
            or end < start
            or end > audio_duration + 0.5
            or not isinstance(segment.get("text"), str)
        ):
            return False, f"transcript segment {index} has invalid text/timestamps"
    if not any(segment["text"].strip() for segment in transcript):
        return False, "transcript contains no non-empty speech text"
    return True, "valid timestamped transcript"


def _check_frames(frames, video_duration):
    if not isinstance(frames, list) or not frames:
        return False, "no extracted frames"
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            return False, f"frame {index} is not an object"
        path, timestamp = frame.get("path"), frame.get("timestamp")
        if (
            not isinstance(path, str)
            or not path.strip()
            or not Path(path).is_file()
            or not _finite_number(timestamp)
            or timestamp < 0
            or timestamp > video_duration + 0.5
        ):
            return False, f"frame {index} has a missing file or invalid timestamp"
    return True, "all frame files and timestamps are valid"


def _print_checks(checks):
    print("\nRESUMABLE REAL-VIDEO ACCEPTANCE CHECKS:")
    for label, passed in checks.items():
        print(f"[{'PASS' if passed else 'FAIL'}] {label}")
    return all(checks.values())


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Run the real resumable video-to-lesson pipeline on an explicit Live Forex "
            "or Binary Options source lesson and verify its durable checkpoints and saved evidence."
        )
    )
    parser.add_argument("video", help="Path to one representative local lesson video")
    parser.add_argument("--name", default="Resumable Lesson Acceptance")
    parser.add_argument(
        "--market-type",
        choices=("forex", "binary_options_live"),
        default="forex",
        help="Explicit teacher-source market; Forex observations remain pending and cannot become Binary Options signals automatically",
    )
    parser.add_argument("--audio-track-index", type=int, required=True,
                        help="Zero-based audio track index selected after inspecting the source video")
    parser.add_argument(
        "--verify-resume",
        action="store_true",
        help="Inject one controlled interruption after transcription and verify checkpoint reuse",
    )
    parser.add_argument(
        "--keep-artifacts",
        action="store_true",
        help="Keep the isolated database, job ledger, audio, frames, and lesson output",
    )
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    if not video_path.is_file():
        parser.error(f"Video file not found: {video_path}")
    if not FFMPEG_EXE or (not Path(FFMPEG_EXE).is_file() and shutil.which(str(FFMPEG_EXE)) is None):
        parser.error(
            "FFmpeg is unavailable. Install project requirements so the "
            "bundled imageio-ffmpeg executable is available, or install FFmpeg on PATH."
        )

    try:
        audio_tracks = list_audio_tracks(str(video_path))
    except Exception as error:
        parser.error(f"Could not inspect source audio tracks: {error}")
    if args.audio_track_index < 0 or args.audio_track_index >= len(audio_tracks):
        parser.error(f"Audio track index must be between 0 and {len(audio_tracks) - 1}.")
    print("Selected audio track:", audio_tracks[args.audio_track_index]["label"])

    original_cwd = Path.cwd()
    kept_directory = None
    temporary_directory = None
    if args.keep_artifacts:
        kept_directory = Path(tempfile.mkdtemp(
            prefix="resumable_lesson_acceptance_", dir=str(original_cwd)
        ))
        work_dir = kept_directory
    else:
        temporary_directory = tempfile.TemporaryDirectory(
            prefix="resumable_lesson_acceptance_"
        )
        work_dir = Path(temporary_directory.name)

    try:
        os.chdir(work_dir)
        resume_checks = {}
        if args.verify_resume:
            original_extract_frames = lesson_job_runner.extract_frames
            injected = {"count": 0}

            def interrupt_once(*call_args, **call_kwargs):
                if injected["count"] == 0:
                    injected["count"] += 1
                    raise RuntimeError("Controlled acceptance-test interruption")
                return original_extract_frames(*call_args, **call_kwargs)

            with patch.object(
                lesson_job_runner, "extract_frames", side_effect=interrupt_once
            ):
                first_success, first_message, job_id = process_lesson_resumable(
                    str(video_path), args.name, market_type=args.market_type, audio_track_index=args.audio_track_index
                )
                first_job = get_job(job_id) if job_id else None
                first_stages = {
                    item.get("stage_name"): item
                    for item in (first_job.get("stages", []) if first_job else [])
                    if isinstance(item, dict)
                }
                checkpoints_before_resume = (
                    not first_success
                    and injected["count"] == 1
                    and first_job is not None
                    and first_job.get("status") == "failed"
                    and all(
                        first_stages.get(stage, {}).get("status") == "completed"
                        and first_stages.get(stage, {}).get("attempts") == 1
                        for stage in ("inspect_video", "extract_audio", "transcribe_audio")
                    )
                    and first_stages.get("extract_frames", {}).get("status") == "failed"
                    and first_stages.get("extract_frames", {}).get("attempts") == 1
                )
                print(f"Controlled interruption: {first_message}")
                if not checkpoints_before_resume:
                    print("FAIL: expected durable pre-frame checkpoints were not saved")
                    return 1

                success, message, resumed_id = process_lesson_resumable(
                    str(video_path), args.name, market_type=args.market_type, job_id=job_id, audio_track_index=args.audio_track_index
                )
                job_id = resumed_id
                print(message)
                resumed_job = get_job(job_id) if job_id else None
                resumed_stages = {
                    item.get("stage_name"): item
                    for item in (resumed_job.get("stages", []) if resumed_job else [])
                    if isinstance(item, dict)
                }
                resume_checks = {
                    "interrupted job resumed successfully using the same source video": (
                        success and resumed_id is not None
                    ),
                    "completed audio/transcription checkpoints were reused": all(
                        resumed_stages.get(stage, {}).get("attempts") == 1
                        and resumed_stages.get(stage, {}).get("status") == "completed"
                        for stage in ("inspect_video", "extract_audio", "transcribe_audio")
                    ),
                    "interrupted frame stage retried exactly once": (
                        resumed_stages.get("extract_frames", {}).get("attempts") == 2
                        and resumed_stages.get("extract_frames", {}).get("status") == "completed"
                    ),
                }
        else:
            success, message, job_id = process_lesson_resumable(
                str(video_path), args.name, market_type=args.market_type, audio_track_index=args.audio_track_index
            )
            print(message)

        if not success or not job_id:
            return 1

        job = get_job(job_id)
        if not isinstance(job, dict):
            print("FAIL: processing job ledger entry is missing")
            return 1

        stage_records = job.get("stages", [])
        stages_complete = (
            job.get("status") == "completed"
            and [item.get("stage_name") for item in stage_records] == list(STAGES)
            and all(item.get("status") == "completed" for item in stage_records)
        )
        stage_output = {
            item.get("stage_name"): item.get("output")
            for item in stage_records if isinstance(item, dict)
        }
        inspect_output = stage_output.get("inspect_video") or {}
        transcribe_output = stage_output.get("transcribe_audio") or {}
        frame_output = stage_output.get("extract_frames") or {}

        lesson_path = Path("lesson_output") / job_id / "lesson_data.json"
        frame_coverage_path = Path("lesson_output") / job_id / "frame_coverage.json"
        alignment_path = Path("lesson_output") / job_id / "evidence_alignment.json"
        lesson_data = {}
        try:
            lesson_data = json.loads(lesson_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass

        video_info = lesson_data.get("video_info", {})
        fps = video_info.get("fps") if isinstance(video_info, dict) else None
        frame_total = video_info.get("frames") if isinstance(video_info, dict) else None
        video_duration = (
            float(frame_total) / float(fps)
            if _finite_number(frame_total) and _finite_number(fps) and fps > 0
            else None
        )
        audio_duration = transcribe_output.get("audio_duration")
        transcript = lesson_data.get("transcript")
        frames = lesson_data.get("frames")
        transcript_valid, transcript_note = (
            _check_transcript(transcript, audio_duration)
            if _finite_number(audio_duration) and audio_duration > 0
            else (False, "transcription stage has no valid audio duration")
        )
        frames_valid, frames_note = (
            _check_frames(frames, video_duration)
            if _finite_number(video_duration) and video_duration > 0
            else (False, "video metadata has no valid duration")
        )

        try:
            frame_coverage = json.loads(frame_coverage_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            frame_coverage = {}
        try:
            alignment = json.loads(alignment_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            alignment = {}

        audio_path = lesson_data.get("artifacts", {}).get("audio")
        audio_exists = isinstance(audio_path, str) and Path(audio_path).is_file()
        saved_stage_output = stage_output.get("save_lesson")
        saved_video_info = lesson_data.get("video_info")
        lesson_identity_valid = (
            isinstance(saved_stage_output, dict)
            and isinstance(saved_video_info, dict)
            and lesson_data.get("processing_job_id") == job_id
            and lesson_data.get("lesson_id") == saved_stage_output.get("lesson_id")
            and saved_video_info.get("market_type") == args.market_type
            and job.get("market_type", "binary_options_live") == args.market_type
        )
        try:
            verified_lesson_id = verify_completed_job(job, job_id)
            final_integrity_valid = verified_lesson_id == lesson_data.get("lesson_id")
        except Exception as error:
            print(f"Final integrity verification failed: {error}")
            final_integrity_valid = False

        linked_frame_paths = {
            frame.get("path")
            for segment in transcript if isinstance(segment, dict)
            for frame in (
                segment.get("related_frames")
                if isinstance(segment.get("related_frames"), list) else []
            )
            if isinstance(frame, dict) and isinstance(frame.get("path"), str)
        } if isinstance(transcript, list) else set()
        extracted_frame_paths = {
            frame.get("path") for frame in frames
            if isinstance(frame, dict) and isinstance(frame.get("path"), str)
        } if isinstance(frames, list) else set()
        linked_paths_valid = linked_frame_paths.issubset(extracted_frame_paths)

        expected_frames = frame_coverage.get("expected_sample_count")
        fixed_frames = frame_coverage.get("fixed_interval_sample_count")
        frame_coverage_valid = (
            frame_coverage.get("coverage_complete") is True
            and _finite_number(expected_frames)
            and _finite_number(fixed_frames)
            and fixed_frames >= expected_frames
        )
        alignment_valid = (
            isinstance(alignment, dict)
            and isinstance(transcript, list)
            and alignment.get("segments_total") == len(transcript)
        )

        checks = {
            "all seven durable processing stages completed": stages_complete,
            "source video identity and final lesson IDs are consistent": lesson_identity_valid,
            "extracted audio exists and is non-empty": audio_exists and Path(audio_path).stat().st_size > 0,
            "transcript has valid text and in-range timestamps": transcript_valid,
            "transcript chunk coverage is complete": (
                transcribe_output.get("coverage_complete") is True
                and transcribe_output.get("chunk_count") == transcribe_output.get("completed_chunk_count")
            ),
            "all extracted chart-frame files and timestamps are valid": frames_valid,
            "fixed-interval frame coverage is confirmed": frame_coverage_valid,
            "speech/frame references point to extracted frames": linked_paths_valid,
            "evidence-alignment diagnostics are present": alignment_valid,
            "completed lesson artifact and database record pass integrity checks": final_integrity_valid,
        }
        checks.update(resume_checks)
        passed = _print_checks(checks)

        print(f"\nJob ID: {job_id}")
        print(f"Video duration: {video_duration:.2f}s" if video_duration else "Video duration: unavailable")
        print(f"Audio duration: {audio_duration:.2f}s" if _finite_number(audio_duration) else "Audio duration: unavailable")
        print(f"Transcript segments: {len(transcript) if isinstance(transcript, list) else 0}")
        print(f"Extracted chart frames: {len(frames) if isinstance(frames, list) else 0}")
        print(f"Rule candidates: {len(lesson_data.get('rules', []))}")
        print(f"Transcript check: {transcript_note}")
        print(f"Frame check: {frames_note}")
        print(
            "\nIMPORTANT: passing these checks confirms pipeline integrity and coverage only. "
            "It does not certify Urdu word accuracy, chart-semantic understanding, rule correctness, "
            "or trading profitability. Review the original audio and every candidate against the video."
        )
        if args.keep_artifacts:
            print(f"\nREVIEW ARTIFACTS: {work_dir}")
            print("Inspect lesson_output/<job_id>/lesson_data.json, frame_coverage.json, "
                  "evidence_alignment.json, frames/, and the two SQLite databases.")
        return 0 if passed else 1
    finally:
        os.chdir(original_cwd)
        if temporary_directory is not None:
            temporary_directory.cleanup()
        elif kept_directory is not None:
            print(f"Artifacts preserved in workspace: {kept_directory}")


if __name__ == "__main__":
    raise SystemExit(main())
