> **Current scope — 2026-12-10:** Live Binary Options only; OTC is excluded. Legacy Forex records remain excluded pending evidence-based re-review. No trusted platform quote/status provider or notification delivery channel is configured; therefore real live signal generation and automatic notifications remain disabled.
>
> **Step 4 safety fixes merged:** Pull request #5 was merged into `binary-options-live-market` as commit `f6d6088ec79514081264827e6b50e1001bee877c` on 2026-12-10. The merge-commit CI completed successfully: 452 unit tests passed. The PR head also passed the same 452-test suite before merge.
>
> **Implemented:** fail-closed malformed/incomplete evidence approval; source excerpts and finite timestamps retained/validated; explicit human-reviewed CALL/PUT direction persisted through database and UI; readiness checks require structured logic; evaluator entry price must match the latest validated candle close; upload sizes are capped at 4 GiB with streamed 1 MiB chunks; shared-token upload documentation corrected.
>
> **Acceptance limits:** The representative 42-minute Quotex video run completed 10/10 processing integrity/coverage checks. This confirms processing integrity only—not Urdu transcription accuracy, chart-semantic understanding, strategy correctness, live provider readiness, or profitability. No additional long video run is currently required.
>
> **Still intentionally disabled:** No trusted platform live quote/status provider or notification delivery channel is configured. Therefore real live signal generation and notifications remain disabled. OTC remains excluded; automatic order execution remains out of scope.

# Step 4 — Implementation Audit

**Status:** Code-side Step 4 safety work complete and merged.
**Integrated branch:** `binary-options-live-market`.
**Merge commit:** `f6d6088ec79514081264827e6b50e1001bee877c`.
**Validation:** 452/452 unit tests passed on both the PR head and merge commit; compilation step passed.
**Remaining operational dependency:** Trusted live platform data provider and notification delivery are not configured. Do not enable live signals until those providers are separately validated.

## Findings from the current branch

| Area | Existing implementation | Gap to close |
|---|---|---|
| Primary user upload UI | `main.py` is the current Streamlit entrypoint and now calls the restartable lesson job runner. | Streamlit's upload widget still buffers a selected file before processing. The resumable FastAPI upload interface remains a separate service; a unified large-file upload experience is still outstanding and must be designed independently of any hosting platform. |
| Chunked upload | `resumable_upload.py` now provides opaque sessions, idempotent chunk retries, chunk hashes, missing-part status, exact size checks, optional whole-file SHA-256, and atomic assembly. `upload_server.py` and its browser page now use these APIs; the page retains the session ID in browser storage, checks SHA-256 fingerprints for every previously received chunk against the reselected file before resuming, and resumes only verified missing chunks. Re-finalization also re-hashes the assembled output so same-size file tampering is detected. Its process endpoint now invokes the same durable Live Binary Options lesson job runner and returns a resumable Job ID. | Upload expiry and authenticated per-user ownership are not implemented; deployment must use trusted access controls and persistent writable storage. The owner’s Codespaces acceptance run passed the resumable processing integrity checks; authenticated ownership and a production-host deployment test remain outstanding. |
| Processing lifecycle | `lesson_job_runner.py` now runs the real pipeline through the durable SQLite stage ledger: inspect, audio extraction, transcription, frame extraction, evidence linking, candidate extraction, and lesson persistence. Stage outputs are stored as files/checkpoints; a displayed Job ID can be entered in the Streamlit UI to resume after reselecting the identical source video. Each job stores the original source video's SHA-256, and both the stored original and reselected file must match that creation-time fingerprint before a job can start or resume. Older jobs without a fingerprint are rejected for safe resume. Final database persistence uses a unique processing-job key to avoid duplicate lesson rows after interruption. | Needs runtime validation in the user's eventual local run environment. Missing/corrupt completed-stage artifacts currently stop safely rather than silently skipping work; recovery/repair UX can be improved further. |
| Audio transcription | `chunked_transcription.py` splits extracted audio into 60-second core intervals with 3-second contextual overlap, stores each completed transcript chunk atomically, binds checkpoints to the exact audio SHA-256 and settings, and verifies that every expected chunk is present before returning complete coverage. Midpoint ownership assigns overlap segments to one core chunk to avoid duplicate transcript entries. The job runner uses this stage and persists its manifest/counts. | Needs runtime validation with long Urdu teacher audio. Coverage confirms every audio interval was processed, not that Whisper understood every word correctly; transcript remains marked for human audio review. |
| Visual evidence | `visual_analyzer.extract_frames()` samples at the fixed 5-second baseline and additionally detects visual scene changes using downscaled grayscale frame differences. It records why each frame was sampled, fixed-interval and scene-change counts, the coverage basis, temporal gap diagnostics, and limitations; the job runner persists these in `frame_coverage.json`. The coverage flag now requires the full fixed-interval baseline across successfully decoded frames; adaptive-only extra frames cannot falsely satisfy it. Adaptive sampling can be disabled for legacy fixed-only behavior. | The coverage flag describes the sampling schedule over decoded frames, not proof that the decoder reached the true end of a damaged/partially readable source. Threshold-based scene detection can miss subtle changes or over-sample noisy transitions; it is not candle/chart interpretation. Threshold tuning and runtime review on representative Live Binary Options videos remain required. |
| Speech/frame linking | `_link_transcript_to_frames()` links frames within transcript spans or uses a nearest-frame fallback. `lesson_job_runner.py` writes `evidence_alignment.json` with counts for within-segment links, nearest-frame fallbacks, segments without frames, and absolute fallback-offset summaries. | Diagnostics measure temporal proximity only; they do not prove semantic/chart relevance. The Streamlit transcript-review page displays frame coverage and speech/frame alignment summaries with their limitations. |
| Candidate rules | `rule_extractor.py` extracts candidates using explicit language patterns and preserves repeated occurrences, source segment indexes, linked chart frames, and an explicit `source_segment` timestamp-precision label. The review UI warns that sentence-level timing is not exact. Candidate decisions now create append-only SQLite history snapshots for approved, duplicate, and rejected outcomes, retaining the original wording/evidence and any linked saved-rule ID; the Streamlit UI displays the latest 20 decisions. The resumable candidate-save path now also preserves the `source_segment` timestamp-precision label instead of dropping it. | Pattern matching is not full lesson understanding. Sentence-level timestamps still require manual alignment; candidates need stronger evidence-grounded multimodal analysis, uncertainty labels, and richer review/version comparison. |
| Learner pipeline | `learner_pipeline.py` builds a deterministic, read-only snapshot from already-approved knowledge. | It does not independently learn from new lesson media, train a model, or discover complete rules. A separate evidence-grounded candidate-generation stage is required; approvals must remain human-controlled. |
| Final user experience | `app.py` and `upload_server.py` expose basic upload/process flows. | A unified view still needs stronger candidate review history and clearer evidence-to-rule navigation. Processing progress and recoverable-job visibility are now present. |

## Build order

1. Harden upload sessions: safe opaque IDs, resumable chunk status, idempotent chunk writes, expected-size and checksum verification, atomic assembly, and collision-safe storage.
2. Add durable processing jobs and stage checkpoints so interrupted work can resume without silently losing completed stages.
3. Make audio processing chunk-aware and persist per-chunk completion, time ranges, failures, and coverage checks.
4. Improve chart-frame sampling with fixed-interval plus adaptive scene-change capture; retain timestamped frame metadata and extraction coverage diagnostics.
5. Add evidence-grounded speech/chart association with explicit exact/approximate/unknown alignment labels.
6. Build candidate-rule records with source lesson, transcript spans, chart-frame references, uncertainty state, and versioned human review.
7. Connect the stages through a clear UI with progress, recovery, and evidence review.
8. Run internal focused tests as each component is implemented.
9. Only after feature completion, run one new representative video as the owner's end-to-end acceptance test; fix every observed gap and repeat as required.

## Non-negotiable safeguards

- Preserve existing accepted Step 3 data and all user-provided lesson media. Never add raw videos, audio, extracted frames, provider datasets, or API keys to Git.
- Keep the project restricted to live Binary Options lesson learning; OTC examples must be labelled/excluded according to the existing market gate.
- Never convert a transcript keyword or an unverified chart interpretation into an approved trading rule.
- Every candidate must retain source evidence and uncertainty. Human approval remains explicit.
- No live orders, broker connection, alerts, or real-money execution.
- Historical backtesting is a separate later workstream. The existing provider/legal/data gate remains in force; one-video learning acceptance does not prove profitability or authorize backtesting.

## Current completion status

- [x] Existing upload, media-processing, candidate-extraction, learner-snapshot, and review code inspected.
- [x] Major gaps and implementation order recorded.
- [x] Resumable upload primitives added and wired into the `upload_server.py` browser upload route, including resume/status/finalize endpoints.
- [x] GitHub Actions passed after the upload API integration and syntax check (run 647).
- [x] Durable processing job/stage ledger implemented and tested, including a schema migration for the source SHA-256 fingerprint.
- [x] New and resumed jobs reject changed, substituted, or legacy-unfingerprinted source videos; regression tests cover original-file replacement and mismatched reselected files.
- [x] Real lesson stages orchestrated through durable checkpoints; Streamlit accepts a Job ID for recovery.
- [x] Final lesson database write keyed by processing job to prevent duplicate lesson rows on retry.
- [x] Per-chunk audio transcription checkpoints, exact-audio fingerprinting, overlap ownership, and complete chunk-coverage gate implemented.
- [ ] Runtime validation of long Urdu audio, boundary wording, and recovery after an interrupted transcription.
- [x] Timestamped frame sampling diagnostics, denser 5-second baseline sampling, and coverage gate implemented.
- [x] Adaptive scene-change frame capture implemented with configurable threshold/minimum gap and fixed-only fallback.
- [ ] Runtime validation and threshold tuning for brief chart changes/scene transitions.
- [x] Temporal evidence-linking diagnostics persisted for audit (semantic chart relevance is not inferred).
- [ ] Evidence-grounded multimodal candidate extraction.
- [x] Candidate decision history trail with append-only wording/evidence snapshots and saved-rule links.
- [x] Preserve timestamp-precision labels through resumable candidate persistence.
- [ ] Full candidate version comparison and evidence-grounded multimodal candidate extraction.
- [x] User-facing processing progress and recoverable-job UI.
- [x] Focused unit tests added for adaptive frame sampling and candidate review-history decisions.
- [x] Full internal regression and safety checks passed on commit `8efbf945117cfd0bc0ddeea736432c8a137f301b` (GitHub Actions run 724: compilation and unit tests succeeded).
- [x] Full CI after upload hardening passed on commit `b26cb110ef62ee3c1ac87e683a77c76379b786a9` (GitHub Actions run 731: compilation and unit tests succeeded), including completed-output SHA-256 verification, same-size tampering regression test, and browser-side verification of previously received chunk hashes.
- [x] Source-video fingerprint migration and resume validation passed GitHub Actions run 745 on commit `3ba3feef41be9af15e4023c8bcacdb5964e83a79` (294 unit tests passed).
- [x] Visual frame coverage baseline and its regression test passed GitHub Actions run 748 on commit `02e03b998514afe9888708f955a0f4ad4110d898`; Python compilation and all unit tests succeeded.
- [ ] Owner's one-video end-to-end acceptance test.

**Current conclusion:** The actual Streamlit lesson pipeline now runs through durable stage checkpoints and can resume using a Job ID plus the identical source video, verified against the SHA-256 fingerprint captured when the job was created. Final lesson persistence is idempotent by job ID. Audio transcription now resumes at completed 60-second chunks and refuses to proceed if any expected chunk is missing; this guarantees processing coverage, not transcript accuracy. The latest verified GitHub Actions run (731, commit `b26cb110ef62ee3c1ac87e683a77c76379b786a9`) passed compilation and unit tests. The source-video fingerprint migration and resume validation passed GitHub Actions run 745 (commit `3ba3feef41be9af15e4023c8bcacdb5964e83a79`): Python compilation and all unit tests succeeded. Follow-up upload-integrity safeguards verify the full SHA-256 of an already-finalized video before treating a retry as successful and compare hashes for all previously received chunks against the reselected browser file before resuming. GitHub Actions run 731 passed compilation and unit tests on the resulting code. The separate resumable FastAPI upload page is not yet unified with the main Streamlit uploader, which still buffers the selected file. Runtime validation and remaining visual evidence improvements are still required. The bot is not complete; do not call it complete until the acceptance criteria above are met.

## Follow-up static review — completed-job integrity

A further review of `lesson_job_runner.process_lesson_resumable()` found one recovery-integrity gap: when the job ledger says `completed`, the function returns success immediately after source-video fingerprint validation. It does not verify that the final `lesson_data.json` artifact still exists and is readable, nor that the referenced lesson record remains available in the lesson database. Therefore, deletion/corruption of final outputs after completion can produce a misleading “already completed” response. This does not cause a new lesson to be silently saved, but it weakens the reliability of the completion status.

**Fix implemented:** the completed-job fast path now requires a valid completed `save_lesson` stage, a deterministic job-scoped `lesson_data.json` artifact whose job and lesson IDs match the checkpoint, and a matching lesson row retrieved by `processing_job_id` from the lesson database. Missing, unreadable, corrupt, mismatched, or absent database results raise a clear integrity error instead of reporting success.

Regression tests were added for the valid case, missing artifact, corrupt JSON, artifact belonging to another job, missing database lesson, and mismatched database lesson ID.

**Review status:** code and regression tests committed. GitHub Actions Run 761 passed on commit `5301b8b3e546a7b9cdff47dadcac57156f14692b`: Python compilation passed and all 300 unit tests passed, including the six completed-job integrity regressions. Runtime validation and the owner's one-video acceptance test remain outstanding.

## Completed lesson artifact checksum

A further integrity gap was identified: matching the job ID and lesson ID does not detect later edits to an otherwise valid lesson_data.json. The save stage now records the artifact's SHA-256 digest in its durable stage output. Completed-job verification requires a lowercase 64-character digest, hashes the artifact in streaming 1 MiB blocks, and rejects missing, malformed, or mismatched checksums. This intentionally fails closed for older completed jobs that do not have a recorded digest.

Regression coverage includes a valid JSON artifact modified after completion, missing and malformed digest values, alongside the existing valid, missing-file, corrupt-file, wrong-job, and database mismatch cases.

**Verification:** GitHub Actions Run 766 passed on commit a9ebb3cb8287a97420589a63fcc2df8acab13795. Python compilation passed and all 303 unit tests passed. Runtime validation and the owner's one-video acceptance test remain outstanding.

## File-backed stage checkpoint integrity

A review found that a completed processing stage could be reused after its referenced transcript, frames, linked evidence, rule candidates, or extracted audio file had changed. The stage ledger previously retained file paths but did not bind those files to the completion checkpoint.

The stage runner now records a SHA-256 digest for each file referenced by a returned *_path field when the stage completes. Before reusing a completed stage, it verifies that every referenced file still exists and matches its recorded digest. Missing, changed, or legacy file-backed checkpoints without digests fail closed with a recovery error rather than being silently consumed. Stages that return metadata only do not require file digests.

Regression tests cover valid verification, changed files, missing files, legacy checkpoints without a digest, and metadata-only stages.

**Verification:** GitHub Actions Run 769 passed on commit 1c7d51d723396589e0cb59699815d2cde0d67f75. Python compilation passed and all 308 unit tests passed. Runtime validation and the owner's one-video acceptance test remain outstanding.

## Transcription manifest integrity

The completed-stage file seal originally covered keys ending in _path but missed the transcription stage's checkpoint_manifest field. The stage artifact collector now includes that manifest explicitly, so completed transcription reuse verifies both the aggregate transcript and its manifest. Regression tests cover a modified manifest and a missing manifest.

**Verification:** GitHub Actions Run 772 passed on commit 243fe20fa7336b73f9b545186c0571abc92d6ade. Python compilation passed and all 310 unit tests passed. Runtime validation and the owner's one-video acceptance test remain outstanding.

## Resumable upload manifest validation

The upload service now validates persisted session metadata before using it: session ID, sanitized filename, positive size and chunk size, mathematically consistent chunk count, optional expected SHA-256, received-chunk indices and digests, and status/completion metadata. Corrupt metadata now raises a controlled UploadError instead of leaking malformed values into upload status or finalization logic.

Regression tests cover inconsistent chunk counts, malformed chunk digests, and an invalid status type.

**Verification:** GitHub Actions Run 776 passed on commit 6eb03ad907d794885948cfb6f2fb3718c21a54b8. Python compilation passed and all 313 unit tests passed. Runtime validation and the owner's one-video acceptance test remain outstanding.

A further upload regression test tampers with an individual received chunk after upload and confirms finalization rejects it before publishing the assembled video. **Verification:** GitHub Actions Run 778 passed on commit 494f0981a450ab999e800d13f7ccbfd07d21915a; all 314 unit tests passed.

## Missing upload chunk recovery

Finalization now catches filesystem errors when a chunk recorded in the manifest is missing or unreadable and returns a controlled UploadError. It removes the partial assembly file and does not publish an incomplete video. Regression coverage verifies the failure is clean and leaves no final video or assembly artifact.

**Verification:** GitHub Actions Run 781 passed on commit 6c2df65b2c667fa8e781ecaabe67b511fb7bdf27. Python compilation passed and all 315 unit tests passed.

## Nested chart-image checkpoint integrity

The stage checkpoint hash previously protected the frames/linked-transcript JSON but did not independently protect image files referenced from those JSON records. The stage integrity helper now walks nested JSON path references, requires each referenced file to exist inside the current job's artifact directory, and stores/verifies its SHA-256 digest as part of the stage checkpoint. This covers extracted chart images referenced by frame, transcript-link, and candidate artifacts without allowing a nested path to escape the job directory.

Regression tests cover valid chart-image sealing, image modification after sealing, missing images, and path traversal outside the job directory.

**Verification:** GitHub Actions Run 784 passed on commit 35a76ba98c4554e3b8f177d17f1e824d0d9be04b. Python compilation passed and all 318 unit tests passed.

## Completed upload metadata consistency

Completed upload manifests now require a safe deterministic final filename, a valid final SHA-256, all expected chunk records, and consistency between the actual digest and any caller-declared expected digest. Regression tests verify that a tampered final path and a mismatched completed digest are rejected as corrupt metadata.

**Verification:** GitHub Actions Run 787 passed on commit 2b84286d51fd74065c02236cf71bf82adef00f9a. Python compilation passed and all 320 unit tests passed.

A follow-up boundary review tightened nested artifact containment: referenced chart images must now resolve inside the exact 32-character processing-job directory, not merely somewhere under the shared `lesson_output` parent. This prevents one job from referencing another job's frame files. Regression coverage includes cross-job path isolation.

**Verification:** GitHub Actions Run 792 passed on commit 3b42c91ade17464e35c4b53b3da6d77ceef7d79d. Python compilation passed and all 321 unit tests passed.

## Source identity validation for recovered lesson media

A static review found that the manual media-recovery path could attach extracted audio and chart frames from a different selected video to an existing lesson. The UI confirmation checkbox alone was not a source-identity check.

New lessons now persist the original video SHA-256 in their lesson artifact metadata (both the resumable pipeline and the legacy lesson processor). Before recovery, the selected video is hashed and must match that stored fingerprint. Missing fingerprints on older lessons fail closed with a clear message; no audio or frames are attached. Successful recovery preserves the original fingerprint. Regression tests cover matching source, mismatched source, and legacy lessons without fingerprints.

**Verification:** GitHub Actions Run 799 passed on commit `b080a8576ba82ebbd318b83c7498cbf22ec166f0`. Python compilation passed and all 324 unit tests passed.

## Live Binary Options-source confirmation boundary audit — December 8, 2026

A follow-up audit tightened the boundary between ordinary lesson metadata and records that may enter approved strategy knowledge:

- Strategy-record approval and retrieval require the source lesson to be explicitly confirmed as live Binary Options, not merely labelled `binary_options_live`.
- Relationship creation, approval, and retrieval require the relationship's source lesson and both parent strategy records' source lessons to carry the same explicit Live Binary Options confirmation.
- The learner dataset independently checks the confirmed-source fields for both knowledge records and relationships. Missing, false, or non-boolean confirmation is excluded.
- The upload processing API requires an explicit market-type value; it no longer silently defaults an omitted value to Live Binary Options.
- Unknown or unconfirmed legacy lesson metadata remains excluded from approved learning. OTC remains blocked.

**Verification:** GitHub Actions run 850 on commit `b7711db9859d5c266f0f03cf54f9c9f6ecc58449` completed successfully. Both the Python compilation step and the full lesson-learning unit-test step succeeded. The workflow response did not expose a reliable test count, so no count is claimed here.

**Remaining acceptance blockers:** runtime validation of long Urdu audio and interruption recovery; review of visual sampling on representative chart videos; evidence-grounded speech/chart interpretation beyond timestamp proximity and keyword patterns; complete candidate version comparison; unified large-file upload experience; and the owner's one-video end-to-end acceptance test. The three accepted Step 3 observations remain observation-only; there are zero backtest-eligible rules and zero approved trade models. Historical backtesting must remain blocked until its separate data, rule, and trade-model gates are satisfied.

## Visual frame provenance preservation — December 8, 2026

A review of speech/frame linking found that the linker retained only frame path and timestamp, dropping the visual sampler's metadata. This erased useful provenance about why a frame was captured (fixed interval or scene change) before the frame reached transcript and candidate evidence.

**Fix implemented:** linked frame evidence now preserves the original frame metadata while still sanitizing path/timestamp and adding the temporal match type and midpoint offset. A regression test verifies scene-change reason, score, and frame index survive linking.

**Verification:** GitHub Actions run 853 on commit `cc737fa62f9fe146dec0843102864545e9097493` completed successfully. Python compilation and the complete lesson-learning unit-test step both passed.

**Limitation:** preserving frame provenance does not interpret candle patterns or establish that a frame is semantically relevant to the spoken sentence. Current matching remains timestamp-based. Evidence-grounded visual interpretation and owner review are still required.

The candidate review UI now displays the preserved frame sampling reason and scene-change score when available. It also explicitly warns reviewers that timestamp-based association does not prove the chart supports the spoken rule. **Verification:** GitHub Actions run 855 on commit `00b41bb10132a4ed27c2cc579646d83020c673c6` completed successfully; Python compilation and all lesson-learning unit tests passed.

## Candidate-level visual evidence review gate — December 8, 2026

The Rule Review Queue previously required the lesson transcript to be checked against the original audio, but it did not require the reviewer to acknowledge linked chart frames. A candidate could therefore be approved even when its visual evidence had not been inspected.

**Fix implemented:**
- Candidate approval now checks, inside the database transaction and before creating or verifying any trading rule, whether the candidate has linked chart frames.
- If frames exist, approval requires the strict boolean human attestation `visual_evidence_reviewed=True`. A blocked attempt leaves the candidate pending and creates no trading rule.
- The review UI requires the reviewer to check every linked chart frame. If a linked image file is unavailable, approval stays disabled until source media is restored.
- If no chart frame is linked, the UI clearly says so; approval records `no_linked_chart_frames` rather than pretending visual review occurred.
- The attestation is preserved in both the candidate decision history snapshot and saved rule evidence.
- Regression tests cover blocked approval, no unintended rule insertion, successful visual acknowledgment, no-frame status, and persistence through saved evidence.

**Verification:** GitHub Actions run 866 on commit `32ac7a267c506076d56a6f1c944d24d5f7638748` completed successfully: Python compilation passed and **345 tests passed**.

**Limit:** this is a human review attestation, not automated chart understanding. It does not establish that a frame proves the rule, and it does not validate all automatic Strong-rule ingestion paths. Rule semantics and market outcomes still require separate validation.

The Candidate Review History panel now visibly reports whether original audio was checked and whether chart evidence was reviewed, unavailable, or not confirmed. **Verification:** GitHub Actions run 868 on commit `0bc07b11e1defd9eb83d525902b6e83e35f476db` passed compilation and all **345 tests**.

## Strategy and duplicate-rule approval audit — December 8, 2026

The chart-review gate is now applied consistently across the additional approval routes:

- **Strategy approval:** linked chart frames in the strategy source evidence require an explicit visual-review attestation. Malformed source-evidence structures fail closed. The record distinguishes original-audio review from a manually checked source excerpt.
- **Legacy direct rule approval:** the older `approve_review_rule` entry point now uses the same chart-review requirement; it can no longer bypass the newer review-queue gate.
- **Duplicate rules:** approving a new candidate or strategy must not silently verify an existing canonical rule whose earlier evidence includes chart frames that were never reviewed. The database now detects linked frames across the canonical rule's saved evidence and leaves that rule unverified in this case. The strategy and candidate history UI explicitly warns that the saved duplicate remains unverified.
- **Normal case:** a new rule with linked frames can still be approved after the reviewer checks those frames; a rule without linked chart frames records that no visual evidence was available.
- **Strong-rule ingestion:** strong rules continue to enter the library as unverified. Strategy interpretation approval does not promote a canonical rule when earlier linked chart evidence remains unchecked.

**Verification:** GitHub Actions run 879 on commit `ffe1b33ba6caa5586ea8b2f0f8849ccd77eea1e1` passed Python compilation and all **348 unit tests**.

**Remaining limitation:** the saved-rule library currently displays unverified rules and their evidence but does not yet provide a dedicated approval control to review every accumulated source occurrence and then verify the canonical rule. Such rules correctly remain unverified rather than being promoted through a duplicate shortcut.

## Saved-rule verification across all accumulated evidence — December 8, 2026

A remaining gap was that duplicate rules with older unreviewed evidence correctly stayed unverified, but the Saved Trading Rule Library had no direct way to review all accumulated source evidence and finish verification. Added a dedicated, fail-closed path:

- The library now exposes a verification control only for unverified saved rules.
- The database requires every saved evidence source to be explicitly confirmed Live Binary Options and its original audio to be marked reviewed.
- If any source occurrence has linked chart frames, the reviewer must acknowledge checking every linked frame across all lessons. The UI disables approval if any referenced frame file is unavailable.
- The verification function rechecks every source lesson and every evidence record inside the database transaction; it records the review attestation in each saved evidence snapshot before setting `verified=1`.
- Rules without linked chart frames can be verified after all source audio reviews; the evidence records that visual evidence was unavailable.
- The rule library now exposes each evidence source's market confirmation and transcript-review status to drive the gate.

**Verification:** GitHub Actions run 890 on commit `7f7279bb9b07730e9966a85032abba85621bfe6c` passed Python compilation and all **350 unit tests**.

**Limit:** this remains a human evidence-review workflow. It does not automatically interpret chart patterns, prove that a spoken rule matches the chart, or establish trading profitability.

### Final duplicate-evidence and frame-visibility refinements

- Duplicate approval paths now compare the exact frame paths reviewed for the current source against all previously saved canonical evidence. Previously reviewed older source frames are accepted only when their stored attestation is present; unchecked frames from other lessons keep the canonical rule unverified.
- Strategy approval can verify a new rule when its current source's full frame set was checked and all canonical source lessons have passed audio review. A duplicate strategy from another lesson cannot silently verify older unchecked chart evidence.
- The candidate review screen and Saved Trading Rule Library now display top-level linked frames as well as occurrence-level frames, so the reviewer can see the same frame set that the approval gate evaluates.
- Added regression coverage for same-source reviewed frames, duplicate rules with older unreviewed frames, and all-source audio/market metadata.

**Latest verification:** GitHub Actions run 899 on commit `c83df1991350ed748440d7b50a93d5e0af78c575` passed Python compilation and all **351 unit tests**.

## Background processing and immediate Job ID recovery — December 8, 2026

The resumable upload service previously ran the full lesson pipeline inside the HTTP request. If the browser or network disconnected before the response, the user might never receive the Job ID needed to resume. The service now:

- Creates or validates a durable processing job, schedules the pipeline as a FastAPI background task, and returns the Job ID immediately.
- Exposes `GET /api/jobs/{job_id}` with stage progress, attempts, errors, and lesson ID while deliberately omitting source paths and source hashes.
- Polls progress from the upload page and stores the Job ID in browser local storage so it survives a page reload.
- Tracks active workers in the server process. If the process restarts and a job remains queued/running without an active worker, the page identifies it as interrupted and enables the user to resume using the same original video and Job ID.
- Records failures that occur before a processing stage starts, so a job cannot remain queued forever after a startup/source-validation failure.
- Prevents duplicate scheduling of the same Job ID within the active server process.
- Keeps source fingerprint validation in the processing worker. When the selected video is the same path as the saved original, it hashes the large video only once during resume validation.

**Verification:** GitHub Actions run 911 on commit `206a5914136160c771545140a92b39210e490330` passed Python compilation and all **360 unit tests**, including new API/background-worker tests.

**Operational boundary:** this uses FastAPI in-process background tasks, not a separate durable task queue. A server restart interrupts the active worker; the saved Job ID and stage checkpoints allow the user to restart it safely. The upload service should run as a single Uvicorn worker because the duplicate-scheduling guard is process-local.

**Upload-page usability follow-up:** the Job ID field now explicitly instructs users to reselect the same original video when resuming. A dedicated “Start New Lesson / Clear Saved Job ID” control prevents a previously saved Job ID from being accidentally reused for a new lesson.

**Latest verification:** GitHub Actions run 915 on commit `e5654828f5311ea0fa2a8ec867fea805883882d7` passed Python compilation and all **361 unit tests**.

## Full lesson-runner orchestration and interruption regression tests — December 8, 2026

Added mocked end-to-end tests around the actual `process_lesson_resumable` orchestration:

- A complete synthetic lesson now exercises all seven persisted stages, creates audio/transcript/frame/evidence/candidate/lesson artifacts, and verifies that the final lesson JSON carries the Job ID and visual sampling provenance.
- A controlled interruption during frame extraction confirms that the failed stage is retried while completed video inspection, audio extraction, and transcription checkpoints are reused without repeating their expensive work.
- A resumed job preserves its original lesson name even if the browser form contains a different title.
- The job runner now lazy-loads the legacy lesson processor only when evidence linking begins, keeping the Whisper runtime out of orchestration imports and lightweight test startup.

**Verification:** GitHub Actions run 921 on commit `ccb269cea1273407d083ef5cb03a232e31da9078` passed Python compilation and all **363 unit tests**.

**Important boundary:** these are deterministic synthetic orchestration and recovery tests. They do not yet replace the required acceptance run using a real, representative teacher video, nor do they validate Urdu transcription accuracy or semantic chart interpretation.

### Failure-state consistency and wrong-source resume guard

- The orchestration layer now records job-level failure status for exceptions raised outside a stage, including completed-stage artifact verification failures and source-fingerprint rejection.
- Resuming with a different video is rejected before any saved checkpoint is reused, and the Job ID remains in a visible failed/recoverable state.
- Regression tests confirm a wrong reselected video does not continue the previous job.

**Historical verification:** GitHub Actions run 924 on commit `015470c5c9a79c6f2f0ee7bcaf0c144e8a5340c5` passed Python compilation and all **364 unit tests**.


## Resumable real-video acceptance harness — December 8, 2026

Added `scripts/smoke_test_resumable_lesson.py` as the owner-facing acceptance runner for the actual seven-stage restartable pipeline. Unlike the older `smoke_test_lesson.py`, which exercises the legacy non-resumable processor, this harness calls `process_lesson_resumable()` and checks the durable job ledger and final artifact integrity.

The harness runs in an isolated temporary working directory by default, so its SQLite databases, audio, extracted frames, and lesson artifacts do not mix with existing project data. An explicit `--keep-artifacts` option preserves the review package in the current workspace. It always labels the input as live Binary Options; it has no OTC option.

Checks include all seven completed stages, consistent job/lesson identity, non-empty extracted audio, valid timestamped transcript segments, completed audio-chunk coverage, existing timestamped chart frames, fixed-interval frame coverage, valid speech-to-frame references, persisted evidence-alignment diagnostics, and the completed lesson artifact/database integrity verifier.

The script deliberately does **not** score Urdu transcription accuracy, claim semantic chart understanding, or infer strategy profitability. Those require direct comparison with the original video and human review. The CI workflow now compiles this harness; compilation is not a substitute for running it against a real lesson. GitHub Actions run 930 on commit `6026fead6aa4efff681f70f3b20dcf12cd21d245` passed Python compilation (including this harness) and all **364 unit tests**.

**Acceptance status (updated December 8, 2026):** the owner has already uploaded a representative Quotex lesson video to the Codespaces `uploaded_videos` directory (about 42 minutes, about 92 MB, with Urdu and English audio streams) and confirmed the live Binary Options-only scope. The new upload page can select this existing Codespaces file directly, so another upload is not required. The full real-video run remains pending the owner's selection of the Urdu audio stream after the updated code is pulled and the server is restarted. No video or media artifact was added to Git.


### Acceptance harness self-tests — December 8, 2026

Added `tests/test_resumable_acceptance.py` to validate the harness's transcript and frame checks independently of expensive video processing. Five focused tests cover valid timestamped speech, blank text, out-of-range timestamps, boolean/non-finite timestamps, existing frame files, missing frame files, and out-of-range frame timestamps. The CI compile list includes the new test module; the normal unit-test discovery runs it with the rest of the suite.

These tests validate the acceptance checker itself. They do not replace the real-video acceptance run.


### Fractional-FPS frame-coverage correction — December 8, 2026

A final audit found a boundary mismatch: the sampler rounds `fps * interval` to an integer frame interval, while its expected fixed-sample count was derived from duration divided by the unrounded interval. At fractional frame rates such as 29.97 FPS, this could incorrectly mark a valid fixed-interval pass as incomplete near a sampling boundary.

The expected sample count now uses the actual rounded frame interval: the number of scheduled frame indices from zero through the last successfully decoded frame. Added a regression test using a 29.97 FPS, 150-frame clip with a five-second interval. This aligns the coverage calculation with the actual sampling algorithm; it does not claim the decoder reached the true end of a damaged source file.


### Real-video interruption/recovery acceptance mode

The real-video harness now also supports `--verify-resume`. It injects one controlled interruption at the frame-extraction stage after the actual video has been inspected, its audio extracted, and the Urdu transcription checkpoints completed. It then resumes using the same source file and Job ID, checking that the first three completed stages remain at one attempt and the interrupted frame stage completes on its second attempt. This exercises the actual durable job ledger and checkpoint reuse without requiring the owner to unplug a machine or interrupt a live process manually.

Suggested CLI acceptance command after inspecting the source video and selecting the correct audio track index (use the UI's Urdu track index; do not assume it is track 0):

```bash
python scripts/smoke_test_resumable_lesson.py "/path/to/lesson.mp4" --audio-track-index <urdu-track-index> --verify-resume --keep-artifacts
```

The run performs actual video/audio processing and can take time. The preserved artifacts allow review of transcript, frame coverage, evidence alignment, and extracted candidates. It still does not validate the semantic correctness of the transcript or strategy rules.


**Latest regression verification — December 8, 2026:** GitHub Actions run 940 on commit `09654e6960f72220b06ef841551efbb0ab6dd028` passed Python compilation and all **370 unit tests**, including the five acceptance-helper tests and the fractional-FPS boundary regression. The real-video acceptance run, including the optional controlled-interruption resume mode, remains pending owner action on the already-uploaded Codespaces video.


### Upload workflow handoff and current CI verification — December 8, 2026

The README now documents the distinction between the Streamlit application and
the separate FastAPI resumable-upload service, including the single-worker
requirement, port 8000 startup, same-file/Job-ID resume procedure, and the
limits of in-process background processing. It also documents the exact
real-video acceptance command using `--verify-resume --keep-artifacts`,
including the expected controlled interruption and the review artifacts to
inspect. No media file is required or included in this documentation change.

The minimal acceptance-test dependency file now pins the bundled
`imageio-ffmpeg==0.6.0` executable. GitHub Actions run 949 on commit
`2d4ce72b352271119fa7731b641b79da6bf0c267` passed FFmpeg executable
verification, Python compilation, and all **370 unit tests**. This is
code-level regression evidence only; it does not replace a real-video run.

**Current acceptance boundary:** code-side CI is green, but the project is not
declared end-to-end accepted. The real teacher-video test is still required
to evaluate actual Urdu transcription, chart-frame relevance, candidate
quality, and practical processing behavior. No merge has been performed.


### Upload service exposure boundary — December 8, 2026

A final operational security review confirmed that the FastAPI upload service
currently has no authentication or authorization layer. It binds to
0.0.0.0:8000 so a development environment can forward the port, but this
must not be interpreted as permission to expose the service publicly. The
README now explicitly instructs the owner to keep the forwarded port
private/restricted and not expose port 8000 directly to the internet. Anyone
who can reach the unauthenticated endpoint could submit uploads and request
processing. This is an owner-only development workflow, not a hardened public
multi-user service. Authentication and deployment hardening would be required
before any public exposure.

The real-video acceptance helper was also inspected: it uses a separate
working directory, validates actual transcript/frame artifacts and final
lesson integrity, and its optional resume mode injects one controlled failure
after transcription to check checkpoint reuse. Its pass status does not score
transcription accuracy or strategy semantics. No video is needed for this
code/documentation audit.


## Binary Options live-market scope correction — December 8, 2026

- The project scope is live Binary Options only. OTC is prohibited at ingestion, learning, retrieval, and signal gates.
- Existing Forex-labelled lessons and strategy records are legacy records; they are not silently relabelled or promoted into the Binary Options knowledge base.
- Live signal generation remains fail-closed until a trusted platform-compatible quote/status provider and a tested evaluator using human-approved teacher strategies are configured.
- Historical data remains deferred until the separately approved backtesting stage.
- Video ingestion requires explicit selection of the original video's audio stream; the chosen stream index is recorded with the lesson.


## Final live Binary Options scope CI check — December 8, 2026

- Branch: `binary-options-live-market`
- Commit: `1db0a4dea3c5bf4f692a2ff13f879db17eee26ab`
- GitHub Actions run: `48047455967`
- Result: Python compilation passed; all **389 unit tests passed**.
- Covered areas include live-only/non-OTC market validation, closed/unavailable status, market-open transition callbacks, evidence-backed signal gates, audio-stream parsing/selection, resumable lesson processing, and both Streamlit entrypoints.

## Still required before merge or any live-signal claim

1. Owner acceptance run on the already-uploaded 42-minute Quotex lesson, selecting the Urdu audio stream from the existing Codespaces video list.
2. Human review of the resulting Urdu transcript, chart frames, and candidate strategy evidence.
3. Selection and validation of a trusted, platform-compatible live quote/status provider. No provider is currently configured.
4. Connection of a polling service and owner-approved notification channel. The current market-open callback is not an active push-notification service.
5. A tested Binary Options strategy evaluator with explicit entry and expiry rules. The signal engine intentionally remains fail-closed until these are ready.

The pull request is open and mergeable, but **has not been merged**. The owner has authorised merge after the remaining acceptance and validation gates are complete.

## Real teacher-video processing update — December 9, 2026

This section supersedes the earlier December 8 note that the owner still needed to select the Urdu audio stream.

- The already-uploaded approximately 42-minute Quotex teacher lesson was processed successfully in Codespaces using the selected Urdu audio stream.
- Processing Job ID: `ccc61a9b11664a438dbd49b34f82cef8`.
- All seven processing stages completed: video inspection, audio extraction, transcription, frame extraction, evidence linking, candidate extraction, and lesson persistence.
- Saved transcript: 728 segments; detected language: Urdu.
- Saved visual evidence: 525 frame samples.
- Extracted strategy candidates: 27. Every candidate remains unverified and pending review.
- A separate review archive contains 10 mono 16 kHz WAV clips, each approximately 24–38 seconds. These clips are review material only; their presence does not mean the original audio has been human-verified.
- No candidate was promoted, no executable rule was created from this run, and no video/audio/review archive was committed to Git.

**Interpretation:** The real-video processing pipeline has completed successfully. This does not certify Urdu transcription accuracy, semantic chart understanding, teacher intent, rule correctness, or profitability. Human review of the source audio and corresponding chart frames remains required before any candidate can be approved. Keep all 27 candidates pending until that review is recorded.

## Live signal gate hardening — December 9, 2026

- Signal generation now rejects approved-strategy records unless their condition and action are explicitly parsed and non-empty, their source excerpt/timestamps are checked, and a positive expiry in seconds is explicitly recorded in the human-approved strategy.
- The evaluator's returned expiry must exactly match the strategy's approved expiry. A missing, malformed, or mismatched expiry returns `NO_SIGNAL`.
- Entry prices must be positive, finite numeric values. Extremely large integers that cannot be safely represented are rejected without crashing the gate.
- Quote validation also rejects invalid maximum-age settings, timezone-naive validation clocks, and non-finite/extreme OHLC inputs.
- Regression coverage: **395 unit tests passed** on commit `59e702868d977f520ecf4386f35e5a57321ec6f1`; both push run `48262540399` and pull-request run `48262552930` passed compilation and tests.

These checks are defensive gates only. No approved strategy, live provider, or production evaluator is configured; the bot continues to return `NO_SIGNAL` by default.

## Separate executable-signal approval and latest verification — December 9, 2026

Observation approval remains for learning/review only. The app now has a second, revocable signal-approval step. It requires the human to enter and attest the exact teacher wording, entry condition/action, and expiry; recheck every linked chart frame; and confirm that all linked frame files remain available. If a strategy links to a saved canonical trading rule, that rule must already be verified. The signal engine independently enforces these requirements, including the separate approval flags, before it can return CALL or PUT.

Live candle validation also requires timezone-aware, strictly increasing candle timestamps, a fresh latest candle, an approved 1/5/15-minute interval, positive finite OHLC values, and consistent high/low bounds. OTC remains rejected.

The previously supplied `strategy_audio_review.zip` was located and its contents inspected without another upload. It contains ten mono 16 kHz WAV clips for candidates 1, 2, 5, 11, 15, 18, 19, 22, 26, and 27 (approximately 24–38 seconds each). File metadata was checked; the audio content has not been independently transcribed or human-verified here. These clips remain review evidence, not approved strategy rules.

Latest code and documentation verification: **402 unit tests passed** on commit `e756b83c5566cb8387a88e387ec806aedda824c7` (push run `48264001988`). This verifies the automated suite only; it does not complete teacher-audio/chart review, select a live provider, or enable live signals.



## Latest resumable Binary Options teacher-video acceptance — December 10, 2026

The owner completed a second real-video acceptance run on the approximately 42-minute Quotex candlestick-psychology lesson using audio track index 0.

- Processing Job ID: `e95912a09c1c4441824dc99fdcfdeea4`.
- All seven durable processing stages completed.
- Acceptance harness: **10/10 integrity and coverage checks passed**.
- Video/audio duration: 2,533.00 / 2,533.06 seconds.
- Transcript: 733 timestamped segments; extracted chart frames: 525.
- Extracted rule items: 29 total — 1 strong candidate stored with `verified=0`, plus 28 review candidates. None is approved for signal generation by this test.
- Artifacts remain in the owner's Codespaces workspace under `resumable_lesson_acceptance_z8wfnjoo`; no video or media artifacts were committed.

**What this proves:** durable processing, transcript timestamp/coverage integrity, frame-file/timestamp integrity, evidence-link presence, and completed database/artifact integrity. It does not prove Urdu transcription accuracy, teacher-intent interpretation, chart semantics, candidate correctness, strategy profitability, or signal readiness. Audio and chart evidence still require human review.

**Current remaining blockers:** no trusted platform-specific live quote/status provider is configured; no teacher strategy has completed the separate signal-approval workflow; no production notification channel is configured. The Generate Signal UI therefore remains deliberately disabled and the signal engine remains fail-closed. The next project work is code-side review and tests; do not ask the owner to run another video test until a specific gap is demonstrated.


## Upload API access control — December 10, 2026

The resumable upload API previously had no authentication. It now fails closed unless the server has a high-entropy `TRADING_AI_UPLOAD_TOKEN` of at least 32 characters configured. Every API, job-status, upload, processing, and documentation route requires the matching `X-Upload-Token` header; comparison uses constant-time `hmac.compare_digest`. The static landing page contains no lesson data and prompts for the token; the browser keeps it in tab-scoped `sessionStorage` only and attaches it to API requests. A missing/short server token returns HTTP 503, and a missing/incorrect request token returns HTTP 401. The browser must be used over HTTPS or a trusted private Codespaces-forwarded port; do not expose the service publicly without TLS and secret management.

Regression coverage checks missing/short token rejection, mismatched token rejection, exact-match acceptance, tab-scoped browser token handling, and the actual middleware's 503/401/allow paths. GitHub Actions run 1202 on commit `37644ea1303ea8e1eb8a15615dfe5222ec1bf956` passed compilation and **450 unit tests**. The owner must set the same random token in the server environment and browser prompt before using the upload service; until then the API intentionally remains locked.
