# AI Learner Input Contract

## Current project scope

The only supported learning market is **live Binary Options**. OTC is prohibited. Forex-labelled records from the earlier implementation are legacy records and must not be relabelled or promoted without a fresh source-evidence review.

## Purpose

Provide one auditable, read-only boundary between human-approved teacher lesson knowledge and a future strategy evaluator. This contract does not train a model, alter stored knowledge, generate alerts, or execute trades.

## Entry point

```python
from lesson_database import get_approved_learning_context

context = get_approved_learning_context()
```

## Required invariants

1. `market_type` must equal `binary_options_live`.
2. OTC, Forex legacy, unknown-market, pending, rejected, and excluded records must never enter the learner input.
3. Every strategy must be human-approved, eligible, and linked to a source lesson.
4. Source evidence must retain exact excerpts, timestamps, and linked chart frames where available.
5. Transcript-derived knowledge remains blocked until checked against original audio. Manual observations require explicit checked evidence.
6. Relationships must be approved, evidence-checked, timestamp-valid, and connected to two currently approved live Binary Options parents.
7. The context is read-only. It cannot approve records, rewrite source evidence, or enable signals by itself.

## Signal boundary

A learner snapshot is not a trading signal. A separate tested evaluator must use an approved live Binary Options strategy and a fresh, platform-compatible, non-OTC live quote. The signal engine must return `NO_SIGNAL` whenever the live market is closed/unavailable, data is stale, strategy evidence is incomplete, or expiry/entry details are missing.

## Current state

The retrieval envelope is implemented and unit-tested. Automatic model training and live signal evaluation are not enabled. No trusted platform quote/status provider or notification delivery channel is configured yet.
