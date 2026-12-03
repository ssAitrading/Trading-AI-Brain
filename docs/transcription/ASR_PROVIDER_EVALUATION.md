# ASR Provider Evaluation (Urdu-English Trading Lessons)

Status: evaluation only. The existing Faster-Whisper pipeline and lesson database are unchanged.

## Problem statement

The current Faster-Whisper `small` + forced Urdu pipeline produces unusable Urdu-English mixed-language transcripts on real teacher audio. Repeating the same Whisper parameter experiments is not an acceptable next step. A replacement must be judged on the same original audio, not on plausibility of the resulting text.

## Candidates

### 1. Google Cloud Speech-to-Text V2 — Chirp 2

- Official language table explicitly lists Urdu (Pakistan), `ur-PK`, with `chirp_2` in `asia-southeast1`.
- Chirp 2 supports `BatchRecognize` for long recordings (1 minute to 8 hours); the supported-language table confirms Urdu for this model and region.
- Batch recognition requires a Google Cloud Storage input URI, so a bucket, Google Cloud credentials, and a billing-enabled project are needed.
- The Chirp 2 model page currently labels its regional availability `Private GA`; access may be restricted and must be checked before implementation.
- Google lists V2 standard recognition at USD 0.016/minute and dynamic batch at USD 0.003/minute; confirm which rate applies to the selected Chirp 2 configuration and any storage charges before running a test.
- Official references:
  - https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
  - https://docs.cloud.google.com/speech-to-text/docs/models/chirp-2
  - https://cloud.google.com/speech-to-text/pricing

Assessment: best documented Urdu-Pakistan fit among candidates found so far. Do not call it universally available: check Private GA access first. If access is unavailable, fall back to a short OpenAI `gpt-transcribe` experiment only after verifying Urdu output quality; OpenAI's current guide recommends that model and supports language/keyword hints for multilingual audio, but the guide does not explicitly list Urdu.

### 2. OpenAI Audio Transcriptions — `gpt-transcribe`

- Current recommended file-transcription model in the OpenAI API docs.
- Supports prompt, keyword hints, and multiple language hints for multilingual/code-switching audio.
- File upload limit is 25 MB; the recovered 16 kHz mono WAV for the 303-second lesson is expected to fit, but its actual size must be checked before upload.
- The current docs describe language hints as ISO-639-1 codes and selected ISO-639-3 codes. They do not explicitly confirm Urdu (`ur`) in the language list surfaced during this evaluation. Do not assume Urdu hint support until confirmed by a controlled request.
- Official references:
  - https://developers.openai.com/api/docs/guides/speech-to-text
  - https://developers.openai.com/api/docs/models/gpt-transcribe

Assessment: potentially simple API trial and low cost (about USD 0.023 for 5.06 minutes at the published rate), but Urdu-specific support is not explicitly confirmed in the guide. The API key and explicit user approval to upload the audio are required.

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
2. First test the already-created clear 30-second excerpt using V2 synchronous `Recognize`. Google documents this method for audio under 60 seconds and allows local audio content up to 10 MB, so this first test does **not** need a Cloud Storage bucket. Use `language_codes=[\"ur-PK\"]`, `model=\"chirp_2\"`, and a recognizer in `asia-southeast1`. First confirm that the project is actually allowed to use Chirp 2 (`Private GA` access gate).
3. Only if the short test passes, move to the 303-second lesson using `BatchRecognize` and a temporary Cloud Storage object. Delete the temporary object after confirming the result, subject to the provider's retention controls.
4. Compare against a human-verified reference for:
   - Urdu words and sentence meaning;
   - English trading vocabulary (candle, wick, body, high/low, support/resistance, uptrend/downtrend, breakout, retest, gap);
   - omissions, hallucinations, repeated phrases, and timestamp alignment.
4. If the short test passes, test the full 303-second lesson. Avoid splitting mid-sentence.
5. Keep raw transcript and provider/model/configuration metadata. Mark all machine output as requiring audio review.
6. Do not auto-correct uncertain trading words into rules. Do not change database approval safeguards.
7. Do not change the production transcription default until a real-audio comparison demonstrates a clear improvement.

Short-recognition reference: https://docs.cloud.google.com/speech-to-text/docs/sync-recognize (less than 60 seconds; local audio limit 10 MB). Long-recognition reference: https://docs.cloud.google.com/speech-to-text/docs/batch-recognize.

## Current decision

No provider is integrated yet. Current leading candidate is Google Chirp 2 because the official regional language table explicitly lists `ur-PK` for `chirp_2` in `asia-southeast1`; however, the model page says Private GA, so access is a gate. The OpenAI option is a low-cost fallback experiment, not a proven Urdu solution. No code, database, existing transcript, or source video was modified by this evaluation. The next user action should be requested only after selecting a provider and preparing one exact, low-effort test command.