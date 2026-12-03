# AI Learner Input Contract

## Purpose

Provide one auditable, read-only boundary between reviewed lesson knowledge and any future learner component. This contract does not train a model, change stored knowledge, create alerts, or generate trades.

## Entry point

Use only:

```python
from lesson_database import get_approved_learning_context

context = get_approved_learning_context()
```

Do not feed a learner from generic review/dashboard queries such as `get_strategy_records()`, `get_trading_rules_with_evidence()`, or pending candidate lists.

## Envelope, version 1

- `schema_version`: integer contract version (currently `1`)
- `market_type`: always `"forex"`
- `knowledge`: records returned by `get_approved_strategy_knowledge()`
- `relationships`: records returned by `get_approved_strategy_relationships()`
- `learning_enabled`: always `false` until a separately reviewed implementation is approved

Knowledge records carry the structured `strategy`, database approval status, source lesson market classification, transcription review status, record ID, and creation metadata. Structured strategy fields retain only what the lesson explicitly supports; missing condition/action/confirmation/invalidation remain unknown or unparsed. Source evidence remains attached.

Relationship records carry the two parent strategy IDs, relation type, explicit relationship text, source lesson ID, checked transcript evidence, timestamps, and creation metadata.

## Required safety rules

1. Forex only. OTC, unknown-market, pending, rejected, and excluded records must never enter the learner input.
2. Knowledge must be human-verified and no longer marked as needing review; source lesson market type is rechecked at retrieval.
3. Relationships must be approved, evidence-checked, timestamp-valid, and connected to two currently approved and eligible Forex parents. Current parent lesson market classifications are rechecked.
4. Never infer missing trading conditions, actions, timeframes, confirmation, invalidation, or relationships from keywords alone.
5. Every learner pattern must retain a finite, non-negative source start/end span with end greater than start; preserve source lesson IDs, transcript excerpts, and linked chart-frame evidence. Approved records without a valid source span are excluded from the learner snapshot.
6. Treat the context as read-only. A learner must not write approvals, modify source records, enable itself, generate alerts, or connect to execution.
7. Confidence scores and ASR output are not proof of correctness. Transcript-derived knowledge remains blocked until its source audio has been reviewed; manually entered observations require explicitly checked evidence.
8. Any future training/learning implementation requires a separate design review, tests, and explicit enablement decision. Do not change `signal_engine.py`; it remains `NO TRADE`.

## Current state

The retrieval envelope exists and is covered by unit tests. It is an input contract only: no model training or automatic learning is active. Human review of real teacher audio/chart evidence remains necessary before knowledge can be approved.
