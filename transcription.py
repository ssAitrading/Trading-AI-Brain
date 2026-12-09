import math
import os
from functools import lru_cache

from faster_whisper import WhisperModel


TRADING_TERMS_PROMPT = (
    "یہ اردو بائنری آپشنز ٹریڈنگ کا سبق ہے۔ "
    "Trading terms: candle, wick, body, high, low, Support, Resistance, "
    "uptrend, downtrend, breakout, price rejection, expiry, entry, exit, "
    "CALL, PUT, BUY, SELL, market structure, error candle, gap filling."
)


@lru_cache(maxsize=4)
def _load_model(model_size, device, compute_type):
    """Reuse Whisper models between lessons to avoid repeated model loading."""
    return WhisperModel(
        model_size,
        device=device,
        compute_type=compute_type
    )


def transcribe_audio(
    audio_path,
    language="ur",
    model_size=None,
    device="cpu",
    compute_type="int8",
    beam_size=None
):
    """
    Transcribe lesson audio into timestamped segments.

    Defaults use Urdu/small/beam-5 for the teacher lesson transcription. For controlled
    real-audio comparisons, environment variables can override the defaults:
      TRADING_AI_WHISPER_LANGUAGE=auto|ur|hi|en
      TRADING_AI_WHISPER_MODEL=small|medium|large-v3
      TRADING_AI_WHISPER_BEAM_SIZE=5

    Use language="auto" (or the environment value "auto") to enable detection.
    """
    if not audio_path:
        raise ValueError("audio_path is required")

    configured_language = os.getenv("TRADING_AI_WHISPER_LANGUAGE")
    if configured_language:
        language = configured_language.strip().lower()

    if language == "auto":
        language = None

    if model_size is None:
        model_size = os.getenv("TRADING_AI_WHISPER_MODEL", "small").strip()

    if beam_size is None:
        raw_beam_size = os.getenv("TRADING_AI_WHISPER_BEAM_SIZE", "5")
        try:
            beam_size = int(raw_beam_size)
        except (TypeError, ValueError):
            raise ValueError("TRADING_AI_WHISPER_BEAM_SIZE must be an integer")

    if isinstance(beam_size, bool) or not isinstance(beam_size, int):
        raise ValueError("beam_size must be a positive integer")
    if beam_size < 1:
        raise ValueError("beam_size must be a positive integer")

    if not model_size:
        raise ValueError("model_size must not be empty")

    # Validate all environment-controlled options before loading the model;
    # invalid settings should fail fast without downloading/loading Whisper.
    use_prompt = os.getenv("TRADING_AI_WHISPER_USE_PROMPT", "0").strip().lower()
    if use_prompt not in {"0", "1", "false", "true", "no", "yes"}:
        raise ValueError(
            "TRADING_AI_WHISPER_USE_PROMPT must be one of 0, 1, false, true, no, yes"
        )

    model = _load_model(model_size, device, compute_type)

    # Real-audio comparisons showed that forcing a trading vocabulary prompt
    # can reduce transcription accuracy. Keep it opt-in until a labeled
    # teacher-audio benchmark demonstrates a consistent improvement.
    transcribe_options = {
        "language": language,
        "beam_size": beam_size,
        "condition_on_previous_text": False,
        # Keep clear teacher speech even when Whisper assigns a high no-speech
        # probability; a prior real-audio diagnostic found this avoids dropped
        # 30-second regions in teacher lesson recordings.
        "no_speech_threshold": None
    }
    if use_prompt in {"1", "true", "yes"}:
        transcribe_options["initial_prompt"] = TRADING_TERMS_PROMPT

    segments, info = model.transcribe(audio_path, **transcribe_options)

    transcript = []
    detected_language = getattr(info, "language", None)
    language_probability = getattr(info, "language_probability", None)

    def finite_float(value):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    for segment in segments:
        # Keep one output item per Whisper segment so downstream evidence
        # indexes remain stable even if a segment contains malformed values.
        start = finite_float(getattr(segment, "start", None))
        start = start if start is not None else 0.0
        end = finite_float(getattr(segment, "end", None))
        end = end if end is not None and end >= start else start
        raw_text = getattr(segment, "text", "")
        item = {
            "start": start,
            "end": end,
            "text": raw_text.strip() if isinstance(raw_text, str) else ""
        }

        # Preserve only finite numeric diagnostics; these are review signals,
        # not calibrated accuracy scores.
        for field in ("avg_logprob", "no_speech_prob", "compression_ratio"):
            value = finite_float(getattr(segment, field, None))
            if value is not None:
                item[field] = value

        if isinstance(detected_language, str) and detected_language:
            item["detected_language"] = detected_language
        probability = finite_float(language_probability)
        if probability is not None:
            item["language_probability"] = probability

        transcript.append(item)

    return transcript


if __name__ == "__main__":
    print("Transcription Engine Ready")
