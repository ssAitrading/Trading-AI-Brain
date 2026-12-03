# AI Learner Pipeline Design (Pre-Implementation)

## Status

Design only. This document does not implement model training, automatic rule discovery, alerts, backtesting, or trade execution. The signal engine must remain `NO TRADE`.

## Design objective

Turn the reviewed Forex knowledge already exposed by `get_approved_learning_context()` into a traceable, deterministic learning dataset. Every output item must be traceable to approved source records and checked lesson evidence. The pipeline must never promote a candidate or rewrite an approved rule.

## Proposed stages

1. **Read approved context**
   - Call only `lesson_database.get_approved_learning_context()`.
   - Reject an unexpected schema version, non-Forex market, or any context where `learning_enabled` is not exactly `False` during this design phase.
   - Never read pending dashboard queries, raw rule candidates, or unverified rule tables as learner input.

2. **Validate each knowledge record**
   - Require database status `approved`.
   - Require `human_verified is True`, `needs_human_review is False`, `market_type == "forex"`, and `eligible_for_strategy_learning is True`.
   - Require source lesson identity and a valid evidence route (audio-reviewed transcript or checked manual observation).
   - Preserve the original source text and evidence; do not repair or paraphrase it during validation.

3. **Normalize without changing meaning**
   - Normalize only safe comparison fields such as whitespace and case for duplicate detection.
   - Keep the original wording untouched.
   - Keep unknown condition, action, confirmation, invalidation, and timeframe values explicitly unknown.
   - Do not convert keywords into inferred trading instructions.

4. **Group explicit concepts**
   - Group only concept tags already extracted and stored on approved records.
   - A group is an index for retrieval, not a newly discovered strategy or an approval.
   - Keep every member's record ID, lesson ID, and evidence reference.

5. **Build the approved relationship graph**
   - Use only relationships returned in the approved context.
   - Preserve the exact relation type and source evidence.
   - Keep `contradicts` relationships visible as conflicts; never choose a winner automatically.
   - Do not create edges from shared keywords or proximity in a transcript.

6. **Produce an auditable dataset snapshot**
   - Include schema version, generation timestamp, source record IDs, source lesson IDs, evidence references, and validation outcomes.
   - Keep rejected/invalid items out of the learning dataset and record only a safe exclusion reason in diagnostics.
   - Do not write back to the lesson database.

7. **Human review before any future learning**
   - Present grouped patterns and conflicts for review with links to original lesson evidence.
   - Any future model training, embeddings, or automatic adaptation requires a separate design, dedicated tests, and explicit enablement approval.
   - Evaluation must use human-verified examples and must not treat ASR confidence as proof of correctness.

## Non-goals and hard boundaries

- No automatic approval, rule creation, rule editing, or relationship creation.
- No OTC learning.
- No live-market data ingestion or signal generation.
- No alerts, broker connection, order placement, or execution.
- No changes to `signal_engine.py`; it remains a `NO TRADE` placeholder.
- No training on pending, rejected, excluded, unknown-market, or unreviewed transcript material.

## Required tests before implementation

- Wrong or missing context schema fails closed.
- Non-Forex context fails closed.
- Pending, unverified, or needs-review records are excluded.
- Missing source identity or checked evidence is excluded.
- Unknown fields remain unknown after normalization.
- Duplicate normalization never overwrites original source text.
- Contradictory approved relationships are both retained and flagged for human review.
- Relationship endpoints must both refer to included approved knowledge records.
- Dataset generation does not mutate database rows or approval states.
- Repeated runs over identical input produce identical logical output (excluding generation timestamp).

## Implementation gate

Do not implement or enable the pipeline until the current approved-context API, evidence schema, and test fixtures have been reviewed together. Implement the validator and deterministic snapshot builder first; keep all model-training functionality out of that change.
