# Strategy Clip Understanding — Design Contract

## Goal

The teacher-learning system must build an evidence-grounded, testable understanding of a strategy. It must not treat a list of extracted candidate notes as learned strategy knowledge.

The system's primary learning unit is a **strategy lesson episode**: one or more timestamped source-video clips that together teach one coherent strategy. A strategy may be explained across several non-contiguous parts of the lesson.

## Evidence unit

Every clip must preserve synchronized references to the same source-video time range:

- Original video clip (not a re-encoded chart screenshot substituted for the video).
- Original audio excerpt from that exact interval.
- Transcript segments whose source timestamps overlap that interval; retain word/sentence timestamps when supplied by ASR.
- Chart frames sampled from the same interval, with original video timestamps and visible timestamp overlays.
- Source video fingerprint, source lesson/job ID, source market classification, and extraction settings.

Store source-relative start/end timestamps as the canonical timebase. Audio-local and clip-local offsets must be explicit and reversible. Never silently mix audio-relative and video-relative timestamps.

## Discovery and segmentation

1. Scan the complete lesson, not only already-selected candidates.
2. Generate broad, overlapping teaching windows using speech/transcript continuity, pauses, scene changes, and visual context. Candidate keywords may help rank review windows but must not be the sole discovery mechanism.
3. Expand boundaries to retain the teacher's setup, explanation, chart demonstration, entry/avoidance guidance, and immediate clarification.
4. Allow multiple clips to be linked to one strategy episode when the teacher returns to it later.
5. Preserve uncertain boundaries as pending review; do not invent exact start/end points.
6. Keep the existing 24 user-reviewed candidates as immutable evidence records. Do not overwrite, relabel, or discard them during migration.

## Strategy understanding record

A strategy dossier must be grounded in one or more evidence clips and keep these dimensions separate:

- Strategy identity and purpose.
- Market context and prerequisites (including live Binary Options scope; OTC excluded).
- Market behaviour / rationale the teacher explicitly explains.
- Chart setup and observable features.
- Directional bias and required confirmations.
- Entry trigger and timing.
- Expiry / timeframe guidance, only where the teacher states it.
- Invalidation, failure conditions, and no-trade conditions.
- Exceptions, variations, and relationships to other strategies.
- Positive examples, negative examples, and unresolved questions.
- Evidence references for every claim, including clip ID and source timestamps.

Unknown information must remain unknown. The system must distinguish teacher-stated facts, visual observations, machine hypotheses, and human-verified conclusions. It must not infer a CALL/PUT rule, expiry, or missing condition from a concept label.

## Learning versus note-taking

- Regex/keyword extraction is discovery metadata only; it is not proof of understanding.
- A generated summary or structured dossier is an intermediate hypothesis, not a learned/approved strategy.
- The learner must be able to explain why a setup qualifies, identify the sequence of conditions, and state when it must not trade.
- Any model/provider used for semantic or multimodal interpretation must be behind an explicit adapter. If no model is configured, the pipeline must report that understanding was not performed rather than pretending deterministic tags constitute learning.
- Learning records remain read-only to the signal engine until they pass evidence review and a separate strategy-application assessment.

## Assessment and acceptance

Test on examples not used to construct the strategy dossier. Include:

Held-out intervals must be disjoint from the **entire source clip intervals** used in the episode, not only narrower claim excerpts. Cases from the same source video must also have non-overlapping source intervals, and chart evidence references cannot be reused across cases. Each episode must retain one fingerprinted start/end span for every source clip; older episode artifacts without complete clip boundaries must be rebuilt before assessment. Clip spans and case intervals must use finite numeric timestamps (booleans are invalid), and every clip span must match the episode's source-video fingerprint.

- Valid setup examples.
- Near-miss and false-positive examples.
- Invalidated setups.
- No-trade / missing-confirmation cases.
- Timeframe and expiry distinctions where explicitly taught.
- Contradictory or ambiguous teacher statements.

Score setup recognition, entry timing, direction, invalidation/no-trade decisions, and evidence-grounded reasoning separately. A strategy is not accepted because the AI can repeat its description. It must apply the rules correctly to held-out examples and abstain when evidence is insufficient.

No test result establishes profitability. Passing learning tests does not enable live signals by itself.

## Pipeline integration contract

The resumable job should gain explicit, integrity-sealed stages for:

1. Build timestamped teaching windows and strategy clips.
2. Link transcript, original audio, and chart evidence to each clip.
3. Produce evidence-grounded per-clip strategy hypotheses through a configured multimodal model adapter.
4. Group related clips into strategy episodes (with uncertain links pending review).
5. Synthesize each episode into a coherent teaching explanation with stable source-claim citations, explicit unknowns, and unresolved conflicts.
6. Run blind held-out chart-application predictions and score them against an independently human-reviewed answer key.
7. Persist reviewable artifacts without auto-approving them.

Existing seven durable media-processing stages and their checkpoints must remain backward-compatible. New stages must be restartable and checksum-sealed. A failed semantic/model stage must not force audio extraction or transcription to rerun.

## Scope and safety

- Product: Binary Options signal assistant for supported Binary Options platforms only; normal live Forex currency pairs are underlying instruments, OTC excluded.
- Teacher-source market type must remain explicit. Forex-source lessons are review-only and must never be silently relabelled as Live Binary Options lessons.
- No broker execution or automatic order placement.
- No live signal until platform-compatible live quote/status, strategy approval, temporal evaluation, and end-to-end safety gates all pass.
- Preserve original source evidence and all existing user-reviewed records.
