"""Evaluate Speechmatics Melia-1 on Urdu-English lesson audio.

This isolated evaluation script does not modify production transcription,
lesson data, or source audio. It reads SPEECHMATICS_API_KEY from the environment.
"""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

import requests

API_BASE = "https://eu1.asr.api.speechmatics.com/v2"


def request_json(method, url, *, headers, timeout=900, **kwargs):
    response = requests.request(
        method, url, headers=headers, timeout=timeout, **kwargs
    )
    if not response.ok:
        detail = response.text[:2000]
        raise RuntimeError(
            f"Speechmatics API returned HTTP {response.status_code}: {detail}"
        )
    return response.json()


def transcript_text(results):
    parts = []
    for item in results:
        alternatives = item.get("alternatives") or []
        if not alternatives:
            continue
        content = alternatives[0].get("content", "")
        if not content:
            continue
        if item.get("type") == "punctuation" or item.get("attaches_to") == "previous":
            if parts:
                parts[-1] += content
            else:
                parts.append(content)
        else:
            parts.append(content)
    return " ".join(parts)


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
        default="lesson_output/lesson4_full_speechmatics_melia1.txt",
        help="Readable transcript output path",
    )
    parser.add_argument(
        "--language-hint",
        choices=["ur", "en", "hi"],
        help="Use one language hint (for example ur) instead of automatic detection",
    )
    parser.add_argument(
        "--no-language-hints",
        action="store_true",
        help="Run Melia-1 without language hints to compare automatic language detection",
    )
    parser.add_argument(
        "--json-output",
        default="lesson_output/lesson4_full_speechmatics_melia1.json",
        help="Raw transcript and word-level evidence output path",
    )
    args = parser.parse_args()

    api_key = os.getenv("SPEECHMATICS_API_KEY")
    if not api_key:
        raise SystemExit(
            "SPEECHMATICS_API_KEY is not set. Add it as a Codespaces secret; "
            "never paste the key into chat or commit it."
        )

    audio_path = Path(args.audio)
    if not audio_path.is_file():
        raise SystemExit(f"Audio file not found: {audio_path}")

    headers = {"Authorization": f"Bearer {api_key}"}
    config = {
        "type": "transcription",
        "transcription_config": {
            "model": "melia-1",
            "language": "multi",
            **({"language_hints": [args.language_hint]} if args.language_hint else ({} if args.no_language_hints else {"language_hints": ["ur", "en"]})),
        },
    }

    print("Submitting audio to Speechmatics Melia-1...")
    with audio_path.open("rb") as audio_file:
        submitted = request_json(
            "POST",
            f"{API_BASE}/jobs?wait=600&format=json-v2",
            headers=headers,
            data={"config": json.dumps(config)},
            files={
                "data_file": (
                    audio_path.name,
                    audio_file,
                    "application/octet-stream",
                )
            },
        )

    job_id = submitted.get("id")
    if not job_id:
        raise RuntimeError(f"Speechmatics did not return a job ID: {submitted}")

    status = submitted.get("status")
    transcript = submitted.get("json-v2")

    if status == "rejected":
        raise RuntimeError(f"Speechmatics rejected the job: {submitted}")
    if transcript is None:
        # Some jobs outlast the create request's wait window. Wait on the
        # same job, then fetch JSON-v2 output using the documented endpoint.
        job = request_json(
            "GET",
            f"{API_BASE}/jobs/{job_id}?wait=600",
            headers=headers,
        )
        job_status = (job.get("job") or {}).get("status")
        if job_status == "rejected":
            raise RuntimeError(f"Speechmatics rejected the job: {job}")
        if job_status != "done":
            raise RuntimeError(
                f"Job {job_id} is still {job_status!r}. "
                "The upload succeeded; rerun later only if needed."
            )
        transcript = request_json(
            "GET",
            f"{API_BASE}/jobs/{job_id}/transcript?format=json-v2&wait=600",
            headers=headers,
        )

    results = transcript.get("results") or []
    words = []
    language_counts = Counter()
    for item in results:
        alternatives = item.get("alternatives") or []
        if item.get("type") != "word" or not alternatives:
            continue
        alt = alternatives[0]
        language = alt.get("language")
        if language:
            language_counts[language] += 1
        words.append(
            {
                "text": alt.get("content"),
                "language": language,
                "confidence": alt.get("confidence"),
                "start_seconds": item.get("start_time"),
                "end_seconds": item.get("end_time"),
            }
        )

    text = transcript_text(results).strip()
    if not text:
        raise RuntimeError(
            "Speechmatics returned no readable word results. "
            f"Raw transcript keys: {list(transcript.keys())}"
        )

    evidence = {
        "provider": "Speechmatics",
        "requested_model": "melia-1",
        "language_mode": "automatic multilingual (Melia-1)",
        "language_hints": [args.language_hint] if args.language_hint else (None if args.no_language_hints else ["ur", "en"]),
        "job_id": job_id,
        "status": "done",
        "audio_file": str(audio_path),
        "metadata": transcript.get("metadata"),
        "job": transcript.get("job"),
        "language_word_counts": dict(language_counts),
        "word_count": len(words),
        "text": text,
        "words": words,
        "raw_results": results,
        "note": "Machine transcript; requires human review against original audio.",
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text + "\n", encoding="utf-8")

    json_path = Path(args.json_output)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("Status: done")
    print("Model requested: melia-1")
    print(f"Job ID: {job_id}")
    print(f"Words with timing/confidence: {len(words)}")
    print(f"Words by detected language: {dict(language_counts)}")
    print(f"Transcript saved: {output_path}")
    print(f"Evidence saved: {json_path}")
    print("--- TRANSCRIPT ---")
    print(text)


if __name__ == "__main__":
    main()
