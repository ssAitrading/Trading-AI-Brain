# ASR Provider Evaluation (Urdu-English Trading Lessons)

Status: evaluation only. The existing Faster-Whisper pipeline and lesson database are unchanged.

## Problem statement

The current Faster-Whisper `small` + forced Urdu pipeline produces unusable Urdu-English mixed-language transcripts on real teacher audio. Repeating the same Whisper parameter experiments is not an acceptable next step. A replacement must be judged on the same original audio, not on plausibility of the resulting text.

## Candidates

### 1. AssemblyAI — AssemblyAI-STT-3.7 (new first-choice test)

- Officially supports Urdu and English among 32 languages and says the pre-recorded model handles native mid-sentence code-switching.
- For a known Urdu-English lesson, use `speech_models=["assemblyai-stt-3-7"]` and `language_codes=["ur","en"]`. These codes constrain the model to the languages expected in the recording; do not combine `language_codes` with `language_detection`.
- It accepts a local audio file through its Python SDK; the SDK uploads the file, submits the job, and waits for the transcript. No Google Cloud Storage bucket is required.
- Official pricing: USD 0.21/hour of audio. A 303.46-second lesson is about USD 0.0177 at list price. The official free tier currently allows up to 185 hours of pre-recorded transcription, with no credit card required; check the account dashboard before use.
- Vendor-published code-switching benchmarks are promising, but the reported pairwise benchmark examples do not specifically establish Urdu-English accuracy. The teacher's real recording must decide.
- Official references:
  - https://www.assemblyai.com/blog/assemblyai-stt-3-7-research
  - https://www.assemblyai.com/blog/multilingual-speech-to-text-api
  - https://www.assemblyai.com/products/speech-to-text
  - https://www.assemblyai.com/pricing

Assessment: best practical first test found so far: explicit Urdu-English support, native code-switching, local-file SDK flow, and a no-card free tier. Still experimental until compared with the actual teacher audio.

### 2. Speechmatics — Melia 1 (strong alternative test)

- Officially supports Urdu and English among 55+ languages and says Melia 1 performs native code-switching across supported languages within one recording.
- Its batch API accepts `model: "melia-1"` and `language: "multi"`; it also supports optional language hints such as `["ur", "en"]`.
- JSON-v2 output includes word-level start/end times, confidence, and language labels, which is useful for checking whether Urdu and English words are being handled correctly.
- Official pricing currently lists pre-recorded Melia 1 at USD 0.12/hour (about USD 0.0101 for a 303.46-second lesson) and a $100 free-credit offer on signup. The model's exact free-credit eligibility and any account-specific terms should be checked before use.
- Official sources:
  - https://www.speechmatics.com/company/articles-and-news/introducing-melia-multilingual-speech-to-text-model
  - https://www.speechmatics.com/pricing
  - https://docs.speechmatics.com/api-ref/batch/create-a-new-job
  - https://docs.speechmatics.com/api-ref/batch/get-the-transcript-for-a-transcription-job
  - https://docs.speechmatics.com/speech-to-text/languages

Assessment: unusually strong second candidate because it explicitly targets code-switching across Urdu and English and provides per-word language metadata. It is still in an early model lineage/preview context, and published comparisons do not establish accuracy on this teacher's Pakistani Urdu-English accent. Test against the same audio before choosing it.

### 3. Google Cloud Speech-to-Text V2 — Chirp 2

- Official language table explicitly lists Urdu (Pakistan), `ur-PK`, with `chirp_2` in `asia-southeast1`.
- Chirp 2 supports synchronous `Recognize` for short audio under 60 seconds and `BatchRecognize` for long recordings (1 minute to 8 hours).
- A short local-file recognition test (under 60 seconds and 10 MB) does not need Cloud Storage. A full 303-second batch job requires a Google Cloud Storage input URI.
- The Chirp 2 model page currently labels its regional availability `Private GA`; access may be restricted and must be checked before implementation.
- Google lists V2 standard recognition at USD 0.016/minute and dynamic batch at USD 0.003/minute; confirm which rate applies to the selected Chirp 2 configuration and any storage charges before running a test.
- Official references:
  - https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
  - https://docs.cloud.google.com/speech-to-text/docs/models/chirp-2
  - https://docs.cloud.google.com/speech-to-text/docs/sync-recognize
  - https://cloud.google.com/speech-to-text/pricing

Assessment: strong documented Urdu-Pakistan alternative, but the Private GA access gate and longer-file storage setup make it third choice for now.

### 4. OpenAI Audio Transcriptions — `gpt-transcribe`

- Current recommended file-transcription model in the OpenAI API docs.
- Supports prompt, keyword hints, and multiple language hints for multilingual/code-switching audio.
- File upload limit is 25 MB; the recovered 16 kHz mono WAV for the 303-second lesson must be checked for actual size before upload.
- The current guide does not explicitly list Urdu in its supported-language text. Do not assume Urdu-English accuracy without a controlled test.
- Published rate: USD 0.0045/minute, about USD 0.023 for 5.06 minutes.
- Official references:
  - https://developers.openai.com/api/docs/guides/speech-to-text
  - https://developers.openai.com/api/docs/pricing

Assessment: low-cost fallback experiment, not yet a proven Urdu solution.

### 5. Urdu Sukhan ASR v1

- Specifically fine-tuned for Urdu, English, and Urdu-English code-switching; English terms are intended to remain in Latin script.
- Access is manually approved.
- Model and code are CC BY-NC 4.0 (non-commercial only); commercial use requires separate permission from the developer.
- Published tests are encouraging, but the model card notes limitations and says names are a weak point.
- Official references:
  - https://huggingface.co/Loudness-ai/urdu-sukhan-asr-v1
  - https://github.com/Loudness-ai/urdu-sukhan-asr

Assessment: linguistically promising, but not a safe default for a product that may later be commercial. Do not integrate until intended licensing is resolved and a representative teacher-audio test passes.

## Test protocol (must be followed)

1. Preserve the original WAV and existing Faster-Whisper output.
2. First test the already-created clear 30-second excerpt with AssemblyAI-STT-3.7. The isolated script is `scripts/test_assemblyai_stt37.py`; optional dependency is pinned in `requirements-asr-eval.txt`. It reads `ASSEMBLYAI_API_KEY` from the environment and defaults to `lesson_output/lesson4_first_30s.mp3`. It writes a separate readable transcript plus a JSON evidence file containing the requested/used model, detected language, transcript ID, word-level timing/confidence when returned by the SDK, and utterance metadata. It does not alter production code or source audio.
3. Do not enable prompting/keyterms on the first pass. Establish a clean baseline before testing trading-vocabulary hints.
4. Compare against a human-verified reference for:
   - Urdu words and sentence meaning;
   - English trading vocabulary (candle, wick, body, high/low, support/resistance, uptrend/downtrend, breakout, retest, gap);
   - omissions, hallucinations, repeated phrases, and timestamp alignment.
5. If the short test passes, run the full 303-second lesson with the same model/settings. Avoid splitting mid-sentence.
6. Keep raw transcript and provider/model/configuration metadata. Mark all machine output as requiring audio review.
7. Do not auto-correct uncertain trading words into rules. Do not change database approval safeguards.
8. Do not change the production transcription default until a real-audio comparison demonstrates a clear improvement.

AssemblyAI references:
- Pre-recorded API and local-file example: https://www.assemblyai.com/products/speech-to-text
- Code-switching and language selection: https://www.assemblyai.com/blog/multilingual-speech-to-text-api
- Pricing and free tier: https://www.assemblyai.com/pricing

## Current decision

No provider is integrated into the production pipeline. AssemblyAI-STT-3.7 is the first test candidate because it explicitly supports Urdu and English with native code-switching and provides a no-card free tier. Speechmatics Melia 1 is the next comparison candidate if AssemblyAI does not clearly pass. Google Chirp 2 remains another fallback, subject to regional access. No production code, database, existing transcript, or source video was modified by this evaluation. The next user action should be requested only after the isolated test is ready and an API key is available.
