# Step 4 — Implementation Audit

**Status:** Initial code audit complete; implementation not yet accepted.
**Branch:** `step-4-historical-backtesting`
**Priority:** Build the complete video-to-learning workflow before the owner's one-video end-to-end acceptance test.

## Findings from the current branch

| Area | Existing implementation | Gap to close |
|---|---|---|
| User upload UI | `app.py` uses Streamlit's single-file uploader and writes the complete uploaded buffer to disk. | This is not a resumable large-file upload workflow; effective limits depend on the hosting/runtime configuration. |
| Chunked upload | `resumable_upload.py` now provides opaque sessions, idempotent chunk retries, chunk hashes, missing-part status, exact size checks, optional whole-file SHA-256, and atomic assembly. `upload_server.py` and its browser page now use these APIs; the page retains the session ID in browser storage and resumes missing chunks when the same file is reselected. | Upload expiry and authenticated per-user ownership are not implemented; deployment must use trusted access controls and persistent writable storage. The app still needs end-to-end runtime validation on the target host. |
| Processing lifecycle | `lesson_processor.process_lesson()` runs extraction, transcription, frame sampling, linking, rule extraction and persistence in one synchronous call. | No durable job state, stage checkpoints, restart/resume, per-stage progress, or controlled retry. A process interruption can force the full pipeline to run again. |
| Audio transcription | `transcription.py` produces timestamped Whisper segments and diagnostics. | Long audio is not yet managed by a durable job/checkpoint layer that records completed chunks and verifies complete time coverage before finalization. |
| Visual evidence | `visual_analyzer.extract_frames()` samples at a fixed interval (currently 10 seconds in the lesson processor). | Fixed sparse sampling can miss brief chart changes and teacher demonstrations. Need configurable, coverage-aware sampling and explicit frame extraction diagnostics; do not claim full visual understanding from sparse frames. |
| Speech/frame linking | `_link_transcript_to_frames()` links frames within transcript spans or uses a nearest-frame fallback. | Fallback links must remain visibly labelled as approximate; the system needs explicit alignment-quality diagnostics and must not imply that a nearby frame proves the spoken claim. |
| Candidate rules | `rule_extractor.py` extracts candidates using explicit language patterns. | Pattern matching is not full lesson understanding. Candidates need evidence spans, transcript excerpts, chart references, uncertainty labels, and a review trail. |
| Learner pipeline | `learner_pipeline.py` builds a deterministic, read-only snapshot from already-approved knowledge. | It does not independently learn from new lesson media, train a model, or discover complete rules. A separate evidence-grounded candidate-generation stage is required; approvals must remain human-controlled. |
| Final user experience | `app.py` and `upload_server.py` expose basic upload/process flows. | No unified lesson/job dashboard showing upload progress, processing stages, warnings, incomplete coverage, candidate rules, evidence, and review decisions. |

## Build order

1. Harden upload sessions: safe opaque IDs, resumable chunk status, idempotent chunk writes, expected-size and checksum verification, atomic assembly, and collision-safe storage.
2. Add durable processing jobs and stage checkpoints so interrupted work can resume without silently losing completed stages.
3. Make audio processing chunk-aware and persist per-chunk completion, time ranges, failures, and coverage checks.
4. Improve chart-frame sampling and retain timestamped frame metadata plus extraction coverage diagnostics.
5. Add evidence-grounded speech/chart association with explicit exact/approximate/unknown alignment labels.
6. Build candidate-rule records with source lesson, transcript spans, chart-frame references, uncertainty state, and versioned human review.
7. Connect the stages through a clear UI with progress, recovery, and evidence review.
8. Run internal focused tests as each component is implemented.
9. Only after feature completion, run one new representative video as the owner's end-to-end acceptance test; fix every observed gap and repeat as required.

## Non-negotiable safeguards

- Preserve existing accepted Step 3 data and all user-provided lesson media. Never add raw videos, audio, extracted frames, provider datasets, or API keys to Git.
- Keep the project restricted to normal Forex lesson learning; OTC examples must be labelled/excluded according to the existing market gate.
- Never convert a transcript keyword or an unverified chart interpretation into an approved trading rule.
- Every candidate must retain source evidence and uncertainty. Human approval remains explicit.
- No live orders, broker connection, alerts, or real-money execution.
- Historical backtesting is a separate later workstream. The existing provider/legal/data gate remains in force; one-video learning acceptance does not prove profitability or authorize backtesting.

## Current completion status

- [x] Existing upload, media-processing, candidate-extraction, learner-snapshot, and review code inspected.
- [x] Major gaps and implementation order recorded.
- [x] Resumable upload primitives added and wired into the `upload_server.py` browser upload route, including resume/status/finalize endpoints.
- [x] GitHub Actions passed after the upload API integration and syntax check (run 647).
- [ ] Durable processing jobs and restart checkpoints.
- [ ] Complete audio coverage and recovery.
- [ ] Coverage-aware chart-frame extraction.
- [ ] Evidence-grounded multimodal candidate extraction.
- [ ] Versioned candidate review and user-facing progress UI.
- [ ] Internal regression and safety checks.
- [ ] Owner's one-video end-to-end acceptance test.

**Current conclusion:** The repository contains useful foundations and the first resumable-upload component, but the new upload component is not yet connected to the upload UI and the bot is not complete. Do not call it complete until the acceptance criteria above are met.
