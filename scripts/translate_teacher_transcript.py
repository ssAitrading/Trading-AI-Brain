#!/usr/bin/env python3
"""Create a parallel English transcript without overwriting the original ASR file."""
import argparse
import json
import os
from pathlib import Path

from bilingual_transcription import translate_transcript_segments, transcript_sha256


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", help="Original transcript JSON (list of timestamped segments)")
    parser.add_argument("--output", help="Output JSON; defaults to transcript_bilingual.json beside source")
    parser.add_argument("--model", default=None)
    parser.add_argument("--batch-size", type=int, default=15)
    args = parser.parse_args()

    source = Path(args.transcript).expanduser().resolve()
    if not source.is_file():
        parser.error(f"Transcript file does not exist: {source}")
    original = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(original, list):
        parser.error("Original transcript must be a JSON list.")
    result = translate_transcript_segments(
        original, model=args.model, batch_size=args.batch_size
    )
    result["source_transcript_sha256"] = transcript_sha256(original)
    result["source_transcript_path"] = str(source)
    destination = (
        Path(args.output).expanduser().resolve()
        if args.output else source.with_name("transcript_bilingual.json")
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, destination)
    print(json.dumps({
        "status": "complete",
        "source_segments": len(original),
        "translated_segments": len(result["segments"]),
        "uncertain_segments": sum(
            item["translation_status"] == "uncertain" for item in result["segments"]
        ),
        "original_preserved": True,
        "output": str(destination),
        "translation_model": result["translation_model"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
