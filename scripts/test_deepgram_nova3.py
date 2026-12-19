"""Evaluate Deepgram Nova-3 on Urdu trading-lesson audio.

Isolated evaluation only: does not modify production transcription or lesson data.
Reads DEEPGRAM_API_KEY from the environment. Never paste or commit API keys.
"""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

import requests

API_URL = "https://api.deepgram.com/v1/listen"
TRADING_TERMS = [
    "candlestick", "candle", "wick", "support", "resistance", "uptrend",
    "downtrend", "seller", "buyer", "breakout", "retest", "gap filling",
    "inside candle", "pressure candle", "market structure", "continuation",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "audio",
        nargs="?",
        default="lesson_output/lesson4_recovered_audio.wav",
        help="Audio file (default: recovered full Lesson 4 WAV)",
    )
    parser.add_argument(
        "--output",
        default="lesson_output/lesson4_deepgram_nova3_urdu.txt",
        help="Readable transcript output path",
    )
    parser.add_argument(
        "--json-output",
        default="lesson_output/lesson4_deepgram_nova3_urdu.json",
        help="Raw response and word-level evidence output path",
    )
    parser.add_argument(
        "--boost-trading-terms",
        action="store_true",
        help="Enable a separate terminology-boosted run; omit for baseline evaluation",
    )
    args = parser.parse_args()

    api_key = os.getenv("DEEPGRAM_API_KEY")
    if not api_key:
        raise SystemExit(
            "DEEPGRAM_API_KEY is not set. Add it as a Codespaces secret; "
            "never paste the key into chat or commit it."
        )

    audio_path = Path(args.audio)
    if not audio_path.is_file():
        raise SystemExit(f"Audio file not found: {audio_path}")

    params = [
        ("model", "nova-3"),
        ("language", "ur"),
        ("smart_format", "true"),
        ("utterances", "true"),
        ("paragraphs", "true"),
    ]
    if args.boost_trading_terms:
        params.extend(("keyterm", term) for term in TRADING_TERMS)

    print("Submitting audio to Deepgram Nova-3 (Urdu)...")
    with audio_path.open("rb") as audio_file:
        response = requests.post(
            API_URL,
            params=params,
            headers={
                "Authorization": f"Token {api_key}",
                "Content-Type": "audio/wav",
            },
            data=audio_file,
            timeout=900,
        )

    if not response.ok:
        raise RuntimeError(
            f"Deepgram API returned HTTP {response.status_code}: "
            f"{response.text[:2000]}"
        )

    result = response.json()
    channels = result.get("results", {}).get("channels", [])
    if not channels or not channels[0].get("alternatives"):
        raise RuntimeError(
            f"Deepgram returned no transcript. Response keys: {list(result)}"
        )

    alternative = channels[0]["alternatives"][0]
    transcript = (alternative.get("transcript") or "").strip()
    words = alternative.get("words") or []
    if not transcript:
        raise RuntimeError("Deepgram returned an empty transcript.")

    language_counts = Counter(
        word.get("language") for word in words if word.get("language")
    )
    evidence = {
        "provider": "Deepgram",
        "requested_model": "nova-3",
        "language": "ur",
        "status": "completed",
        "audio_file": str(audio_path),
        "request_id": (result.get("metadata") or {}).get("request_id"),
        "metadata": result.get("metadata"),
        "boost_trading_terms": args.boost_trading_terms,
        "trading_terms": TRADING_TERMS if args.boost_trading_terms else [],
        "word_count": len(words),
        "language_word_counts": dict(language_counts),
        "transcript": transcript,
        "words": words,
        "utterances": result.get("results", {}).get("utterances", []),
        "raw_response": result,
        "note": "Machine transcript; review against original audio before use.",
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(transcript + "\n", encoding="utf-8")

    json_path = Path(args.json_output)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("Status: completed")
    print("Model requested: nova-3")
    print("Language requested: ur")
    print(f"Request ID: {evidence['request_id']}")
    print(f"Words with timing/confidence: {len(words)}")
    print(f"Transcript saved: {output_path}")
    print(f"Evidence saved: {json_path}")
    print("--- TRANSCRIPT ---")
    print(transcript)


if __name__ == "__main__":
    main()
