# Teacher Rule Benchmark: Human Annotation Guide

## Purpose

Measure whether the lesson system finds genuine teacher strategy statements without treating ordinary chart commentary as a rule. This benchmark is a human-reviewed reference set, not a source of trading signals and not proof of profitability.

## What to collect

For every selected excerpt, preserve:

- The exact words from the transcript; do not paraphrase or silently repair ASR wording.
- The video identifier and the excerpt's start/end timestamps in seconds.
- Enough surrounding speech to understand the statement. Keep the central sentence in `text`; add context in the review note or a separate reviewed record when needed.
- Whether the chart/video frame must be checked to understand the statement.
- A short reason for the human label.

If the transcript wording is unclear, listen to the original audio. If meaning depends on a candle, wick, zone, gap, or chart movement, inspect the corresponding video frame. Do not resolve uncertainty by guessing.

## Labels

Use exactly one label per excerpt:

| Label | Use when |
|---|---|
| `rule_candidate` | The teacher is explaining a reusable trading condition, setup, instruction, restriction, or invalidation rule. It need not be a complete executable strategy. |
| `context_only` | The excerpt is relevant market/chart commentary, but does not state a reusable rule. |
| `ambiguous` | Audio, wording, grammar, or missing chart context prevents a reliable decision. |
| `not_rule` | The excerpt is unrelated conversation, housekeeping, or non-strategy material. |

A conditional observation may still be a `rule_candidate` if it expresses a repeatable condition the teacher uses to interpret the market. Do not label it a rule merely because it contains words such as support, candle, buy, sell, or wait.

## Sampling rules to reduce bias

1. Include examples the current extractor accepts and examples it rejects. Do not build the benchmark only from existing candidates.
2. Include direct instructions, conditional setups, chart observations, prohibitions, exceptions, failed setups, and ordinary conversation.
3. Include English, Urdu, Hindi, and mixed-language examples as they actually occur in the source.
4. Include different strategy topics: support/resistance, breakout/retest, gaps, momentum, continuation, wick/candle behavior, and Candle Close in Candle.
5. Avoid copying the same sentence repeatedly. Repeated occurrences may be recorded separately when the chart context or meaning differs.
6. Have a second person review uncertain labels where possible. Keep disagreements as `ambiguous` until resolved.

## JSONL record format

Add one JSON object per line to `data/teacher_rule_benchmark.jsonl`:

```json
{"source":"teacher-video-id","start":120.5,"end":126.0,"text":"Exact transcript excerpt here.","label":"ambiguous","topic":"breakout_retest","reason":"Chart context is needed to determine what the teacher means.","visual_review_required":true}
```

The sentence above is a format illustration only, not a real teacher example. Replace it with a verified excerpt before adding it to the benchmark. Do not commit invented examples as labeled data.

Allowed optional fields: `start`, `end`, `topic`, `reason`, and `visual_review_required`. Use `null` or omit a timestamp if it is unavailable. Use a short, consistent topic name; do not create a new topic just to fit an unclear excerpt.

## Evaluation and interpretation

Run:

```bash
python scripts/evaluate_rule_benchmark.py
```

- Precision and recall measure whether the extractor identifies human-labeled rule candidates.
- `strong_on_negative_examples` counts Strong classifications on excerpts labeled `context_only` or `not_rule`.
- `strong_on_ambiguous_examples` highlights Strong classifications where the human reviewer could not decide.
- Ambiguous examples are excluded from precision/recall; they must not be silently relabeled to improve scores.

A high score on a tiny or biased benchmark is not enough. Review individual mismatches, expand coverage, and keep the original examples unchanged when classifier code changes so before/after comparisons remain fair. Do not tune keywords to a handful of examples. No benchmark score establishes trading accuracy or profitability.
