# Step 4 — Build-First Video Learning Workflow

**Status:** Owner-approved direction; workflow definition  
**Branch:** `step-4-historical-backtesting`  
**Scope:** Personal, non-OTC Forex lesson-learning assistant. No live orders, broker connection, or real-money execution.

## Owner-approved approach

Build the complete video-to-learning workflow before asking the owner to perform a full end-to-end video acceptance test. Then upload one new lesson video, inspect what the bot actually produces, record every gap, fix the gaps, and repeat the focused checks.

The owner should not have to manually teach the bot every rule that can be recovered from the lesson media. The system should extract candidate knowledge from the full available lesson and request human clarification only where evidence is missing or ambiguous.

## Build sequence

1. **Inventory existing lesson evidence**
   - Identify which original lesson videos/audio are actually available, complete, partial, or missing.
   - Link every existing transcript, audio segment, chart frame, human-review note, and accepted observation to its source lesson.
   - Never describe a partial transcript or sampled frames as a complete video understanding.

2. **Complete video ingestion**
   - Accept a full lesson video and preserve its source identity.
   - Extract audio and timestamped transcript segments.
   - Extract timestamped chart frames/visual evidence across the lesson, not just a few arbitrary frames.
   - Track missing, failed, or low-confidence segments explicitly.

3. **Complete multimodal lesson understanding**
   - Relate teacher speech to chart frames using timestamps.
   - Identify market context, timeframe, candle/level references, setup descriptions, confirmations, invalidations, and outcomes when actually evidenced.
   - Keep speech-derived facts, visual observations, model interpretations, and human-confirmed facts distinguishable.

4. **Complete candidate-rule extraction**
   - Generate structured candidate rules from the whole available lesson.
   - Attach lesson ID, timestamps, transcript excerpts, relevant chart-frame references, and confidence/uncertainty.
   - Label each item `CONFIRMED_BY_EVIDENCE`, `NEEDS_HUMAN_REVIEW`, or `UNCLEAR`.
   - Do not turn an observation into an executable trading rule by guessing thresholds, entry, exit, expiry, stop, target, or risk semantics.

5. **Complete lesson memory and review workflow**
   - Store source-linked observations and rule versions without overwriting prior evidence.
   - Detect duplicates while preserving distinct examples and counterexamples.
   - Allow human approve/edit/reject decisions and retain the reason and source evidence.
   - Keep OTC excluded; distinguish normal Forex examples from any OTC-only teacher claims.

6. **Complete user-facing workflow**
   - Show processing status, missing evidence, candidate rules, source timestamps, and review decisions.
   - Make uncertainty visible. Do not report that the bot learned a rule unless the supporting evidence is available.
   - Keep the workflow usable without requiring the owner to manually run multiple technical steps.

7. **Internal checks during construction**
   - Run focused unit, integration, and safety checks as each component is built.
   - These checks are engineering safeguards, not the owner's final video acceptance test.
   - Do not defer all code validation until the end; catch broken components early.

8. **One-video end-to-end acceptance**
   - After the build is feature-complete, use one new, representative lesson video as the acceptance input.
   - Verify ingestion, transcript coverage, chart evidence, timestamp alignment, candidate rules, evidence links, uncertainty labels, and saved review records.
   - Compare output with the actual video; record every miss, hallucination, timing mismatch, or unsupported conclusion.

9. **Fix and re-check**
   - Turn each observed failure into a specific issue and a focused regression test.
   - Fix the cause, rerun the relevant checks, and rerun the video acceptance where needed.
   - Do not claim success merely because processing completed; the extracted knowledge must match the source evidence.

## Separate historical-backtesting gate

The one-video test validates the video-learning pipeline; it does **not** prove that a strategy is profitable or that historical backtesting is ready.

Historical backtesting remains a separate later workstream and stays blocked until:
- a historical Forex data source is legally approved and technically validated;
- data conventions and normalized candle schema are verified;
- at least one complete, human-approved rule and an explicit trade/instrument model exist.

No OTC, live execution, or real-money trading is permitted by this workflow. A successful video test does not authorize live trading.

## Current known constraints

- Step 3 contains three approved observations, not complete executable trading rules; Record 4 was rejected.
- Existing lesson evidence has known coverage limitations, including a recovered Lesson 2 audio with its final approximately 18 seconds unavailable and no claim of complete word-for-word transcript or exact full-video alignment.
- The accepted Step 3 baseline and existing user media must be preserved. Do not commit or push user-provided lesson media.
- Keep all Step 4 work isolated on `step-4-historical-backtesting`. Do not merge into `step-2-lesson-learning` or `main` without review and explicit approval.

## Acceptance outcome

The video-learning build is ready for owner acceptance only when the complete workflow can process one new video end-to-end and produce source-linked, timestamped, uncertainty-labelled candidate knowledge with an auditable review trail. Any gap found in that run must be documented and fixed before claiming acceptance.
