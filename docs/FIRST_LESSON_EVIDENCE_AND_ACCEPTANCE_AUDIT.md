# First lesson — evidence and acceptance audit

**Audit date:** 2026-12-11  
**Project scope:** Live Binary Options on explicitly confirmed non-OTC Forex pairs only. No automatic order execution.  
**Base branch reviewed:** `binary-options-live-market` at `69e033f93c8c9a00a055d4734a3c64a41e67f1c6`.

## Executive result

The repository contains a processed 42-minute teacher-lesson evidence set and a recorded 10/10 processing-integrity acceptance result. The original uploaded video's exact filename and source fingerprint are not present in the preserved file-list evidence inspected for this audit. Therefore, the processing artifact can be identified, but the original source-file identity is not yet independently verified.

The 42-minute observations are correctly fail-closed: all ten are pending, market scope is unknown/unconfirmed, transcript wording is not human-verified, and none is executable or verified. No observation is promoted by this audit.

## Recovered processing artifact

Recorded artifact directory:

`lesson_output/ccc61a9b11664a438dbd49b34f82cef8/`

The saved Codespaces file listing records:

- `lesson_audio.wav` — 81,058,154 bytes
- `lesson_data.json` — 752,485 bytes
- `transcript.json` — 303,318 bytes
- `linked_transcript.json` — 570,924 bytes
- `rule_candidates.json` — 41,925 bytes
- `frames.json` — 96,189 bytes
- `frame_coverage.json` and `evidence_alignment.json`
- transcription checkpoint chunks `chunk_000000.json` through `chunk_000042.json`, plus a manifest
- extracted chart-frame images under `frames/`

This proves that a substantial lesson-processing artifact was created and retained in the Codespaces workspace at that time. The file listing does **not** include the original `uploaded_videos/<filename>`, its SHA-256, or a database lesson ID. Do not guess those values or relabel the artifact as a confirmed Lesson 1 source record.

## 42-minute candidate observations

`data/42_minute_candidate_observations.jsonl` contains ten observations: candidate IDs 1, 2, 5, 11, 15, 18, 19, 22, 26, and 27.

Every row currently has:

- `source_lesson_id: null`
- `market_type: "unknown"`
- `market_type_confirmed: false`
- `review_status: "pending"`
- `transcript_human_verified: false`
- `executable: false`
- `verified: false`

The associated visual cross-check records partial/context support for candidates 1, 2, 5, 11, 15, 18, and 26; ambiguity for 19 and 22; and no supplied matching contact-sheet frame for 27. The visual review explicitly approved **zero** candidates as verified or executable rules. These observations must remain outside the approved learner and signal engine.

## Real-video acceptance result

The Step 4 audit records that the representative 42-minute Quotex video processing run passed **10/10 processing-integrity/coverage checks**. This is an existing recorded result; this audit did not rerun the video.

That result validates pipeline processing coverage only. It does not validate Urdu transcription accuracy, semantic chart interpretation, strategy correctness, Binary Options market scope, signal accuracy, live provider readiness, or profitability. The repository explicitly says no further long-video processing run is currently required.

## Learning-system capability audit

Implemented and present on the reviewed branch:

- resumable, chunked uploads with integrity checks;
- durable processing jobs and stage checkpoints;
- chunked transcription with coverage manifests;
- timestamped chart-frame extraction and temporal speech/frame linking;
- candidate evidence retention and human review/decision history;
- fail-closed approval and explicit market-scope confirmation;
- a deterministic, read-only learner snapshot of already-approved records.

Not implemented / not proven:

1. The learner snapshot does not train a model or learn autonomously from new media.
2. Candidate extraction remains language-pattern/keyword based; it is not evidence-grounded multimodal understanding of Urdu audio plus chart sequences.
3. Temporal frame proximity is not proof that a frame semantically supports the spoken statement.
4. The current teacher-rule benchmark contains semantic summaries and an ASR diagnostic sample, but no reviewed verbatim transcript examples. The benchmark evaluator intentionally rejects that file as an invalid precision/recall dataset. No extractor precision, recall, or F1 claim is currently justified.
5. A full source-to-database identity link for this 42-minute lesson is absent from the preserved candidate rows.

These are capability/validation gaps, not reasons to weaken the existing evidence or market-scope safeguards. Do not auto-approve candidates to make the dashboard appear complete.

## CI evidence

The current base-branch head `69e033f93c8c9a00a055d4734a3c64a41e67f1c6` has a successful GitHub Actions Lesson Learning Tests run **1268**. The workflow completed its FFmpeg verification, compilation, and unit-test steps successfully. The workflow metadata available for this audit does not expose a reliable test count, so no count is claimed here.

## Required next actions

### Assistant-side work

- Keep all ten 42-minute observations pending and excluded from the approved learner.
- Do not generate synthetic verbatim benchmark rows from semantic summaries or ASR guesses.
- Do not claim full AI learning or strategy understanding from processing coverage or unit tests.
- Add a real multimodal candidate-generation component only after a suitable runtime/model is available and its outputs can be constrained to cited source audio spans and reviewed chart frames. The current Codespaces CPU/RAM limits and lack of a configured model/API credential mean this cannot honestly be marked implemented in this audit.

### Owner-side action needed later

One small Codespaces check is still needed to confirm the exact original video filename, source SHA-256, and corresponding database lesson/job ID against the artifact directory above. This check should be performed once; do not re-upload or reprocess the long video. The assistant should provide one exact command when this check is needed.

## Safety decision

**First-lesson processing acceptance: recorded as passed (10/10 integrity checks).**  
**Original uploaded-file identity: not yet independently verified.**  
**Teacher strategy semantic verification: pending.**  
**Approved/executable rules from this lesson: zero.**  
**Live signal generation: remains disabled until all independent provider, market-scope, and strategy gates pass.**

No raw media, audio, chart frames, credentials, or user-specific data are added to Git by this audit.
