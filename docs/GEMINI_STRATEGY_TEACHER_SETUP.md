# Gemini Teacher Strategy Understanding

## Purpose

This optional adapter analyzes synchronized teacher MP4 clips with their original audio and chart context. It creates evidence-grounded strategy hypotheses, not summaries, rule approvals, model fine-tuning, or live signals.

The adapter is deliberately separate from the media pipeline so lesson extraction remains usable without a provider key and existing clip artifacts can be analyzed later without reprocessing the source video.

## Provider and model

- Provider: Gemini Developer API through the official `google-genai` Python SDK.
- Default model: `gemini-3.8-flash`; override with `GEMINI_MODEL`. Google's current pricing page lists a Free Tier for Gemini 3.8 Flash, with free input/output tokens; account/project eligibility and quotas still apply.
- Video inputs include the MP4's audio track. The sidecar WAV remains preserved as source evidence.
- The adapter uploads one clip at a time, waits for processing, analyzes it, then best-effort deletes the temporary Gemini Files API upload. Google documents automatic expiry for uploaded files.
- Keep API keys in the Cloud Shell environment or a secret manager. Never commit a key, paste it into chat, or put it in a command that will be saved in shell history.

## Free-tier data notice

The user explicitly authorized analysis of public teacher-video clips with the Gemini free tier, understanding this condition: Google's Gemini API Additional Terms say unpaid-service prompts, uploaded files (including videos), and responses may be used to improve Google products and machine-learning technologies; human reviewers may read/annotate them. Do not send private, confidential, personal, or proprietary lesson material through the unpaid tier. Confirm AI Studio shows the project on Free Tier before use. Free-tier eligibility is account/project dependent; if it is unavailable, STOP. Do not enable billing or switch to paid usage because the user has not authorized any spending.

## Install and configure

From the repository root:

```bash
python3 -m pip install -r requirements-lesson-test.txt
export GEMINI_API_KEY='YOUR_KEY'
# Optional; the default is gemini-3.8-flash
export GEMINI_MODEL='gemini-3.8-flash'
```

Create the key in Google AI Studio. Do not commit it to Git. In Cloud Shell, prefer a protected environment variable or Secret Manager rather than a saved plaintext command.

## Analyze already-created clips

```bash
python3 scripts/analyze_strategy_clips.py PATH/TO/clip_index.json
```

The default output folder is `strategy_dossiers/` next to the clip index. Existing dossier files are skipped, so the command can be rerun after interrupted work. Each failed clip is reported separately. After analyzing the available clips, the CLI also builds `strategy_dossiers/strategy_episodes.json` from the saved per-clip dossiers. It reports missing clip IDs when analysis is partial. You can rebuild episodes alone with `python3 scripts/build_strategy_episodes.py strategy_dossiers --clip-index PATH/TO/clip_index.json`.

## Synthesize linked clips into one strategy explanation

After per-clip analysis and episode linking, run the episode-level synthesis:

```bash
python3 scripts/synthesize_strategy_episodes.py strategy_dossiers/strategy_episodes.json --output-dir strategy_episode_syntheses
```

Gemini organizes the linked clip claims into a coherent teaching explanation: what the strategy is, why/how it may work, required context, setup-recognition sequence, confirmation, direction, entry, expiry/timeframe, invalidation, no-trade conditions, exceptions, and examples. Every synthesized statement must cite stable episode claim IDs and identify whether it was teacher-stated, visually observed, cautiously inferred, or unknown.

Pre-detected conflicts must remain explicitly unresolved with both claim references. The synthesizer cannot delete source claims, invent missing rules, verify itself, or approve a strategy. Its output is an episode-level hypothesis for human review—not proof the AI has learned the strategy.

## Held-out chart application assessment

A dossier is only a hypothesis. First run the episode synthesis step above. To test whether the system can apply that synthesized strategy, prepare a separate JSON case set with human-reviewed answer labels. Each case must be marked `held_out` and `answer_key_reviewed: true`, use Live Binary Options chart evidence, include a valid source-video SHA-256 and source timestamps, and not overlap the timestamps used by the episode dossier. Include at least three cases for every scored axis.

The model must not see the answer key. Generate blind predictions first:

```bash
python3 scripts/predict_heldout_cases.py strategy_episode_syntheses/EPISODE_ID_synthesis.json held_out_cases.json --chart-root held_out_charts --output held_out_predictions.json
```

Then score those predictions against the human answer key:

```bash
python3 scripts/assess_strategy_application.py strategy_episode_syntheses/EPISODE_ID_synthesis.json held_out_cases.json held_out_predictions.json --output strategy_application_assessment.json
```

Each case needs human labels for setup recognition, entry timing, direction, invalidation, no-trade, and the episode claim IDs that support the correct reasoning. Chart paths are read only from the supplied chart directory. The scorer rejects missing fingerprints, overlapping source intervals, training examples, mismatched predictions, and citations outside the episode dossier.

Example held-out case structure (replace all labels and paths with independently reviewed data):

```json
{
  "case_id": "lesson1_holdout_001",
  "split": "held_out",
  "answer_key_reviewed": true,
  "rationale_reviewed": true,
  "rationale_accepted": true,
  "market_type": "binary_options_live",
  "chart_evidence": ["case_001/frame_01.jpg", "case_001/frame_02.jpg"],
  "source_video_sha256": "SHA256_OF_SOURCE_VIDEO",
  "source_start_seconds": 1800.0,
  "source_end_seconds": 1810.0,
  "allowed_evidence_refs": ["claim_0001", "claim_0004"],
  "expected": {
    "setup_recognition": true,
    "entry_timing": "after_confirmation",
    "direction": "CALL",
    "invalidation": "support_level_broken",
    "no_trade": false,
    "evidence_grounded_reasoning": ["claim_0001"]
  }
}
```

The `expected` object is the private human answer key. The blind Gemini command deliberately omits it from the prompt. After predictions are generated, a human must inspect each rationale and set `rationale_reviewed` and `rationale_accepted`; the reasoning axis receives no credit without that review. Keep held-out chart intervals separate from the source intervals used in the episode dossier.

The acceptance gate requires at least 80% accuracy on each axis and at least 90% on no-trade decisions. These are minimum software gates, not proof of profitability or live-signal readiness. The assessment output always keeps `approved_for_signal_engine=false`. Do not mark the strategy learned until the answer key is independently reviewed and the held-out assessment passes.

## What each dossier must capture

- Strategy identity and purpose.
- Required market context and prerequisites.
- Market behaviour and rationale.
- Chart setup and visual sequence.
- Direction and confirmations.
- Entry trigger and timing.
- Expiry and timeframe only when the teacher states them.
- Invalidation, failure, and no-trade conditions.
- Exceptions and variations.
- Positive/negative examples and unresolved questions.

Every claim must identify its provenance (`teacher_stated`, `visual_observation`, or `model_hypothesis`) and cite source-video timestamps linked to the clip. The adapter rejects claims whose source timestamps do not align with clip-relative timestamps.

## Safety and current limitations

- All model output is marked `evidence_grounded_hypothesis`, `needs_human_review=true`, `human_verified=false`, and `approved_for_signal_engine=false`.
- The adapter does not infer missing entry/expiry conditions or silently repair uncertain transcript words.
- Do not rely on generated content as financial/professional advice or send it directly to the signal engine; Google's terms warn against relying on generated content for financial or other professional advice.
- Clips are analyzed individually first, then conservatively linked into episode hypotheses. Links require a shared model strategy ID, an explicit continuation/episode ID, or strong strategy-name overlap within the same lesson. Weak transitive matches are not enough to merge a group. All claims and their clip/source timestamps are retained; possible contradictions are listed side by side and never auto-resolved.
- Episode linking is followed by a Gemini synthesis step that organizes claims into a coherent strategy explanation. It preserves source claim IDs, provenance, unknowns, and unresolved conflicts; it does not settle disagreements or prove understanding. Independent held-out chart assessment and integration into an approved learner context are still later stages.
- Passing this adapter does not mean the AI has learned the strategy. Learning is only claimed after the separate held-out application assessment passes.
- OTC is excluded; this workflow is scoped to Live Binary Options teacher lessons.
