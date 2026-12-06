# ASR Benchmark Protocol

## Purpose

Measure transcription quality for the Urdu/code-switched teacher audio used by Trading AI Brain. This benchmark is separate from the semantic strategy-rule annotations in `data/teacher_rule_benchmark.jsonl`.

## Required paired example

Every scored example must contain:

- A stable source-audio identifier (preferably a content hash), plus the exact audio file/sample rate/channel details.
- Exact start and end timestamps measured against that audio file.
- A verbatim human reference transcript of only the selected span, checked by listening to the same audio.
- The ASR hypothesis produced from that exact same span, with model name/version and decoding settings.
- Annotation status and reviewer/date.

A semantic summary, paraphrase, cleaned-up trading rule, chart interpretation, or reconstructed sentence is not a verbatim reference and must never be used for WER/CER.

## Transcription rules

- Preserve the spoken language and code-switching; do not translate Hindi/Urdu/English into another language.
- Do not silently repair grammar, add omitted words, or complete clipped speech.
- Use a consistent written convention for Urdu script, numerals, and common English trading terms. Record normalization separately from the raw reference.
- Mark unintelligible audio explicitly; do not guess the missing words.
- Keep punctuation normalization separate from lexical scoring.
- Ensure reference and hypothesis cover the same audio boundaries. Overlap-chunk duplicates must be resolved before scoring.

## Scoring and reporting

- Report raw reference and hypothesis alongside normalized forms.
- Calculate WER and CER only after the reference has been human-checked against the recording.
- Report sample count, total reference words/characters, audio duration, model/settings, and per-span as well as aggregate scores.
- Include qualitative error categories: omission, insertion, substitution, repetition, timestamp/segment shift, language/script error, and code-switching error.
- A tiny or topic-skewed sample is diagnostic only. Do not describe it as a representative benchmark or claim general Urdu accuracy.
- Keep semantic rule extraction quality separate from ASR transcription quality.

## Current status (2026-12-06)

The three semantic entries remain marked `verbatim_transcript_reference: false` and are not scored with WER/CER.

A first paired diagnostic sample is recorded for Record_1.wav (source span 100.28–110.58 seconds). The user listened to this exact clip, supplied the Roman Urdu wording, and confirmed its Urdu-script rendering. The same clip was transcribed with faster-whisper 1.2.1, small, CPU int8, Urdu forced, beam size 5, no previous-text conditioning, no-speech threshold disabled, and no prompt. Source/clip SHA-256 and audio metadata are stored. After punctuation/diacritic removal and Urdu-script normalization, this one span scores WER 44.44% (20/45 word edits) and CER 27.59% (48/174 character edits). These scores are diagnostic for one short span only, not representative accuracy claims. Raw Roman Urdu reference and raw ASR hypothesis are preserved.

## Completion gate

The ASR benchmark portion is complete only when at least one exact audio span has:
1. a human-verified verbatim reference,
2. a hypothesis from the same exact span,
3. reproducible model/settings metadata,
4. validated alignment and a documented WER/CER result.

Do not change the status to complete based only on semantic summaries, full-audio listening, unit tests, or successful pipeline execution.
