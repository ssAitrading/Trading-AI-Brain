# Bilingual teacher transcription

The original timestamped Whisper transcript remains authoritative and immutable.
English translations are stored in a separate sidecar file and attached to
segments as `english_translation`; timestamps and original `text` are retained.

## Generate the English sidecar

Install the optional Gemini dependency if it is not already available:

```bash
pip install "google-genai>=1.0.0,<4.0.0"
```

Load the user's Gemini key into the current shell without displaying it, then run:

```bash
source ~/.config/trading-ai-brain/gemini.env
python3 scripts/translate_teacher_transcript.py path/to/transcript.json
```

The default output is `transcript_bilingual.json` beside the original file.
Use `--model` to override the model, or `--batch-size` to change the
number of timestamped segments per request. The default model is
`gemini-3.8-flash`.

The JSON sidecar includes the source transcript SHA-256 and, for each segment,
the unchanged original `text`, matching `start`/`end`, an
`english_translation`, `translation_status`, and
`translation_uncertain_terms`. If a translation response omits or duplicates
segment IDs, the batch fails instead of silently misaligning timestamps.

## Use in strategy clips

Pass the sidecar's `segments` array (not the whole sidecar object) to
`build_strategy_clips` as its transcript input. The clip builder preserves
all segment fields, so the Gemini strategy adapter receives both languages.
The adapter is explicitly instructed to treat the original audio as primary
evidence and English translation as a secondary reading aid only.

Translation is not human verification, strategy approval, or permission to
generate a live signal. Never replace the original transcript with translated
text. Gemini free-tier data terms apply to the submitted teacher transcript;
do not send private or confidential material.


## Automatic translation during strategy analysis

The strategy-clip analyzer now translates clip transcripts by default before
calling Gemini's multimodal teacher-analysis adapter:

```bash
python3 scripts/analyze_strategy_clips.py path/to/clip_index.json
```

Use `--original-language-only` only when intentionally skipping the English
layer. Existing translated manifests are reused and are not translated again.
The standalone transcript CLI remains available when a full-lesson bilingual
sidecar is needed before clip extraction.
