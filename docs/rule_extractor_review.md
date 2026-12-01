# Rule Extractor Review and Next-Step Design

**Status:** The classifier remains a keyword heuristic pending a human-labeled benchmark from actual teacher examples. Recent safeguards route recognized negated/prohibitive instructions to manual Review rather than Strong. Candidates also retain source segment/sentence indexes and linked chart-frame references.

## Current behavior confirmed in `rule_extractor.py`

1. A sentence shorter than 15 characters is rejected.
2. A sentence is rejected unless it contains at least one configured trading keyword and one configured action keyword.
3. A conditional sentence is labeled `strong` only when it contains a configured condition and a clear trading instruction (for example, buy, sell, enter, exit, or wait). Broader observation verbs such as “watch/look” can produce `review`, but cannot by themselves promote a sentence to Strong. Recognized negation/prohibition terms also force `review` when the sentence otherwise looks relevant.
4. Candidate splitting depends on punctuation. Repeated sentence text is deduplicated, and the containing transcript segment's timestamps are retained.
5. Extracted candidates are marked `verified: False`.

## Main correctness risks

### 1. Keyword co-occurrence is not rule understanding

The Strong gate now distinguishes clear trading instructions from broad observation verbs. This reduces one known false-positive path, but remains a keyword heuristic rather than semantic understanding.

The classifier checks whether an action word and a condition word occur somewhere in the same sentence. It does not establish that the condition actually governs the action.

For example, a sentence can mention a trading condition in one clause and an unrelated instruction in another. The current classifier may still label it Strong. Strong therefore means only “matched the current keyword heuristic,” not “teacher rule verified.”

### 2. Important strategy statements can be missed

A teacher may describe a setup without using one of the configured action words, or may explain a chart visually. Such a sentence can be rejected even when it contains useful strategy information.

### 3. Punctuation and multilingual wording affect extraction

The splitter relies on punctuation such as periods and Urdu full stops. Missing punctuation can combine multiple ideas; ASR punctuation can split one idea incorrectly. Keyword matching also needs testing against real Urdu/Hindi transcript variants.

### 4. Negation handling is still approximate

The current safeguard recognizes a limited list of English, Urdu, and Hindi negation/prohibition terms. It does not fully understand grammar, scope, or double negatives. In Urdu/Hindi, short particles can serve different grammatical roles depending on context; for example, a conditional particle must not automatically be treated as a prohibition. Negation tests are regression safeguards, not proof of language understanding.

### 5. Candidate confidence can be misunderstood downstream

The database currently stores only Strong candidates automatically; Review candidates require explicit approval. Keep that safety gate. Do not treat the Strong label as teacher approval or proven trading validity.

## Recommended next design

Do not expand keyword lists or rewrite the classifier based on intuition. First build a small, human-labeled benchmark from actual teacher transcript excerpts.

Each benchmark example should contain:

- Exact transcript sentence or excerpt (preserve original wording).
- Video/source identifier and start/end timestamps.
- Human label: `rule_candidate`, `context_only`, `ambiguous`, or `not_rule`.
- Strategy topic, if known (support/resistance, breakout/retest, gap, momentum, continuation, or Candle Close in Candle).
- Evidence note explaining why the label was chosen.
- Whether chart/video-frame review is required.

Then evaluate precision and recall separately. In particular, measure false Strong classifications and missed genuine rule candidates. Only after examples are reviewed should classifier behavior or thresholds change.

## Proposed future candidate representation

Keep the original transcript text and timing immutable. Add separate metadata rather than rewriting the teacher's words:

- `candidate_type`: rule / context / ambiguous
- `strategy_topic`: controlled topic label or unknown
- `evidence_status`: transcript_only / visual_check_needed / human_reviewed
- `review_status`: pending / approved / rejected
- `review_note`: optional human explanation

The source indexes and `related_frames` references are now included in exported rule-candidate dictionaries. Repeated normalized rule text is grouped into one candidate while every occurrence keeps its own timestamps, source indexes, and chart-frame references; this avoids losing later examples during deduplication. These are exported candidate fields, not new database columns; the database continues to store the rule text and existing verification fields only. The classifier itself is unchanged. Review-confidence candidates are now persisted in an additive `rule_candidates` table with source lesson, occurrence timestamps, and chart-frame evidence. The Streamlit main screen provides an explicit pending-review queue; approval adds a verified trading rule, while rejection leaves it out of the trading-rules table. Existing databases receive the table through `CREATE TABLE IF NOT EXISTS` during initialization.

## Acceptance criteria before changing extraction logic

- Reviewed examples cover English, Urdu, Hindi, and mixed-language speech actually present in lessons.
- Tests include false-positive clauses, genuine rules without explicit condition words, punctuation-poor ASR, and duplicate excerpts.
- No unreviewed candidate is automatically treated as a verified rule.
- Existing Strong-only automatic save and Review approval safeguards remain intact.
- Changes are tested without running the full lesson pipeline or writing lesson artifacts.

## Scope boundary

This audit does not establish entry/exit rules, candle thresholds, signal direction, expiry, or profitability. The teacher's eight method headings and the first transcript are strategy-learning evidence, not executable trading instructions. Signal logic still requires multiple reviewed examples, explicit invalidation/risk rules, historical backtesting, and demo/paper validation.


## Human-labeled benchmark evaluator

A small evaluator is available at `scripts/evaluate_rule_benchmark.py`. It does not create labels or infer teacher intent; it only compares the current classifier with labels supplied after human review.

Create `data/teacher_rule_benchmark.jsonl` with one JSON object per reviewed excerpt. Required fields are `source`, `text`, and `label`. Optional fields are `start`, `end`, `topic`, `reason`, and `visual_review_required`. Preserve the exact transcript wording and use one of these labels:

- `rule_candidate`: a genuine strategy rule or actionable setup statement.
- `context_only`: relevant explanation or chart observation, but not a rule.
- `ambiguous`: transcript/audio/visual context is insufficient to decide.
- `not_rule`: unrelated conversation or content.

Run with:

```bash
python scripts/evaluate_rule_benchmark.py
```

The report measures candidate precision/recall/F1 on decided labels only. Ambiguous examples are excluded from those metrics but counted separately, especially if the classifier calls one Strong. Review the excerpts and labels before changing classifier keywords or thresholds. Do not populate the benchmark with paraphrases or invented teacher examples.
