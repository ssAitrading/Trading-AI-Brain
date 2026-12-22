"""Timestamp-preserving English translation for Urdu/Hindi teacher transcripts.

Original ASR text is never changed. English is stored as a parallel field and
is explicitly secondary to the synchronized original audio.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from gemini_request_gate import (
    call_gemini, gemini_retry_delay_seconds, is_retryable_gemini_error,
)
from learning_checkpoints import (
    LearningCheckpointError, claim_checkpoint, complete_checkpoint,
    ensure_checkpoint, fail_checkpoint, get_translation_cache,
    save_translation_cache,
)


DEFAULT_MODEL = "gemini-3.8-flash"


def _response_json(response: Any) -> dict[str, Any]:
    raw = getattr(response, "text", None)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Gemini returned an empty translation response.")
    decoder = json.JSONDecoder()
    candidates = []
    for offset, character in enumerate(raw):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(raw[offset:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and isinstance(value.get("translations"), list):
            candidates.append(value)
    if not candidates:
        raise ValueError("Gemini response did not contain a translations JSON object.")
    if len(candidates) > 1:
        raise ValueError("Gemini response contains multiple translations JSON objects.")
    return candidates[0]


def translate_transcript_segments(
    segments: list[dict[str, Any]],
    *,
    model: str | None = None,
    batch_size: int = 15,
    client: Any | None = None,
    checkpoint_job_id: str | None = None,
    checkpoint_item_prefix: str = "transcript",
    checkpoint_db_path: str = "processing_jobs.sqlite3",
    request_gate_db_path: str = "processing_jobs.sqlite3",
    project_key: str | None = None,
    requests_per_minute: int = 15,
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
    project_key = project_key or os.getenv("GEMINI_PROJECT_KEY", "default-gemini-project")
    translation_prompt_instructions = (
        "Translate the following timestamped teacher speech into clear English. "
        "The speech may mix Urdu, Hindi, and English. Preserve English trading terms "
        "exactly where appropriate (CALL, PUT, candle, wick, support, resistance, "
        "breakout, expiry, entry, timeframe). Do not add explanations, repair unclear "
        "speech by guessing, or change the speaker's meaning. If a word or phrase is "
        "ambiguous, keep the closest literal rendering and list it in uncertain_terms. "
        'Return ONLY JSON: {"translations":[{"id":0,'
        '"english_translation":"...","uncertain_terms":["..."]}]}. '
        "Return exactly one item for every input id, without changing ids."
    )
    for offset in range(0, len(normalized), batch_size):
        batch = normalized[offset:offset + batch_size]
        payload = [
            {"id": offset + local_index, "start": item["start"], "end": item["end"], "text": item["text"]}
            for local_index, item in enumerate(batch)
        ]
        cached_by_id = {}
        segment_hash_by_id = {}
        if checkpoint_job_id:
            for item in payload:
                segment_fingerprint = hashlib.sha256(json.dumps({
                    "start": item["start"], "end": item["end"],
                    "text": item["text"], "model": selected_model,
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
                segment_hash_by_id[item["id"]] = segment_fingerprint
                cached = get_translation_cache(
                    checkpoint_job_id, segment_fingerprint, db_path=checkpoint_db_path,
                )
                if isinstance(cached, dict):
                    cached_row = dict(cached)
                    cached_row["id"] = item["id"]
                    cached_by_id[item["id"]] = cached_row
        request_payload = [
            item for item in payload if item["id"] not in cached_by_id
        ]
        prompt = (
            translation_prompt_instructions
            + "\nINPUT:\n"
            + json.dumps(request_payload, ensure_ascii=False)
        )
        batch_number = offset // batch_size
        checkpoint_key = f"{checkpoint_item_prefix}:{batch_number}"
        checkpoint_hash = hashlib.sha256(
            json.dumps(
                {
                    "payload": payload, "model": selected_model,
                },
                ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        checkpoint = None
        claimed = False
        if checkpoint_job_id:
            checkpoint = ensure_checkpoint(
                checkpoint_job_id, "bilingual_translation", checkpoint_key,
                checkpoint_hash, db_path=checkpoint_db_path,
            )
            if checkpoint["status"] == "completed":
                saved = checkpoint.get("output") or {}
                rows = saved.get("translations") if isinstance(saved, dict) else None
                if not isinstance(rows, list):
                    raise LearningCheckpointError("Completed translation checkpoint has invalid output.")
                cached_by_id = {}
                request_payload = payload
            else:
                claim = claim_checkpoint(
                    checkpoint_job_id, "bilingual_translation", checkpoint_key,
                    db_path=checkpoint_db_path, lease_seconds=180, max_attempts=5,
                )
                if claim is None:
                    if checkpoint["status"] == "failed" and not checkpoint.get("retryable", 0):
                        raise LearningCheckpointError(
                            f"Translation batch {batch_number} reached a terminal failure after "
                            f"{checkpoint.get('attempts', 0)} attempts: {checkpoint.get('error')}"
                        )
                    raise LearningCheckpointError(
                        f"Translation batch {batch_number} is already running or waiting for retry; "
                        "resume this workflow later without repeating completed batches."
                    )
                claimed = True
                try:
                    if request_payload:
                        response = call_gemini(
                            lambda: client.models.generate_content(model=selected_model, contents=prompt),
                            project_key=project_key, model=selected_model, db_path=request_gate_db_path,
                            requests_per_minute=requests_per_minute,
                        )
                        parsed = _response_json(response)
                        rows = parsed.get("translations")
                        if not isinstance(rows, list):
                            raise ValueError(f"Translation batch {batch_number} has no translations list.")
                    else:
                        rows = []
                except Exception as error:
                    if claimed:
                        retryable = is_retryable_gemini_error(error)
                        fail_checkpoint(
                            checkpoint_job_id, "bilingual_translation", checkpoint_key,
                            error, db_path=checkpoint_db_path, retryable=retryable,
                            retry_after_seconds=gemini_retry_delay_seconds(error),
                        )
                    raise
        else:
            response = call_gemini(
                lambda: client.models.generate_content(model=selected_model, contents=prompt),
                project_key=project_key, model=selected_model, db_path=request_gate_db_path,
                requests_per_minute=requests_per_minute,
            )
            parsed = _response_json(response)
            rows = parsed.get("translations")
            if not isinstance(rows, list):
                raise ValueError(f"Translation batch {batch_number} has no translations list.")
        try:
            by_id = dict(cached_by_id)
            response_ids = set()
            for row in rows:
                if not isinstance(row, dict) or isinstance(row.get("id"), bool) or not isinstance(row.get("id"), int):
                    raise ValueError("Translation response contains an invalid segment id.")
                if row["id"] in response_ids or row["id"] in cached_by_id:
                    raise ValueError("Translation response contains a duplicate or cached segment id.")
                response_ids.add(row["id"])
                by_id[row["id"]] = row
            expected_ids = set(range(offset, offset + len(batch)))
            requested_ids = {item["id"] for item in request_payload}
            if response_ids != requested_ids or set(by_id) != expected_ids:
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

        except Exception as error:
            if checkpoint_job_id and claimed:
                fail_checkpoint(
                    checkpoint_job_id, "bilingual_translation", checkpoint_key,
                    error, db_path=checkpoint_db_path, retryable=False,
                )
                claimed = False
            raise
        if checkpoint_job_id:
            for segment_id, row in by_id.items():
                save_translation_cache(
                    checkpoint_job_id, segment_hash_by_id[segment_id], row,
                    db_path=checkpoint_db_path,
                )
        if checkpoint_job_id and claimed:
            complete_checkpoint(
                checkpoint_job_id, "bilingual_translation", checkpoint_key,
                {"translations": [by_id[index] for index in sorted(by_id)]},
                db_path=checkpoint_db_path,
            )
            claimed = False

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


def translate_audio_segments(
    audio_path: str,
    segments: list[dict[str, Any]],
    *,
    model_size: str | None = None,
    language: str = "ur",
    device: str = "cpu",
    compute_type: str = "int8",
) -> dict[str, Any]:
    """Translate source-audio intervals to English locally with faster-whisper.

    The original ASR text and timestamps are preserved. Each translation is
    explicitly marked unverified so it cannot be mistaken for teacher-approved
    evidence. No API key or network request is used by this function.
    """
    import math
    import os
    from pathlib import Path
    from transcription import _load_model

    if not isinstance(audio_path, str) or not Path(audio_path).is_file():
        raise FileNotFoundError(audio_path)
    if not isinstance(segments, list) or not segments:
        raise ValueError("segments must be a non-empty list.")
    selected_model = model_size or os.getenv("TRADING_AI_WHISPER_MODEL", "small").strip()
    if not selected_model:
        raise ValueError("Whisper model size must not be empty.")
    if language not in {"ur", "hi", "auto"}:
        raise ValueError("language must be ur, hi, or auto.")
    whisper_language = None if language == "auto" else language
    model = _load_model(selected_model, device, compute_type)
    translated = []

    for index, original in enumerate(segments):
        if not isinstance(original, dict) or not isinstance(original.get("text"), str):
            raise ValueError(f"Transcript segment {index} is invalid.")
        try:
            start = float(original.get("clip_start", original["start"]))
            end = float(original.get("clip_end", original["end"]))
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"Transcript segment {index} has invalid timestamps.") from error
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
            raise ValueError(f"Transcript segment {index} has invalid audio interval.")

        item = dict(original)
        # English-only source segments need no machine translation.
        source_text = original["text"].strip()
        if source_text and all(ord(char) < 128 for char in source_text):
            item["english_translation"] = source_text
            item["translation_status"] = "source_already_english"
            item["translation_uncertain_terms"] = []
            translated.append(item)
            continue

        try:
            results, _info = model.transcribe(
                audio_path,
                task="translate",
                language=whisper_language,
                clip_timestamps=[start, end],
                beam_size=5,
                condition_on_previous_text=False,
                no_speech_threshold=None,
                vad_filter=False,
            )
            english = " ".join(
                part.text.strip() for part in results
                if isinstance(getattr(part, "text", None), str) and part.text.strip()
            ).strip()
        except Exception as error:
            raise RuntimeError(
                f"Offline Whisper translation failed at segment {index} "
                f"({start:.3f}-{end:.3f}s): {error}"
            ) from error

        if english:
            item["english_translation"] = english
            item["translation_status"] = "machine_translated_unverified"
            item["translation_uncertain_terms"] = [
                "Automatic audio translation; verify against original audio and chart."
            ]
        else:
            item["english_translation"] = "[Unclear in automatic translation]"
            item["translation_status"] = "uncertain"
            item["translation_uncertain_terms"] = [
                "No English speech result; manual audio review required."
            ]
        translated.append(item)

    return {
        "schema_version": 1,
        "source_language": language,
        "target_language": "en",
        "translation_model": f"faster-whisper:{selected_model}:task=translate",
        "original_transcript_preserved": True,
        "segments": translated,
    }
