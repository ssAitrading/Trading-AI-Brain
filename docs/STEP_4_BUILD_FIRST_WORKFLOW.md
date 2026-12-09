# Step 4 — Build-First Binary Options Learning Workflow

**Scope:** Personal live Binary Options teacher-learning and signal assistant. OTC is excluded. No broker login, order execution, or real-money automation.

## Owner-approved approach

Finish the code-side video-learning and safety work before asking the owner for one full end-to-end video acceptance test. The owner has already uploaded a representative Quotex lesson video; do not ask for another upload.

## Build sequence

1. Preserve existing lesson records and source evidence. Legacy Forex-labelled observations remain excluded until re-reviewed.
2. Restrict ingestion and learner retrieval to `binary_options_live`; reject OTC.
3. Inspect every uploaded video's audio streams and require an explicit Urdu/English track selection when multiple tracks exist.
4. Transcribe the selected track, preserve timestamps, and link transcript segments to chart frames.
5. Extract candidate observations without inventing missing condition/action/expiry details.
6. Require human review against original audio and chart frames before approval.
7. Build a read-only approved Binary Options learner snapshot.
8. Keep signal generation disabled unless fresh platform-compatible live quotes, explicit open status, approved evidence-backed strategy, tested evaluator, entry price, and expiry are all available.
9. Add market-open notification only after a reliable provider, polling service, and user-approved delivery channel are configured.

## Owner acceptance

The next owner action is one full video test using the already-uploaded video and the correct audio track. This occurs only after code-side tests/audits are complete. The source media must remain outside Git.
