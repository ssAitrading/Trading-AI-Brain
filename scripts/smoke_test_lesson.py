"""Run the real lesson pipeline against a local video without keeping test artifacts.

Usage:
    python scripts/smoke_test_lesson.py /path/to/lesson.mp4
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

# Allow execution as: python scripts/smoke_test_lesson.py ...
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from lesson_processor import process_lesson


def main():
    parser = argparse.ArgumentParser(
        description="Exercise real video/audio extraction, Whisper transcription, "
                    "frame extraction, timestamp linking, and database persistence."
    )
    parser.add_argument("video", help="Path to a short local lesson video")
    parser.add_argument("--name", default="Lesson Pipeline Smoke Test")
    args = parser.parse_args()

    video_path = Path(args.video).expanduser().resolve()
    if not video_path.is_file():
        parser.error(f"Video file not found: {video_path}")

    original_cwd = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="trading_ai_smoke_") as work_dir:
        try:
            os.chdir(work_dir)
            success, message = process_lesson(str(video_path), args.name)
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
                    "SELECT id FROM lessons WHERE id = ?",
                    (result.get("lesson_id"),)
                ).fetchone()

            checks = {
                "audio file exists and is non-empty": audio_path.is_file()
                and audio_path.stat().st_size > 0,
                "at least one video frame extracted": len(frames) > 0,
                "transcript contains at least one segment": len(transcript) > 0,
                "transcript segments include frame links": all(
                    "related_frames" in segment for segment in transcript
                ),
                "processed lesson is present in SQLite": saved_lesson is not None,
            }

            print("\nREAL PIPELINE CHECKS:")
            for label, passed in checks.items():
                print(f"[{'PASS' if passed else 'FAIL'}] {label}")

            print(f"\nTranscript segments: {len(transcript)}")
            print("Transcript preview:")
            for segment in transcript[:10]:
                print(
                    f"[{segment.get('start', 0):.2f}s - "
                    f"{segment.get('end', 0):.2f}s] {segment.get('text', '')}"
                )

            if not all(checks.values()):
                return 1

            print(
                "\nPASS: real media pipeline completed. "
                "Temporary database and generated lesson artifacts will now be removed."
            )
            return 0
        finally:
            os.chdir(original_cwd)


if __name__ == "__main__":
    raise SystemExit(main())
