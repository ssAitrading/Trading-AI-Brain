"""Timestamp-preserving English translation for Urdu/Hindi teacher transcripts.

Original ASR text is never changed. English is stored as a parallel field and
is explicitly secondary to the synchronized original audio.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any


DEFAULT_MODEL = "gemini-3.8-flash"


def _response_json(response: Any) -> dict[str, Any]:
    raw = getattr(response, "text", None)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Gemini returned an empty translation response.")
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1]
        if raw.endswith("```"):
            raw = raw[:-3].strip()
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("Translation response must be a JSON object.")
    return value


def translate_transcript_segments(
    segments: list[dict[str, Any]],
    *,
    model: str | None = None,
    batch_size: int = 15,
    client: Any | None = None,
) -> dict[str, Any]:
    """Add timestamp-matched English translations without altering source text."""
    if not isinstance(segments, list):
        raise ValueError("segments must be a list.")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be a positive integer.")
    if not segments:
        raise ValueError("Transcript contains no segments.")

    normalized = []
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise ValueError(f"Transcript segment {index} is not an object.")
        text = segment.get("text")
        if not isinstance(text, str):
            raise ValueError(f"Transcript segment {index} has no source text.")
        try:
            start, end = float(segment["start"]), float(segment["end"])
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"Transcript segment {index} has invalid timestamps.") from error
        if start < 0 or end < start:
            raise ValueError(f"Transcript segment {index} has invalid timestamps.")
        normalized.append(dict(segment))

    api_key = os.getenv("GEMINI_API_KEY")
    if client is None:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured; original transcript was not changed.")
        from google import genai
        client = genai.Client(api_key=api_key)

    selected_model = model or os.getenv("GEMINI_TRANSLATION_MODEL", DEFAULT_MODEL)
    if not isinstance(selected_model, str) or not selected_model.strip():
        raise ValueError("Translation model must be a non-empty string.")

    translated = []
    for offset in range(0, len(normalized), batch_size):
        batch = normalized[offset:offset + batch_size]
        payload = [
            {"id": offset + local_index, "start": item["start"], "end": item["end"], "text": item["text"]}
            for local_index, item in enumerate(batch)
        ]
        prompt = (
            "Translate the following timestamped teacher speech into clear English. "
            "The speech may mix Urdu, Hindi, and English. Preserve English trading terms "
            "exactly where appropriate (CALL, PUT, candle, wick, support, resistance, "
            "breakout, expiry, entry, timeframe). Do not add explanations, repair unclear "
            "speech by guessing, or change the speaker's meaning. If a word or phrase is "
            "ambiguous, keep the closest literal rendering and list it in uncertain_terms. "
            "Return ONLY JSON: {\"translations\":[{\"id\":0,"
            "\"english_translation\":\"...\",\"uncertain_terms\":[\"...\"]}]}. "
            "Return exactly one item for every input id, without changing ids.\nINPUT:\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        response = client.models.generate_content(model=selected_model, contents=prompt)
        parsed = _response_json(response)
        rows = parsed.get("translations")
        if not isinstance(rows, list):
            raise ValueError(f"Translation batch {offset // batch_size} has no translations list.")
        by_id = {}
        for row in rows:
            if not isinstance(row, dict) or isinstance(row.get("id"), bool) or not isinstance(row.get("id"), int):
                raise ValueError("Translation response contains an invalid segment id.")
            if row["id"] in by_id:
                raise ValueError("Translation response contains a duplicate segment id.")
            by_id[row["id"]] = row
        expected_ids = set(range(offset, offset + len(batch)))
        if set(by_id) != expected_ids:
            raise ValueError("Translation response omitted or added transcript segments.")

        for local_index, original in enumerate(batch):
            segment_id = offset + local_index
            row = by_id[segment_id]
            english = row.get("english_translation")
            uncertain = row.get("uncertain_terms", [])
            if not isinstance(english, str) or not english.strip():
                raise ValueError(f"Translation for segment {segment_id} is empty or invalid.")
            if not isinstance(uncertain, list) or any(not isinstance(term, str) for term in uncertain):
                raise ValueError(f"Uncertain terms for segment {segment_id} are invalid.")
            item = dict(original)
            item["english_translation"] = english.strip()
            item["translation_status"] = "uncertain" if uncertain else "translated"
            item["translation_uncertain_terms"] = uncertain
            translated.append(item)

    return {
        "schema_version": 1,
        "source_language": "ur-hi-mixed-or-detected",
        "target_language": "en",
        "translation_model": selected_model,
        "source_text_field": "text",
        "translated_text_field": "english_translation",
        "original_transcript_preserved": True,
        "segments": translated,
    }


def transcript_sha256(segments: list[dict[str, Any]]) -> str:
    payload = json.dumps(segments, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
