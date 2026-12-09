"""Evaluate AssemblyAI STT 3.7 on one Urdu-English lesson clip.

This isolated evaluation script never changes the production transcription
pipeline, lesson database, or source audio.
"""
import argparse
import json
import os
from pathlib import Path

from assemblyai import TranscriptStatus
from assemblyai.prerecorded.v2 import Transcriber, TranscriptionConfig


def _word_record(word):
    """Return stable, JSON-serializable word evidence when the SDK provides it."""
    return {
        "text": getattr(word, "text", None),
        "start_ms": getattr(word, "start", None),
        "end_ms": getattr(word, "end", None),
        "confidence": getattr(word, "confidence", None),
    }


def _utterance_record(utterance):
    return {
        "speaker": getattr(utterance, "speaker", None),
        "start_ms": getattr(utterance, "start", None),
        "end_ms": getattr(utterance, "end", None),
        "text": getattr(utterance, "text", None),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "audio",
        nargs="?",
        default="lesson_output/lesson4_first_30s.mp3",
        help="Audio clip (default: lesson_output/lesson4_first_30s.mp3)",
    )
    parser.add_argument(
        "--output",
        default="lesson_output/lesson4_first_30s_assemblyai_stt37.txt",
        help="Where to save the readable transcript",
    )
    parser.add_argument(
        "--json-output",
        default="lesson_output/lesson4_first_30s_assemblyai_stt37.json",
        help="Where to save model metadata, word timing, and confidence",
    )
    args = parser.parse_args()

    api_key = os.getenv("ASSEMBLYAI_API_KEY")
    if not api_key:
        raise SystemExit(
            "ASSEMBLYAI_API_KEY is not set. Store it as an environment secret; "
            "never paste it into this script or commit it."
        )

    audio_path = Path(args.audio)
    if not audio_path.is_file():
        raise SystemExit(f"Audio file not found: {audio_path}")

    # The prerecorded v2 SDK does not accept word_timestamps. Word records
    # (including start/end in milliseconds) are returned on the transcript.
    config = TranscriptionConfig(
        speech_models=["assemblyai-stt-3-7"],
        language_codes=["ur", "en"],
    )
    transcriber = Transcriber(api_key=api_key)
    transcript = transcriber.transcribe(str(audio_path), config=config)

    if transcript.status == TranscriptStatus.error:
        raise RuntimeError(f"AssemblyAI transcription failed: {transcript.error}")

    text = (transcript.text or "").strip()
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text + "\n", encoding="utf-8")

    words = [_word_record(word) for word in (getattr(transcript, "words", None) or [])]
    utterances = [
        _utterance_record(item)
        for item in (getattr(transcript, "utterances", None) or [])
    ]
    evidence = {
        "provider": "AssemblyAI",
        "requested_model": "assemblyai-stt-3-7",
        "model_used": getattr(transcript, "speech_model_used", None),
        "language_code": getattr(transcript, "language_code", None),
        "status": str(transcript.status),
        "audio_file": str(audio_path),
        "transcript_id": getattr(transcript, "id", None),
        "text": text,
        "words": words,
        "utterances": utterances,
        "note": "Machine transcript; requires human review against the original audio.",
    }

    json_path = Path(args.json_output)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Status: {transcript.status}")
    print(f"Model used: {evidence['model_used']}")
    print(f"Detected language: {evidence['language_code']}")
    print(f"Words with timing/confidence: {len(words)}")
    print(f"Transcript saved: {output_path}")
    print(f"Evidence saved: {json_path}")
    print("--- TRANSCRIPT ---")
    print(text)


if __name__ == "__main__":
    main()
