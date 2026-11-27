from functools import lru_cache

from faster_whisper import WhisperModel


TRADING_TERMS_PROMPT = (
    "یہ فاریکس اور ٹریڈنگ کا سبق ہے۔ "
    "کینڈل، وِک، باڈی، ہائی، لو، سپورٹ، ریزسٹنس، "
    "اپ ٹرینڈ، ڈاؤن ٹرینڈ، بریک آؤٹ، پرائس ریجیکشن، "
    "ایکسپائری، انٹری، ایگزٹ، CALL, PUT, BUY, SELL, "
    "Support, Resistance, Market Structure, Error Candle, Gap Filling."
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
    model_size="small",
    device="cpu",
    compute_type="int8",
    beam_size=5
):
    """
    Transcribe lesson audio into timestamped segments.

    Urdu remains the default for Urdu-led lessons. Set language=None to let
    Whisper detect the dominant language when processing a different lesson.
    The trading vocabulary prompt helps with common English terms in Urdu speech.
    """
    if not audio_path:
        raise ValueError("audio_path is required")

    if beam_size < 1:
        raise ValueError("beam_size must be at least 1")

    model = _load_model(model_size, device, compute_type)

    segments, info = model.transcribe(
        audio_path,
        language=language,
        initial_prompt=TRADING_TERMS_PROMPT,
        beam_size=beam_size,
        condition_on_previous_text=False
    )

    transcript = []
    for segment in segments:
        transcript.append({
            "start": float(segment.start),
            "end": float(segment.end),
            "text": segment.text.strip()
        })

    return transcript


if __name__ == "__main__":
    print("Transcription Engine Ready")
