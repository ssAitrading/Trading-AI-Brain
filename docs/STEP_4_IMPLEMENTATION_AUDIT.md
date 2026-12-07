# Step 4 — Implementation Audit

**Status:** Initial code audit complete; implementation not yet accepted.
**Branch:** `step-4-historical-backtesting`
**Priority:** Build the complete video-to-learning workflow before the owner's one-video end-to-end acceptance test.

## Findings from the current branch

## Deployment integration decision

The current repository starts Streamlit from `.replit` on port 5000 and the separate FastAPI upload service on port 8000. Replit's documented port guidance distinguishes workspace multi-port preview from published deployments: Autoscale deployments expose only the default public port, so a second public FastAPI port must not be assumed. The upload UI therefore cannot be considered integrated merely by starting both processes. Before changing the entrypoint, choose and validate a single-public-port design (for example, a same-origin reverse proxy that routes the existing Streamlit app and upload API) or a deployment target that explicitly supports the required routing. Preserve the current Streamlit app and its features; do not replace its entrypoint or alter deployment settings until the target deployment type and routing are confirmed.


| Area | Existing implementation | Gap to close |
|---|---|---|
| Primary user upload UI | `main.py` is the current Streamlit entrypoint and now calls the restartable lesson job runner. | Streamlit's upload widget still buffers a selected file before processing. The separate resumable FastAPI page is not yet routed into the deployed Streamlit entrypoint; true resumable large-file upload requires deployment integration. |
| Chunked upload | `resumable_upload.py` now provides opaque sessions, idempotent chunk retries, chunk hashes, missing-part status, exact size checks, optional whole-file SHA-256, and atomic assembly. `upload_server.py` and its browser page now use these APIs; the page retains the session ID in browser storage and resumes missing chunks when the same file is reselected. Its process endpoint now invokes the same durable Forex lesson job runner and returns a resumable Job ID. | Upload expiry and authenticated per-user ownership are not implemented; deployment must use trusted access controls and persistent writable storage. The app still needs end-to-end runtime validation on the target host. |
| Processing lifecycle | `lesson_job_runner.py` now runs the real pipeline through the durable SQLite stage ledger: inspect, audio extraction, transcription, frame extraction, evidence linking, candidate extraction, and lesson persistence. Stage outputs are stored as files/checkpoints; a displayed Job ID can be entered in the Streamlit UI to resume after reselecting the identical source video. Final database persistence uses a unique processing-job key to avoid duplicate lesson rows after interruption. | Needs runtime validation on the target host. Missing/corrupt completed-stage artifacts currently stop safely rather than silently skipping work; recovery/repair UX can be improved further. |
| Audio transcription | `chunked_transcription.py` splits extracted audio into 60-second core intervals with 3-second contextual overlap, stores each completed transcript chunk atomically, binds checkpoints to the exact audio SHA-256 and settings, and verifies that every expected chunk is present before returning complete coverage. Midpoint ownership assigns overlap segments to one core chunk to avoid duplicate transcript entries. The job runner uses this stage and persists its manifest/counts. | Needs runtime validation with long Urdu teacher audio. Coverage confirms every audio interval was processed, not that Whisper understood every word correctly; transcript remains marked for human audio review. |
| Visual evidence | `visual_analyzer.extract_frames()` now samples at a configurable fixed interval (5 seconds in the resumable job runner), returns timestamped frame metadata, and can report expected/actual sample counts, duration, maximum sample gap, and an explicit coverage status. The job runner requires and persists the diagnostics in `frame_coverage.json`. | Fixed-interval sampling can still miss brief chart changes between sampled frames. Coverage diagnostics confirm the sampling pass completed, not full chart understanding; adaptive scene-change sampling and runtime review remain future work. |
| Speech/frame linking | `_link_transcript_to_frames()` links frames within transcript spans or uses a nearest-frame fallback. `lesson_job_runner.py` now writes `evidence_alignment.json` with counts for within-segment links, nearest-frame fallbacks, segments without frames, and absolute fallback-offset summaries. | Diagnostics measure temporal proximity only; they do not prove semantic/chart relevance. The Streamlit transcript-review page now displays frame coverage and speech/frame alignment summaries with their limitations; adaptive visual capture remains outstanding. |
| Candidate rules | `rule_extractor.py` extracts candidates using explicit language patterns and preserves repeated occurrences, source segment indexes, linked chart frames, and an explicit `source_segment` timestamp-precision label. The review UI warns that sentence-level timing is not exact. | Pattern matching is not full lesson understanding. Sentence-level timestamps still require manual alignment; candidates need stronger evidence-grounded multimodal analysis, uncertainty labels, and a versioned review trail. |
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
- [x] Durable processing job/stage ledger implemented and tested.
- [x] Real lesson stages orchestrated through durable checkpoints; Streamlit accepts a Job ID for recovery.
- [x] Final lesson database write keyed by processing job to prevent duplicate lesson rows on retry.
- [x] Per-chunk audio transcription checkpoints, exact-audio fingerprinting, overlap ownership, and complete chunk-coverage gate implemented.
- [ ] Runtime validation of long Urdu audio, boundary wording, and recovery after an interrupted transcription.
- [x] Timestamped frame sampling diagnostics, denser 5-second baseline sampling, and coverage gate implemented.
- [ ] Runtime validation and adaptive capture of brief chart changes/scene transitions.
- [x] Temporal evidence-linking diagnostics persisted for audit (semantic chart relevance is not inferred).\n- [ ] Evidence-grounded multimodal candidate extraction.
- [ ] Versioned candidate review and user-facing processing progress UI.
- [ ] Internal regression and safety checks.
- [ ] Owner's one-video end-to-end acceptance test.

**Current conclusion:** The actual Streamlit lesson pipeline now runs through durable stage checkpoints and can resume using a Job ID plus the identical source video. Final lesson persistence is idempotent by job ID. Audio transcription now resumes at completed 60-second chunks and refuses to proceed if any expected chunk is missing; this guarantees processing coverage, not transcript accuracy. The separate resumable FastAPI upload page still requires deployment routing; the main Streamlit uploader still buffers the selected file. Runtime validation and remaining visual evidence improvements are still required. The bot is not complete; do not call it complete until the acceptance criteria above are met.
