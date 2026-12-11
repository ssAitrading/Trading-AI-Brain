> **Scope correction — 2026-12-08:** This recovery plan was written under the old Forex classification. The project is now live Binary Options only; OTC is excluded. Its earlier Forex-specific database/retrieval checks are historical, not current acceptance criteria. Legacy observations must be re-reviewed against the original source before any Binary Options eligibility.

# Step 3 Recovery Plan — Separate Strategy Understanding from ASR Quality

**Status:** implementation safeguards and review workflow are in place; final real-lesson evidence validation remains outstanding.  
**Latest implementation check (2026-12-03):** GitHub Actions passed module compilation and all 214 unit tests on commit `d472af1`. The approved-knowledge retrieval boundary now independently validates timestamped source evidence; strategy records and relationships both require traceable evidence. Manual observations, transcript review, Forex/OTC isolation, strategy records, and relationship mapping are implemented. This is not proof of ASR accuracy or a completed strategy-learning system; one teacher lesson still needs human source review.  
**Current working branch:** `asr-provider-evaluation`

## Problem confirmed in the current pipeline

The current lesson path is:

1. Extract the complete audio track.
2. Send the complete WAV to one Whisper call (`transcription.py`).
3. Link transcript segments to frames extracted every 10 seconds.
4. Run keyword/condition heuristics over transcript text (`rule_extractor.py`).
5. Build strategy records from those extracted text candidates (`strategy_understanding.py`).

The latest real-media run passed its storage, timestamp, frame-link, market-scope, and OTC-isolation checks, but its transcript was visibly unreliable. Those checks validate pipeline integrity, **not** whether the teacher's words were understood correctly. Therefore transcript-derived candidates must not be treated as a faithful representation of the lesson.

## Decision: two independent tracks

### Track A — Strategy Understanding (must not wait for perfect ASR)

Use teacher lesson material that has been manually supplied or reviewed as the source of strategy knowledge. For each lesson, preserve:

- lesson scope (Forex / OTC / unknown), topic, and applicable trend regime;
- each observation/hypothesis in plain language;
- explicit conditions, action/interpretation, confirmation, and invalidation where actually stated;
- source timestamp(s), transcript/caption excerpt, and relevant chart-frame reference(s), when available;
- ambiguity, exceptions, counterexamples, and confidence status;
- validation state: `observation`, `candidate`, `human_reviewed`, `tested`, `verified`.

Do not convert a paraphrased observation into a trade instruction unless the source explicitly supports that instruction. Keep the existing downtrend lesson hypotheses H1–H6 as **unverified observations**, not approved rules. Keep OTC excluded from Forex learning.

### Track B — Audio Transcription (quality improvement in parallel)

Do not repeatedly run full 37-minute comparisons on the Codespace CPU. First build a small, reproducible benchmark from a few teacher-audio clips with known reference wording:

- select short clips that cover clear Hindi/Hinglish speech, English trading terms, and difficult/noisy speech;
- record human-checked reference text for each clip;
- compare small-model language modes (forced Hindi, forced Urdu, auto) on the exact same clips;
- compare whole-clip transcription with short-window transcription only after the baseline is reproducible;
- if the local model remains materially inaccurate, evaluate a different ASR provider/model rather than endlessly tuning Whisper;
- store timestamps in original-video coordinates and test overlap deduplication before enabling chunking in production.

No model/prompt/language setting should be selected based on language probability or a visually plausible transcript alone. Choose it by comparison with the checked reference clips.


#### Interim Codespace experiment — 2026-12-02

Two 20-second clips from the same lesson were tested with faster-whisper Medium, forced Urdu, CPU int8:

| Clip | Beam size | Observed processing time |
|---|---:|---:|
| 160–180 sec | 5 | Not recorded |
| 160–180 sec | 1 | 99.5 sec |
| 60–80 sec | 5 | 142.9 sec |
| 60–80 sec | 1 | 28.6 sec |
| 60–80 sec | 1, `cpu_threads=2` | 28.8 sec |

Beam 1 output was readable in places and included plausible teacher instructions (wait for a strong candle, require two or three confirmations), but no human-checked reference transcript exists for either clip. The runs also show highly variable timing, so these measurements do **not** establish a reliable speedup or accuracy improvement. Explicitly setting two CPU threads did not improve the second clip's observed time.

**Interim conclusion:** Medium/Urdu/Beam 1 is a candidate for further evaluation only. Production defaults were subsequently changed from Hindi to Urdu (`small` / Urdu / beam 5) because the teacher's speech was being emitted in Devanagari under the Hindi setting. A forced-Urdu run on the existing five-minute lesson audio produced 69 segments in Urdu script, but the wording still contained substantial recognition errors and unrelated text. This script improvement is not an accuracy benchmark and does not authorize automatic rule extraction. The existing `TRADING_AI_WHISPER_LANGUAGE`, `TRADING_AI_WHISPER_MODEL`, and `TRADING_AI_WHISPER_BEAM_SIZE` overrides allow controlled tests. Next benchmark step: obtain a human-checked reference transcript for selected clips and score alternatives against it; avoid more unlabelled timing-only runs.

## Additional approval gate — 2026-12-02

A code review found that both the legacy Rule Review action and the newer Strategy Review action could promote transcript-derived content even while the source lesson was marked `needs_audio_review`. This has now been closed fail-safe:

- Rule candidates cannot be approved into verified trading rules unless their source lesson is explicitly Forex and has `transcription_review_status: reviewed_against_audio`; OTC and unknown-market candidates are rejected at the database boundary even if audio was checked.
- Strategy records require either that same explicit transcript-review state or a checked manual-observation evidence record.
- The Transcript Quality Review panel now plays the saved original extracted audio beside the timestamped transcript and provides an explicit confirmation control. It can set `reviewed_against_audio` only after the user confirms listening and checking the transcript.
- The UI disables the corresponding approval actions when the evidence gate is not met.
- Missing/legacy review status is treated as unreviewed, not implicitly trusted.
- A regression test covers both approval paths.

This prevents unreviewed ASR text from becoming verified knowledge. It does not solve transcript accuracy, and a human must still check the original recording before providing usable strategy observations.

## Additional relationship evidence gate — 2026-12-02

Strategy relationship persistence now requires all of the following at the database boundary:
- the source lesson exists and is explicitly classified as Forex;
- the relationship evidence contains a non-empty checked source excerpt;
- the evidence includes the explicit `evidence_checked: true` attestation;
- both parent strategy records already have approved status.

The relationship form records the checked-evidence attestation. OTC/unknown lessons and unchecked excerpts cannot create a relationship, even if the caller bypasses the UI. Regression tests cover these rejection paths.
## Safety gates

1. Poor or uncertain ASR text is marked `needs_audio_review`; it must not silently become a strategy rule.
2. Keyword matches are discovery hints only. They are not proof that a teacher stated a condition or action.
3. No automatic Strong promotion from an unverified transcript.
4. Preserve the original transcript and diagnostics; never overwrite source evidence with corrected/paraphrased text.
5. Keep teacher claims such as “100%” / “sure shot” as attributed claims, never as measured probabilities or stake-sizing instructions.
6. Preserve contradictions: e.g. gaps do not always fill immediately; a candle closing inside another candle is not a standalone signal; levels can become inactive during strong flow.

## Step 3 completion criteria

Step 3 can be considered functionally complete only when all of the following hold:

- a lesson can be represented as structured observations/hypotheses even if its ASR transcript is poor;
- every observation retains provenance and explicit market scope;
- ambiguous, contradictory, or unsupported statements remain pending review;
- concept/timeframe/condition parsing does not invent missing details;
- Forex and OTC records remain isolated;
- the review interface exposes source evidence and validation state;
- unit tests cover these behaviors and the real-media smoke test checks integrity separately from transcription quality;
- at least one lesson's structured understanding has been checked against the teacher-provided source material.

## Immediate implementation order

1. Add a structured, provenance-preserving lesson-observation input path that does not depend on Whisper candidates.
2. Add an explicit transcript quality/review state; distinguish “pipeline succeeded” from “transcript understood”.
3. Update the review UI and tests to display/review both manually checked observations and ASR-derived candidates without conflating them.
4. Build the small audio benchmark and use its results to decide whether to keep/tune Whisper or replace it.
5. Run one end-to-end check per track; do not rerun expensive full-video experiments for every code change.

**Not in scope:** trade execution, live alerts, backtesting, or promoting these lesson hypotheses to verified trading rules.

## Manual observation evidence workflow — 2026-12-02

The manual observation form now selects the source lesson before opening the form and plays that exact lesson's saved extracted audio beside the entry fields. When the reviewer marks evidence as checked, both start and end timestamps are required by the UI. This reduces the risk of recording an observation against a different lesson or approving an untimestamped recollection. The database still retains its validation and Forex/OTC safeguards; a human-reviewed observation is not a profitability claim.

## Timestamp-linked chart evidence — 2026-12-02

Manual observations now attach chart frames from the selected lesson when frame timestamps fall inside the checked observation interval. If no frame falls inside, the nearest valid frame is attached only when it is within five seconds of the interval midpoint. Invalid frame metadata is ignored. Tests cover interval matching and the bounded nearest-frame fallback. These links provide visual context; the reviewer must still verify the chart and spoken explanation together.
