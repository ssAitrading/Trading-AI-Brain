# ASR Provider Evaluation (Urdu-English Trading Lessons)

Status: evaluation only. The existing Faster-Whisper pipeline and lesson database are unchanged.

## Problem statement

The current Faster-Whisper `small` + forced Urdu pipeline produces unusable Urdu-English mixed-language transcripts on real teacher audio. Repeating the same Whisper parameter experiments is not an acceptable next step. A replacement must be judged on the same original audio, not on plausibility of the resulting text.

## Candidates

### 1. Google Cloud Speech-to-Text V2 — Chirp 2

- Official language table explicitly lists Urdu (Pakistan), `ur-PK`, with `chirp_2`.
- Chirp 2 supports BatchRecognize for long recordings (1 minute to 8 hours).
- Batch recognition uses Google Cloud Storage input; this means a GCS bucket, Google Cloud credentials, and a billing-enabled project are required.
- Region `asia-southeast1` is listed for Chirp 2.
- Official references:
  - https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
  - https://docs.cloud.google.com/speech-to-text/docs/models/chirp-2

Assessment: strongest documented language match; setup is heavier and may incur cloud/storage charges. Use a short controlled test first, and confirm costs/retention before uploading lesson audio.

### 2. OpenAI Audio Transcriptions — `gpt-transcribe`

- Current recommended file-transcription model in the OpenAI API docs.
- Supports prompt, keyword hints, and multiple language hints for multilingual/code-switching audio.
- File upload limit is 25 MB; the recovered 16 kHz mono WAV for the 303-second lesson is expected to fit, but its actual size must be checked before upload.
- The current docs describe language hints as ISO-639-1 codes and selected ISO-639-3 codes. They do not explicitly confirm Urdu (`ur`) in the language list surfaced during this evaluation. Do not assume Urdu hint support until confirmed by a controlled request.
- Official references:
  - https://developers.openai.com/api/docs/guides/speech-to-text
  - https://developers.openai.com/api/docs/models/gpt-transcribe

Assessment: easiest candidate for a low-friction trial if Urdu support is confirmed; estimate from listed rate is about USD 0.023 for a 5.06-minute file, before any other charges. API key and user approval to send audio to the service are required.

### 3. Urdu Sukhan ASR v1

- Specifically fine-tuned for Urdu, English, and Urdu-English code-switching; English terms are intended to remain in Latin script.
- Access is manually approved.
- Model and code are CC BY-NC 4.0 (non-commercial only); commercial use requires separate permission from the developer.
- Its published tests are encouraging but the authors explicitly note that Pakistani conversational speech is not yet tested.
- Official references:
  - https://huggingface.co/Loudness-ai/urdu-sukhan-asr-v1
  - https://github.com/Loudness-ai/urdu-sukhan-asr

Assessment: linguistically promising, but not a safe default for a product that may later be commercial. Do not integrate until intended licensing is resolved and a representative teacher-audio test passes.

## Test protocol (must be followed)

1. Preserve the original WAV and existing Faster-Whisper output.
2. Use the same clear 30-second excerpt first; do not send the full lesson until the short test is worthwhile.
3. Compare against a human-verified reference for:
   - Urdu words and sentence meaning;
   - English trading vocabulary (candle, wick, body, high/low, support/resistance, uptrend/downtrend, breakout, retest, gap);
   - omissions, hallucinations, repeated phrases, and timestamp alignment.
4. If the short test passes, test the full 303-second lesson. Avoid splitting mid-sentence.
5. Keep raw transcript and provider/model/configuration metadata. Mark all machine output as requiring audio review.
6. Do not auto-correct uncertain trading words into rules. Do not change database approval safeguards.
7. Do not change the production transcription default until a real-audio comparison demonstrates a clear improvement.

## Current decision

No provider is integrated yet. No code, database, existing transcript, or source video was modified by this evaluation. The next user action should be requested only after selecting a provider and preparing one exact, low-effort test command.