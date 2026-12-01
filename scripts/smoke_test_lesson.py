"""Run the real lesson pipeline against a local video without keeping test artifacts.

Usage:
    python scripts/smoke_test_lesson.py /path/to/lesson.mp4 --market-type forex
    python scripts/smoke_test_lesson.py /path/to/lesson.mp4 --market-type otc
"""
import argparse
import json
import math
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from lesson_processor import process_lesson
from transcription import transcribe_audio


def _print_transcript(label, segments, limit=10):
    print(f"\n{label}:")
    for segment in segments[:limit]:
        print(
            f"[{segment.get('start', 0):.2f}s - "
            f"{segment.get('end', 0):.2f}s] {segment.get('text', '')}"
        )


def _run_comparison(audio_path):
    """Run an experimental pass on the same extracted audio; save nothing."""
    keys = (
        "TRADING_AI_WHISPER_LANGUAGE",
        "TRADING_AI_WHISPER_MODEL",
        "TRADING_AI_WHISPER_BEAM_SIZE",
        "TRADING_AI_WHISPER_USE_PROMPT",
    )
    previous = {key: os.environ.get(key) for key in keys}
    try:
        os.environ["TRADING_AI_WHISPER_LANGUAGE"] = "auto"
        os.environ["TRADING_AI_WHISPER_MODEL"] = "medium"
        os.environ["TRADING_AI_WHISPER_BEAM_SIZE"] = "5"
        os.environ["TRADING_AI_WHISPER_USE_PROMPT"] = "0"
        experimental = transcribe_audio(str(audio_path))
        _print_transcript("EXPERIMENTAL (auto + medium)", experimental)
        print(
            "\nComparison note: judge both transcripts against the actual audio. "
            "This script does not calculate or claim an accuracy score."
        )
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def main():
    parser = argparse.ArgumentParser(
        description="Exercise real video/audio extraction, Whisper transcription, "
                    "frame linking, and database persistence."
    )
    parser.add_argument("video", help="Path to a short local lesson video")
    parser.add_argument("--name", default="Lesson Pipeline Smoke Test")
    parser.add_argument(
        "--market-type",
        choices=("forex", "otc"),
        required=True,
        help="Explicitly classify this lesson as normal Forex or OTC"
    )
    parser.add_argument(
        "--keep-artifacts",
        action="store_true",
        help="Keep generated audio, chart frames, JSON, and temporary SQLite database for manual review"
    )
    parser.add_argument(
        "--compare-transcription",
        action="store_true",
        help="Run auto-detection + medium model on the same extracted audio"
    )
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    if not video_path.is_file():
        parser.error(f"Video file not found: {video_path}")

    original_cwd = Path.cwd()
    temporary_directory = tempfile.TemporaryDirectory(prefix="trading_ai_smoke_")
    work_dir = Path(temporary_directory.name)
    try:
            os.chdir(work_dir)
            success, message = process_lesson(
                str(video_path), args.name, args.market_type
            )
            print(message)
            if not success:
                return 1

            result_files = list(Path("lesson_output").glob("*/lesson_data.json"))
            if len(result_files) != 1:
                print(f"FAIL: expected one lesson JSON result, found {len(result_files)}")
                return 1

            with result_files[0].open(encoding="utf-8") as file:
                result = json.load(file)

            audio_path = Path(result["artifacts"]["audio"])
            frames = result.get("frames", [])
            transcript = result.get("transcript", [])

            with sqlite3.connect("trading_ai_memory.db") as connection:
                saved_lesson = connection.execute(
                    "SELECT id, transcript, frames FROM lessons WHERE id = ?",
                    (result.get("lesson_id"),)
                ).fetchone()
                strategy_rows = connection.execute(
                    """
                    SELECT status, structured_json
                    FROM strategy_records
                    WHERE source_lesson_id = ?
                    ORDER BY id
                    """,
                    (result.get("lesson_id"),)
                ).fetchall()
                trading_rule_count = connection.execute(
                    "SELECT COUNT(*) FROM trading_rules WHERE source_lesson_id = ?",
                    (result.get("lesson_id"),)
                ).fetchone()[0]
                review_candidate_count = connection.execute(
                    "SELECT COUNT(*) FROM rule_candidates WHERE source_lesson_id = ?",
                    (result.get("lesson_id"),)
                ).fetchone()[0]

            valid_frames = [
                frame for frame in frames
                if isinstance(frame, dict)
                and isinstance(frame.get("path"), str)
                and frame["path"].strip()
                and isinstance(frame.get("timestamp"), (int, float))
                and not isinstance(frame.get("timestamp"), bool)
                and math.isfinite(frame["timestamp"])
            ]
            frame_paths = {frame["path"] for frame in valid_frames}
            linked_frames = [
                frame
                for segment in transcript if isinstance(segment, dict)
                for frame in (
                    segment.get("related_frames")
                    if isinstance(segment.get("related_frames"), list)
                    else []
                )
                if isinstance(frame, dict)
            ]
            valid_transcript = all(
                isinstance(segment, dict)
                and isinstance(segment.get("text"), str)
                and isinstance(segment.get("start"), (int, float))
                and not isinstance(segment.get("start"), bool)
                and isinstance(segment.get("end"), (int, float))
                and not isinstance(segment.get("end"), bool)
                and math.isfinite(segment["start"])
                and math.isfinite(segment["end"])
                and segment["start"] <= segment["end"]
                for segment in transcript
            )
            frame_links_valid = bool(linked_frames) and all(
                isinstance(frame.get("path"), str)
                and bool(frame["path"].strip())
                and frame["path"] in frame_paths
                and isinstance(frame.get("timestamp"), (int, float))
                and not isinstance(frame.get("timestamp"), bool)
                and math.isfinite(frame["timestamp"])
                for frame in linked_frames
            )
            saved_transcript_matches = False
            saved_frames_match = False
            if saved_lesson is not None:
                try:
                    saved_transcript_matches = (
                        json.loads(saved_lesson[1]) == transcript
                    )
                    saved_frames_match = json.loads(saved_lesson[2]) == frames
                except (TypeError, json.JSONDecodeError):
                    pass

            strategy_records = []
            strategy_records_valid = True
            for status, structured_json in strategy_rows:
                try:
                    strategy = json.loads(structured_json)
                except (TypeError, json.JSONDecodeError):
                    strategy = {}
                expected_eligibility = args.market_type == "forex"
                strategy_records_valid = strategy_records_valid and (
                    isinstance(strategy, dict)
                    and strategy.get("source_lesson_id") == result.get("lesson_id")
                    and strategy.get("market_type") == args.market_type
                    and strategy.get("eligible_for_strategy_learning") is expected_eligibility
                    and isinstance(strategy.get("source_evidence"), dict)
                    and status == ("pending" if args.market_type == "forex" else "excluded")
                )
                strategy_records.append(strategy)

            expected_strategy_texts = {
                " ".join(rule["rule_text"].casefold().split())
                for rule in result.get("rules", [])
                if isinstance(rule, dict)
                and isinstance(rule.get("rule_text"), str)
                and rule["rule_text"].strip()
            }
            strategy_pipeline_valid = (
                strategy_records_valid
                and len(strategy_records) == len(expected_strategy_texts)
            )
            otc_exclusion_valid = (
                args.market_type != "otc"
                or (
                    trading_rule_count == 0
                    and review_candidate_count == 0
                    and all(row[0] == "excluded" for row in strategy_rows)
                )
            )

            checks = {
                "audio file exists and is non-empty": audio_path.is_file()
                and audio_path.stat().st_size > 0,
                "all extracted frame files exist": bool(valid_frames)
                and len(valid_frames) == len(frames)
                and all(Path(frame["path"]).is_file() for frame in valid_frames),
                "transcript contains valid text and timestamps": bool(transcript)
                and valid_transcript,
                "transcript-to-chart frame links are valid": frame_links_valid,
                "processed lesson is present in SQLite": saved_lesson is not None,
                "SQLite transcript matches exported transcript": saved_transcript_matches,
                "SQLite frames match exported frame metadata": saved_frames_match,
                "strategy records preserve market scope and source evidence": strategy_pipeline_valid,
                "OTC rules stay out of Forex learning queues": otc_exclusion_valid,
            }

            print("\nREAL PIPELINE CHECKS:")
            for label, passed in checks.items():
                print(f"[{'PASS' if passed else 'FAIL'}] {label}")

            print(f"\nTranscript segments: {len(transcript)}")
            print(f"Strategy records: {len(strategy_records)}")
            print(f"Trading rules saved: {trading_rule_count}")
            print(f"Review candidates saved: {review_candidate_count}")
            _print_transcript("BASELINE TRANSCRIPT", transcript, limit=len(transcript))
            print("\nEXTRACTED REVIEW CANDIDATES:")
            for index, rule in enumerate(result.get("rules", []), start=1):
                if not isinstance(rule, dict):
                    continue
                print(
                    f"[{index}] {rule.get('confidence_level', 'unknown')}: "
                    f"{rule.get('rule_text', '')} "
                    f"(segments {rule.get('source_segment_index')}, "
                    f"{rule.get('start')}s-{rule.get('end')}s)"
                )
                for occurrence in rule.get("occurrences", []):
                    if not isinstance(occurrence, dict):
                        continue
                    for frame in occurrence.get("related_frames", []):
                        if isinstance(frame, dict):
                            print(f"    chart frame: {frame.get('timestamp')}s | {frame.get('path')}")

            if args.compare_transcription:
                _run_comparison(audio_path)

            if not all(checks.values()):
                return 1

            if args.keep_artifacts:
                print(f"\nKEPT ARTIFACTS: {work_dir}")
                print("Review lesson_output/*/lesson_data.json, lesson_audio.wav, frames/, and trading_ai_memory.db.")
            else:
                print("\nPASS: real media pipeline completed. Temporary artifacts will now be removed.")
            return 0
    finally:
        os.chdir(original_cwd)
        if args.keep_artifacts:
            print(f"Artifacts preserved at: {work_dir}")
        else:
            temporary_directory.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
