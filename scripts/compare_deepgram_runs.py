"""Compare two Deepgram Nova-3 evaluation JSON files.

Shows low-confidence words with nearby context and a simple trading-term
presence check. Confidence is not a measure of transcription correctness.
"""
import argparse
import json
from pathlib import Path

TRADING_TERMS = (
    "candle", "candlestick", "wick", "support", "resistance", "uptrend",
    "downtrend", "breakout", "retest", "gap", "buyer", "seller",
    "pressure", "continuation", "market structure",
)


def load_words(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    words = data.get("words") or []
    transcript = data.get("transcript") or ""
    if not words:
        raise ValueError(f"No word-level data found in {path}")
    return words, transcript


def word_text(item):
    return item.get("punctuated_word") or item.get("word") or ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", help="Baseline Deepgram JSON file")
    parser.add_argument("boosted", help="Terminology-boosted Deepgram JSON file")
    parser.add_argument("--count", type=int, default=15,
                        help="Low-confidence examples per run (default: 15)")
    args = parser.parse_args()

    for label, path in (("BASELINE", args.baseline), ("BOOSTED", args.boosted)):
        words, transcript = load_words(path)
        scored = [
            (i, item) for i, item in enumerate(words)
            if isinstance(item.get("confidence"), (int, float))
        ]
        scored.sort(key=lambda pair: pair[1]["confidence"])

        print(f"\n=== {label} ===")
        print(f"Words: {len(words)}")
        print(f"Transcript characters: {len(transcript)}")
        print("Trading-term mentions (rough text search):")
        lower = transcript.lower()
        print(", ".join(
            f"{term}={lower.count(term)}" for term in TRADING_TERMS
            if lower.count(term)
        ) or "No English-form terms found")

        print(f"\nLowest {min(args.count, len(scored))} confidence words with context:")
        for index, item in scored[:args.count]:
            left = max(0, index - 3)
            right = min(len(words), index + 4)
            context = " ".join(word_text(w) for w in words[left:right])
            start = item.get("start", 0.0)
            end = item.get("end", 0.0)
            confidence = item.get("confidence", 0.0)
            print(f"{start:7.2f}-{end:7.2f} | {confidence:.3f} | {context}")


if __name__ == "__main__":
    main()
