"""Evaluate AssemblyAI STT 3.7 on one short Urdu-English lesson clip.

This is an isolated evaluation script. It does not modify the production
transcription pipeline, lesson database, or source audio.
"""
import argparse
import os
from pathlib import Path

from assemblyai import TranscriptStatus
from assemblyai.prerecorded.v2 import Transcriber, TranscriptionConfig


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "audio",
        nargs="?",
        default="lesson_output/lesson4_first_30s.mp3",
        help="Short audio clip (default: lesson_output/lesson4_first_30s.mp3)",
    )
    parser.add_argument(
        "--output",
        default="lesson_output/lesson4_first_30s_assemblyai_stt37.txt",
        help="Where to save the transcript",
    )
    args = parser.parse_args()

    api_key = os.getenv("ASSEMBLYAI_API_KEY")
    if not api_key:
        raise SystemExit(
            "ASSEMBLYAI_API_KEY is not set. Set it as an environment variable; "
            "do not paste the key into this script or commit it."
        )

    audio_path = Path(args.audio)
    if not audio_path.is_file():
        raise SystemExit(f"Audio file not found: {audio_path}")

    config = TranscriptionConfig(
        speech_models=["assemblyai-stt-3-7"],
        language_codes=["ur", "en"],
    )
    transcriber = Transcriber(api_key=api_key, config=config)
    transcript = transcriber.transcribe(str(audio_path))

    if transcript.status == TranscriptStatus.error:
        raise RuntimeError(f"AssemblyAI transcription failed: {transcript.error}")

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        handle.write((transcript.text or "").strip() + "\n")

    print(f"Status: {transcript.status}")
    print(f"Model used: {getattr(transcript, 'speech_model_used', None)}")
    print(f"Detected language: {getattr(transcript, 'language_code', None)}")
    print(f"Transcript saved: {output_path}")
    print("--- TRANSCRIPT ---")
    print(transcript.text or "")


if __name__ == "__main__":
    main()
