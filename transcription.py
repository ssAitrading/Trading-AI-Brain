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
        beam_size=5,
        condition_on_previous_text=False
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