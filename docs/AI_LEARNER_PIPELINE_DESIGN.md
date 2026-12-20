# AI Learner Pipeline Design

## Current scope and status

The project is a **live Binary Options** teacher-learning and signal assistant. OTC is excluded. Forex-labelled legacy observations are not automatically converted into Binary Options knowledge.

The learner currently creates a deterministic, read-only snapshot of approved lesson records. It does not train a model, discover/approve rules automatically, or generate signals.

## Design objective

Turn only human-approved, evidence-checked live Binary Options lesson knowledge into a traceable dataset. Every output item must link to approved source records and reviewed source evidence. The pipeline must never promote a candidate or rewrite an approved rule.

## Required stages

1. Read only `lesson_database.get_approved_learning_context()`.
2. Require schema version 1, `market_type == "binary_options_live"`, and `learning_enabled is False`.
3. Exclude OTC, Forex legacy, unknown, pending, rejected, or otherwise unsupported records.
4. Require human approval, explicit eligibility, valid source lesson IDs, and timestamped source evidence.
5. Preserve the teacher's exact wording, explicit condition/action/confirmation/invalidation fields, concepts, timeframes, source excerpt, and chart-frame references.
6. Retain explicit contradictions for human review; never resolve them by guessing.
7. Produce a deterministic read-only snapshot.

## Safety boundaries

- No Forex or OTC data enters the live Binary Options learner.
- A completed ASR run is not proof of correct Urdu/English transcription.
- Human approval does not prove profitability or completeness of a trade model.
- Shared keywords or repeated wording do not prove two patterns are equivalent.
- No rule is executable unless its source evidence, Binary Options context, entry condition, direction, expiry, and required confirmations have been reviewed.
- No broker login, private session token, order execution, or automatic trade placement is part of this pipeline.

## Future signal-evaluation gate

Live signal evaluation requires all of the following:
- a trusted platform-compatible quote/status provider;
- explicit platform and instrument mapping;
- a fresh timestamped quote and confirmed open status;
- an explicit non-OTC instrument flag;
- a human-approved live Binary Options strategy with checked source evidence;
- a tested evaluator that returns CALL/PUT, entry price, and expiry.

If any requirement is missing, return `NO_SIGNAL`. Market-open notification requires a configured delivery adapter and polling service; the current code only exposes a market-open transition callback.

## Current implementation state

The approved-context retrieval and read-only snapshot are implemented. Training, provider integration, tested teacher-rule evaluation, and notification delivery remain disabled pending separate validation.
