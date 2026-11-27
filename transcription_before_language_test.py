from faster_whisper import WhisperModel


def transcribe_audio(audio_path):
    model = WhisperModel(
        "small",
        device="cpu",
        compute_type="int8"
    )

    segments, info = model.transcribe(
        audio_path,
        language="ur",
        initial_prompt="یہ ٹریڈنگ کا سبق ہے۔ کینڈل، وِک، ہائی، لو، سپورٹ، ریزسٹنس، اپ ٹرینڈ، ڈاؤن ٹرینڈ، سیلر، بائر، Error Candle, Gap Filling, Support, Resistance, CALL, PUT, Market Structure.",
        beam_size=5
    )

    transcript = []

    for segment in segments:
        transcript.append({
            "start": segment.start,
            "end": segment.end,
            "text": segment.text.strip()
        })

    return transcript


if __name__ == "__main__":
    print("Transcription Engine Ready")