> **Scope update — 2026-12-08:** This provider evaluation records historical implementation findings from the former Forex-labelled branch. The current project is live Binary Options only; OTC is excluded. Its old Forex eligibility statements are superseded by the current `binary_options_live` gates. ASR comparisons remain useful as transcription evidence, but they do not establish strategy correctness or market eligibility.

# ASR Provider Evaluation (Urdu-English Trading Lessons)

Status: evaluation only. The existing Faster-Whisper pipeline and lesson database are unchanged.

## Problem statement

The current Faster-Whisper `small` + forced Urdu pipeline produces unusable Urdu-English mixed-language transcripts on real teacher audio. Repeating the same Whisper parameter experiments is not an acceptable next step. A replacement must be judged on the same original audio, not on plausibility of the resulting text.

## Candidates

### 1. AssemblyAI — AssemblyAI-STT-3.7 (new first-choice test)

- Officially supports Urdu and English among 32 languages and says the pre-recorded model handles native mid-sentence code-switching.
- For a known Urdu-English lesson, use `speech_models=["assemblyai-stt-3-7"]` and `language_codes=["ur","en"]`. These codes constrain the model to the languages expected in the recording; do not combine `language_codes` with `language_detection`.
- It accepts a local audio file through its Python SDK; the SDK uploads the file, submits the job, and waits for the transcript. No Google Cloud Storage bucket is required.
- Official pricing: USD 0.21/hour of audio. A 303.46-second lesson is about USD 0.0177 at list price. The official free tier currently allows up to 185 hours of pre-recorded transcription, with no credit card required; check the account dashboard before use.
- Vendor-published code-switching benchmarks are promising, but the reported pairwise benchmark examples do not specifically establish Urdu-English accuracy. The teacher's real recording must decide.
- Official references:
  - https://www.assemblyai.com/blog/assemblyai-stt-3-7-research
  - https://www.assemblyai.com/blog/multilingual-speech-to-text-api
  - https://www.assemblyai.com/products/speech-to-text
  - https://www.assemblyai.com/pricing

Assessment: best practical first test found so far: explicit Urdu-English support, native code-switching, local-file SDK flow, and a no-card free tier. Still experimental until compared with the actual teacher audio.

### 2. Speechmatics — Melia 1 (strong alternative test)

- Melia 1 is designed for multilingual/code-switched speech and supports Urdu and English.
- Its batch API accepts `model: "melia-1"` and `language: "multi"`; optional language hints `["ur", "en"]` guide the recognizer.
- JSON-v2 output includes word-level start/end times, confidence, and per-word language labels.
- The official pricing page should be checked in the Speechmatics account before use; do not assume a free-credit offer or final charge from public marketing alone.
- Official sources:
  - https://docs.speechmatics.com/api-ref/batch/create-a-new-job
  - https://docs.speechmatics.com/speech-to-text/batch/output
  - https://docs.speechmatics.com/speech-to-text/languages
  - https://docs.speechmatics.com/get-started/authentication
  - https://www.speechmatics.com/pricing

Assessment: strong second candidate because its multilingual output can show which language it assigned to each word. Its published capabilities do not establish accuracy on this teacher's Pakistani Urdu-English accent; the real recording decides.

### 3. Google Cloud Speech-to-Text V2 — Chirp 2

- Official language table explicitly lists Urdu (Pakistan), `ur-PK`, with `chirp_2` in `asia-southeast1`.
- Chirp 2 supports synchronous `Recognize` for short audio under 60 seconds and `BatchRecognize` for long recordings (1 minute to 8 hours).
- A short local-file recognition test (under 60 seconds and 10 MB) does not need Cloud Storage. A full 303-second batch job requires a Google Cloud Storage input URI.
- The Chirp 2 model page currently labels its regional availability `Private GA`; access may be restricted and must be checked before implementation.
- Google lists V2 standard recognition at USD 0.016/minute and dynamic batch at USD 0.003/minute; confirm which rate applies to the selected Chirp 2 configuration and any storage charges before running a test.
- Official references:
  - https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
  - https://docs.cloud.google.com/speech-to-text/docs/models/chirp-2
  - https://docs.cloud.google.com/speech-to-text/docs/sync-recognize
  - https://cloud.google.com/speech-to-text/pricing

Assessment: strong documented Urdu-Pakistan alternative, but the Private GA access gate and longer-file storage setup make it third choice for now.

### 4. OpenAI Audio Transcriptions — `gpt-transcribe`

- Current recommended file-transcription model in the OpenAI API docs.
- Supports prompt, keyword hints, and multiple language hints for multilingual/code-switching audio.
- File upload limit is 25 MB; the recovered 16 kHz mono WAV for the 303-second lesson must be checked for actual size before upload.
- The current guide does not explicitly list Urdu in its supported-language text. Do not assume Urdu-English accuracy without a controlled test.
- Published rate: USD 0.0045/minute, about USD 0.023 for 5.06 minutes.
- Official references:
  - https://developers.openai.com/api/docs/guides/speech-to-text
  - https://developers.openai.com/api/docs/pricing

Assessment: low-cost fallback experiment, not yet a proven Urdu solution.

### 5. Urdu Sukhan ASR v1

- Specifically fine-tuned for Urdu, English, and Urdu-English code-switching; English terms are intended to remain in Latin script.
- Access is manually approved.
- Model and code are CC BY-NC 4.0 (non-commercial only); commercial use requires separate permission from the developer.
- Published tests are encouraging, but the model card notes limitations and says names are a weak point.
- Official references:
  - https://huggingface.co/Loudness-ai/urdu-sukhan-asr-v1
  - https://github.com/Loudness-ai/urdu-sukhan-asr

Assessment: linguistically promising, but not a safe default for a product that may later be commercial. Do not integrate until intended licensing is resolved and a representative teacher-audio test passes.

### 6. Deepgram — Nova-3 Urdu (current leading candidate; evaluation only)

- A dedicated evaluation script, `scripts/test_deepgram_nova3.py`, uses the `DEEPGRAM_API_KEY` environment variable and preserves separate transcript and JSON evidence.
- Urdu baseline and terminology-boosted runs were compared on the recovered 303-second Lesson 4 audio. Boosting used a focused list of trading terms.
- Lesson 4 results: baseline 930 words, average word confidence 0.916, 82 words below 0.70 and 23 below 0.50. Boosted: 913 words, average confidence 0.918, 79 below 0.70 and 19 below 0.50.
- The boosted configuration was also run on a separate Lesson 2 part 2 video (audio extracted locally): 878 words, average confidence 0.968, 27 below 0.70 and 8 below 0.50.
- The Lesson 2 transcript retained readable Urdu script and several trading concepts, but also contained an obvious unrelated hallucination (a hand-and-foot-cream phrase) and misrecognized terms. Confidence is not a correctness score.
- The comparison script `scripts/compare_deepgram_runs.py` reports confidence samples and rough English trading-term counts; those counts are diagnostic only, not accuracy metrics.
- Official references:
  - https://developers.deepgram.com/docs/models-languages-overview
  - https://developers.deepgram.com/docs/keyterm
  - https://developers.deepgram.com/docs/models-languages-overview

Assessment: best candidate tested so far across two separate lesson recordings, but not approved for production. A human-verified reference and review of Urdu meaning, technical terms, omissions, hallucinations, and timestamp alignment are still required.

## Test protocol (must be followed)

1. Preserve the original WAV and existing Faster-Whisper output.
2. AssemblyAI-STT-3.7 was tested on a clear 30-second excerpt and then on the full recovered Lesson 4 WAV. The isolated script is `scripts/test_assemblyai_stt37.py`; optional dependency is pinned in `requirements-asr-eval.txt`. It reads `ASSEMBLYAI_API_KEY` from the environment and writes separate transcript and JSON evidence files.
3. Speechmatics Melia-1 was tested on the same full recovered Lesson 4 WAV using `scripts/test_speechmatics_melia1.py`. The script reads `SPEECHMATICS_API_KEY` from the environment; it does not accept or store credentials in source code. Default outputs are `lesson_output/lesson4_full_speechmatics_melia1.txt` and `lesson_output/lesson4_full_speechmatics_melia1.json`.
4. Deepgram Nova-3 baseline and terminology-boosted runs were evaluated on Lesson 4; the boosted configuration was then tested on the separate Lesson 2 part 2 recording. User-provided output summaries are recorded above; raw audio/transcripts remain local evaluation artifacts and are not committed.
5. Install the isolated evaluation dependencies with `python -m pip install -r requirements-asr-eval.txt`.
6. Compare providers against a human-verified reference for:
   - Urdu words and sentence meaning;
   - English trading vocabulary (candle, wick, body, high/low, support/resistance, uptrend/downtrend, breakout, retest, gap);
   - omissions, hallucinations, repeated phrases, and timestamp alignment;
   - correct per-word language identification where available.
7. Keep raw transcript and provider/model/configuration metadata. Mark all machine output as requiring human review.
8. Do not auto-correct uncertain trading words into rules. Do not change database approval safeguards.
9. Do not change the production transcription default until a real-audio comparison demonstrates a clear improvement.

## Current decision

No provider is integrated into the production pipeline. Deepgram Nova-3 with terminology boosting is the leading evaluation candidate after tests on two separate lesson recordings. It produced more readable Urdu-script output and strong confidence values, but both transcripts still contain misrecognitions and apparent hallucinations; confidence alone cannot establish accuracy. AssemblyAI-STT-3.7 and Speechmatics Melia-1 were also tested on Lesson 4 and were not clearly better. Production transcription, lesson database behavior, and approval safeguards remain unchanged. All evaluation work stays isolated on `asr-provider-evaluation`; production code, lesson database, and source audio remain untouched.


## Rule-extraction safety audit

The current branch was inspected without changing production behavior:

- The lesson processor marks every newly processed ASR transcript as `needs_audio_review`.
- The extractor's `strong` label is a text-pattern classification, not proof that the ASR heard the teacher correctly.
- Strong candidates may be persisted in `trading_rules`, but they are stored with `verified=0`. They must not be treated as teacher-approved knowledge.
- Structured strategy records are created with `human_verified=false` and remain `pending` unless an explicit human verification is supplied.
- Review-queue approval and the legacy Review approval function both fail closed unless the source lesson is explicitly marked `reviewed_against_audio` and market type is `forex`.
- The pending queue exposes source transcript context and available transcription diagnostics for review.

Important boundary: a saved, unverified Strong row is still a machine-generated candidate. Any future strategy learner, alert generator, or decision component must query only human-verified/approved records; it must never learn from all rows in `trading_rules` merely because they exist. Before enabling any downstream learner, audit every consumer query for an explicit `verified=1` or approved strategy status filter.

No production code was changed during this audit. The existing human-review gate and unverified status remain intact.


## Downstream strategy-consumer audit

A read-only audit of `main.py`, `lesson_database.py`, `lesson_processor.py`, `rule_extractor.py`, and `strategy_understanding.py` found:

- `lesson_processor.py` marks every newly transcribed lesson as `needs_audio_review`; extracted rules are not treated as human-confirmed.
- `rule_extractor.py` labels candidates as strong/review based on extraction heuristics. That label is not an ASR correctness score.
- `get_trading_rules_with_evidence()` returns both verified and unverified rows for evidence display. The dashboard visibly distinguishes `verified` from `Unverified — requires validation`; this retrieval function is not itself a learning feed.
- The dashboard's Approved Strategy Knowledge section calls `get_strategy_records("approved")`.
- Strategy Relationship Mapping also builds its selectable set from `get_strategy_records("approved")`; pending and rejected records are not offered as learning knowledge.
- `approve_strategy_record()` requires explicit Forex eligibility and either a transcript review status of `reviewed_against_audio` or a manually reviewed lesson observation with `evidence_checked=true`. It then sets `human_verified=true` and status `approved`.
- OTC strategy records are excluded from learning eligibility; unknown market type remains pending.

Audit boundary: this was a targeted static review of the current strategy dashboard and database APIs, not a proof that every future or external consumer is safe. Any future learner/alert component must consume approved strategy records only, and any direct `trading_rules` consumer must explicitly require `verified=1`. Do not interpret the general evidence-display query as permission to train on every returned row.

No production code or database behavior was changed.


## Learning and alert readiness audit

A follow-up read-only inspection of the current branch checked the available strategy and signal consumers:

- `signal_engine.py` is still a safe placeholder: it returns `NO TRADE` and contains no rule-loading or alert logic.
- The current dashboard is the only active consumer found for `get_trading_rules_with_evidence()`; it labels rows with `verified=0` as unverified evidence. This function intentionally returns all rows for review/display and must not be repurposed as a learning feed.
- The dashboard's approved-knowledge and relationship-mapping sections now use the dedicated `get_approved_strategy_knowledge()` API rather than the generic status query.
- Relationship creation rejects unchecked evidence and non-Forex source lessons. Relationship approval also requires valid timestamps and both parent strategy records to be approved.
- The generic `get_strategy_records()` API can return all statuses when called without a status argument. Current dashboard learning/knowledge views pass the explicit `"approved"` filter; future learner and alert code must do the same.

Readiness decision: there is no active automated learner or trade-alert consumer in this branch yet, and the signal engine remains non-trading. Keep that fail-safe behavior. Before implementing learning or alerts, introduce a dedicated approved-only retrieval API (or enforce the approved filter at the consumer boundary) and add regression tests proving unverified rules and non-approved strategy records cannot enter the learning/alert input. This audit made no production-code changes.


## Approved-only retrieval boundary

The isolated evaluation branch now defines two dedicated retrieval functions for future consumers:

- `get_approved_strategy_knowledge()` returns only records whose database status is approved and whose structured record explicitly says human-verified, no longer needing review, Forex, and eligible for strategy learning.
- `get_approved_strategy_relationships()` returns only approved relationships whose two parent strategy records remain approved and independently satisfy the same human-verification and Forex eligibility checks. Malformed or invalid timestamp evidence is excluded.

Focused regression tests were added for pending/OTC exclusion and approved relationship retrieval. These APIs are not yet wired into an automated learner or alert engine; `signal_engine.py` remains fail-safe and returns `NO TRADE`. The regression suite has since been executed successfully in GitHub Actions on this isolated branch; a separate Codespaces pull-and-validation step is still required before any merge or production use.

## Approved-only retrieval hardening and CI validation

The approved-only retrieval boundary was hardened after review:

- Strategy knowledge is returned only when the record is approved, human-verified, Forex-eligible, and has either a source lesson marked `reviewed_against_audio` or a manually reviewed observation with checked, non-empty source excerpt evidence. A directly saved record that merely claims `human_verified=true` without either evidence path is excluded.
- Approved relationships are rechecked against the current source lesson market metadata, both currently approved and eligible parent records, checked evidence, a non-empty source excerpt, and valid finite timestamps. A relationship is excluded if its source lesson is later reclassified as OTC or its evidence becomes invalid.
- Regression tests cover unchecked approved-looking records and source lessons reclassified after relationship approval.
- The `Lesson Learning Tests` GitHub Actions workflow now runs on `asr-provider-evaluation`.

Validation: GitHub Actions completed successfully for the latest test commit `92280427e723d7481e1e30b08307c39b48aebd12`. Both module compilation and the complete `python -m unittest discover -s tests -v` suite passed. These changes remain isolated on the evaluation branch; no merge was performed. `signal_engine.py` remains fail-safe and returns `NO TRADE`.

Additional safeguard: the approved strategy knowledge API also rechecks the source lesson's *current* market metadata. If a lesson is later reclassified from Forex to OTC, its previously approved strategy records are no longer returned to a learner. A dedicated regression test covers this case. GitHub Actions passed for the test commit `2ceafbe6170a8cce216d0f1869d5b7b69f9dd478`.

## Dashboard knowledge boundary

The dashboard's Approved Strategy Knowledge display and the Strategy Relationship Mapping selector now both consume `get_approved_strategy_knowledge()`. This keeps the user-facing approved list aligned with the stricter learner-input boundary: a database status of `approved` alone is not enough. The source must also pass current market eligibility and the appropriate reviewed-evidence check.

## Approval-time source revalidation

Strategy-record approval now checks the current source lesson market metadata again, so a lesson reclassified away from Forex cannot be approved using stale structured metadata. Manual-review evidence must also contain a non-empty checked source excerpt. Regression tests cover both cases; the branch CI run for these changes completed successfully.

## Relationship parent-source revalidation

Relationship approval now rechecks both parent records' current source lessons, not just their saved structured Forex labels. An approved relationship is also excluded from learner retrieval if either parent lesson is later reclassified as OTC or unknown. The dashboard's strategy approval gate now matches the backend requirement for a non-empty checked manual excerpt. Regression tests cover parent-source reclassification at approval and after approval.

## Approval transition enforcement

Structured strategy records cannot be created directly as human-verified or approved, and relationships cannot be inserted directly as approved. Both must pass their dedicated approval functions, which recheck the current source lesson, parent eligibility, and checked evidence. This prevents a caller from bypassing the review workflow by setting a `human_verified` flag in an input object. Regression coverage includes these blocked direct-approval paths.

## Read-only learner input contract

A single `get_approved_learning_context()` API now assembles the learner's potential input from the two dedicated validated retrieval APIs: approved strategy knowledge and approved evidence-backed relationships. The returned envelope is versioned, explicitly Forex-only, and currently sets `learning_enabled=false`. It does not train a model, infer new rules, create alerts, or generate trade signals. This gives future learner work one auditable input boundary while keeping learning and execution disabled.
