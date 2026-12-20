> **Scope correction — 2026-12-08:** This document describes the earlier implementation under an incorrect Forex-only assumption. The current project is live Binary Options only; OTC is excluded. Any old Forex-labelled strategy records or conclusions are legacy evidence and must be re-reviewed before they can be considered for Binary Options. Do not use the historical Forex classification as current project guidance.

# Step 3 — AI Strategy Understanding

## Goal

Turn lesson-derived trading-rule candidates into a structured, evidence-backed strategy model that can represent how the teacher's concepts relate and when a rule may apply. This step prepares knowledge for later backtesting; it does not generate live trade signals or execute trades.

## Non-negotiable constraints

- Use normal Forex market lessons only; OTC examples are excluded from the strategy knowledge base.
- Preserve each rule's source lesson, transcript timestamps, and linked chart-frame evidence.
- Never turn an uncertain observation, missing condition, or unverified candidate into an approved rule by inference.
- Keep human review for ambiguous, conflicting, or incomplete rules.
- Do not claim profitability or accuracy from lesson examples. No live execution.
- Keep all work on this isolated branch; do not merge into the primary branch without explicit approval.

## Planned implementation

1. **Inspect and formalize the rule schema**
   - Represent a rule with its concept, market context, timeframe, condition, observation, action, confirmation, invalidation, and evidence.
   - Fields that the lesson does not establish remain unknown; they are not guessed.
   - Preserve the existing candidate/approval workflow and legacy database compatibility.

2. **Normalize strategy concepts**
   - Provide controlled concept labels for topics already present in teacher material, such as support/resistance, breakout/retest, gap filling, error candle, wick/body behavior, momentum, and higher-timeframe context.
   - Treat labels as classification metadata, not proof that the teacher's rule has been correctly understood.

3. **Represent relationships and context**
   - Link prerequisite, confirmation, continuation, invalidation, alternative, and contradiction relationships only when supported by explicit lesson evidence.
   - Preserve timeframe context (for example, 15-minute analysis and 1-minute entry) without assuming it applies universally.

4. **Add conservative validation**
   - Detect incomplete or contradictory structured rules and route them to Review.
   - Keep source evidence attached through normalization and relationship creation.
   - Avoid automatic approval based only on keyword matches.

5. **Verify**
   - Add focused unit tests for schema validation, concept normalization, relationships, missing/contradictory conditions, evidence preservation, and database compatibility.
   - Run the complete automated test suite in GitHub Actions.
   - Run a real lesson pipeline check locally when the user is ready.

## Step 3 exit criteria

- Structured strategy records can be created from approved lesson evidence.
- Conditions, actions, timeframe, confirmation, and invalidation are represented without inventing missing information.
- Relationships between rules retain traceable source evidence.
- Ambiguous or conflicting interpretations remain pending human review.
- Existing lesson ingestion and database behavior remain compatible.
- Automated tests pass.

- Confirmation tagging now checks explicit negation in English and Urdu so phrases such as “do not wait for confirmation” and “confirmation ضروری نہیں” are not mislabeled as positive confirmation requirements, while safety wording such as “do not enter before confirmation” remains a valid confirmation constraint. GitHub Actions passed module compilation and all 226 unit tests on commit `674e874` (2026-12-03).

## Explicitly out of scope

Historical backtesting, performance claims, live alerts, broker integration, and trade execution belong to later steps. Step 4 is Historical Backtesting.


## Current implementation notes

- The first strategy record layer tags explicit concepts such as error candle, gap direction/filling, breakout, retest, support/resistance, wick/body behavior, rejection, momentum, trend, reversal, continuation, buyer/seller pressure, retracement, inside-candle behavior, Marubozu candles, large-wick levels, and market flow. Hindi auto-caption spellings from the supplied teacher lesson are covered by regression tests.
- Explicit minute timeframes are retained with nearby analysis, entry, or confirmation roles when the wording supports them.
- Condition/action parsing is intentionally limited to clearly marked English and Urdu clauses. Unclear sentences remain unparsed rather than being split by guesswork.
- Historical note (superseded): the earlier Forex-labelled strategy records were kept pending human approval and OTC records were excluded. Under the current scope, Forex-source records remain review-only and cannot enter the live Binary Options learner or signal engine; only explicitly confirmed live Binary Options lessons can qualify.
- Relationships can be recorded only after both parent strategy records are approved; new links remain pending until reviewed. Rejected or OTC records cannot be linked.
- Relationship review displays the teacher-explanation transcript/chart evidence and the two parent records' source evidence. Approval is blocked if the relationship timestamps are missing or invalid.
- The Streamlit review flow supports strategy approval/rejection and explicit relationship mapping.
- Historical note (superseded): an earlier learner snapshot accepted approved Forex-labelled records. The current learner pipeline accepts only explicitly approved live Binary Options records; Forex-labelled legacy records are excluded and are never automatically converted. The current pipeline remains deterministic and read-only; it does not train a model. The dashboard shows approved patterns with original chart frames, source timestamps, and exact repeated-wording groups. Repeated wording is only a review aid; records are never merged or assumed to represent the same chart setup.
- Learner inclusion now additionally requires a finite, non-negative source time span with end greater than start. Approved-looking records without a usable source span are excluded rather than silently entering the learner snapshot; transcript-review and manually checked evidence routes both retain this traceability requirement.
- The read-only dashboard now gives these records a specific `missing_or_invalid_source_span` exclusion reason, instead of grouping them with general approval/evidence failures. GitHub Actions passed module compilation and all 210 unit tests on commit `93e50c0` (2026-12-03).
- Timeframe-role extraction is also covered for mixed Urdu/English lesson phrasing (for example, 15-minute analysis and 1-minute entry); when role words are absent, the role remains `unspecified`. GitHub Actions passed module compilation and all 212 unit tests on commit `3532115` (2026-12-03).
- Relationship evidence now uses the same strict source-span validator as strategy patterns. Regression tests cover missing, boolean, negative, non-finite, zero-duration, and oversized timestamps; GitHub Actions passed module compilation and all 213 unit tests on commit `96aea52` (2026-12-03).
- The approved-knowledge database retrieval boundary now independently rejects missing or invalid source spans before passing records to the learner. A regression test verifies malformed timing is excluded; GitHub Actions passed module compilation and all 214 unit tests on commit `ebf7ebf` (2026-12-03).
- GitHub Actions passed module compilation and all 210 unit tests on commit `5249ef5` (2026-12-03), including repeated-wording and timestamped-source-evidence regression tests. Transcript-derived Rule and Strategy approvals remain locked unless the source lesson is explicitly marked `reviewed_against_audio`; checked manual observations retain their separate evidence path.
- The earlier real teacher-video smoke test passed all 9 pipeline-integrity checks with explicit `--market-type forex`; it produced 24 transcript segments, 1 strategy candidate, 0 strong rules, and 1 review candidate. The transcript itself was poor/garbled, so these checks do not validate what the teacher actually said. The latest integrated code still needs the smoke test rerun after the user pulls the branch.
- Step 3 remains **in progress**, but the human-evidence gate has advanced: on 6 Dec 2026, the user confirmed listening to the complete available 303.5-second Lesson 2 recovered audio. The user had also individually listened to and confirmed the wording of three timestamped excerpts; these are now stored as human-labelled `rule_candidate` examples in `data/teacher_rule_benchmark.jsonl`. The 28 supplied chart frames have been reviewed. This establishes a small human reference set and confirms full-audio listening, but it does **not** mean every ASR word was checked against the recording. The original-video offset is still inferred, so exact end-to-end audio/chart synchronization remains unverified. Keep disputed phrases and incomplete rule parameters pending; do not approve executable rules from this evidence.
- Manual observation evidence now also checks the known source-video duration (derived from finite positive FPS and frame count): checked timestamps beyond the duration are rejected, while an endpoint exactly at the duration is accepted. Chart frames beyond that same known duration are ignored when attaching evidence. Older lessons without reliable duration metadata remain compatible. GitHub Actions passed module compilation and all 217 unit tests on commit `7caf1fac` (2026-12-03).

- Strategy-relationship approval now also checks the source lesson's known duration (finite positive FPS and frame count): evidence ending after the video is rejected, while an endpoint exactly at the duration remains valid. GitHub Actions passed module compilation and all 218 unit tests on commit `0b297e1c` (2026-12-03).
- Strategy-record approval now also checks its own source evidence against known source-video duration, rejecting timestamps beyond the recording while allowing an endpoint exactly at its duration. Regression coverage verifies both sides of this boundary. GitHub Actions passed module compilation and all 219 unit tests on commit `4ce2ab41` (2026-12-03).
- The approved learner retrieval boundary now rechecks known source-video duration at read time for both strategy records and relationships. If lesson metadata is corrected or changed after approval, evidence extending beyond the current recording is excluded from the learner snapshot. Older lessons without reliable duration metadata remain compatible. GitHub Actions passed module compilation and all 221 unit tests on commit `7f513b9f` (2026-12-03).
- Latest previously recorded integrated verification: GitHub Actions passed module compilation and all 226 unit tests on commit `f7dfb60` (2026-12-03). The same 226-test suite also passed locally in the user's Codespace. Automated tests do not establish transcript or strategy accuracy. Human listening and three excerpt-level reference annotations were added on 2026-12-06; precise audio/chart time alignment and a broader balanced benchmark remain outstanding.


- Human-review update (2026-12-06): the user confirmed listening to the entire available Lesson 2 recovered audio (303.5 seconds). Three focused excerpts previously reviewed by the user were added to the human reference benchmark with their original recovered-audio timestamps and chart-context notes. The missing final ~18 seconds remain intentionally out of scope. This update records listening and excerpt-level confirmation only; it does not claim a full word-for-word transcript correction or exact source-video timecode alignment. No database records or approval statuses were changed.

- Benchmark integrity update (2026-12-06): added `tests/test_teacher_rule_benchmark.py` to check JSONL parseability, required annotation fields, allowed labels, timestamp validity/source-duration bounds, and duplicate spans. GitHub Actions run 628 passed on commit `d95efed4` (2026-12-06). These are data-integrity checks only; the three-example set is still too small and lacks a paired, scored ASR-hypothesis/reference evaluation, so the formal ASR benchmark exit gate remains open.

- Annotation semantics clarification (2026-12-06): the three human-confirmed entries are semantic summaries of trading observations, not verbatim word-for-word transcript references. Their field is now `rule_summary`, and each explicitly declares `annotation_type: semantic_rule_summary` and `verbatim_transcript_reference: false`. Tests enforce this distinction so these annotations cannot be misused for WER/CER scoring. A genuine ASR benchmark still requires human-verified verbatim reference transcripts paired with model hypotheses from the same audio spans.

- ASR benchmark protocol (2026-12-06): `docs/ASR_BENCHMARK_PROTOCOL.md` now defines the required paired evidence: exact audio span, human-verified verbatim transcript, hypothesis from the same span, model/settings metadata, alignment checks, and separate WER/CER reporting. Semantic summaries, full-audio listening, and successful unit tests cannot satisfy this gate. The ASR benchmark remains **open** until at least one paired verbatim example is available.


- Final software/CI status update (2026-12-06): GitHub Actions run 635 passed module compilation and all 244 unit tests on branch `asr-provider-evaluation`, commit `2ebee7c1dd8832616820b385f48b99e00fd88530`. This confirms automated software checks only; it does not close the human-verified verbatim ASR, local integrated smoke-test, or live-database inspection gates listed in `docs/STEP_3_COMPLETION_READINESS.md`.

- Final local review update (2026-12-06): The user approved Records 1–3 as reviewed Forex observations, not executable trading rules. Record 4 remains rejected. The latest focused strategy-understanding tests passed 46/46, and the integrated smoke test passed all 9 checks. No profitability claim is made.
