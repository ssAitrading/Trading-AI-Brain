# Trading-AI-Brain

A **Binary Options signal system** for supported Binary Options platforms. The bot analyzes normal live Forex currency pairs as underlying instruments; it is not a Forex-trading bot. OTC instruments are prohibited, and the system never places broker orders.

## Resumable lesson upload service (owner acceptance workflow)

The restartable seven-stage lesson pipeline is exposed through a separate
FastAPI upload service in `upload_server.py`. This is distinct from the
Streamlit interface in `main.py`; start the FastAPI service when using the
chunked browser uploader.

Install the project dependencies and start the service from the repository
root:

```bash
python -m pip install -r requirements.txt
python upload_server.py
```

Open the forwarded **port 8000** in the development environment. The browser
page supports 1 MiB chunk uploads, verifies chunk hashes, resumes missing
chunks after reconnecting, and shows the durable processing Job ID and stage
progress. To resume processing after an interruption, use the same original
video and the same Job ID. Do not clear the Job ID when resuming; use the
“Start New Lesson / Clear Saved Job ID” control only when starting a different
lesson.

The upload API requires a shared bearer token configured as
`TRADING_AI_UPLOAD_TOKEN` (at least 32 characters). Set it as a Codespaces
secret/environment variable; never commit it or paste it into source control.
The browser uploader stores the token in session storage and sends it in the
`X-Upload-Token` header. The static landing page is public, but API and
processing routes require the token. This is shared-token access control, not
per-user authentication, ownership, or authorization. Continue to expose port
8000 only through a private/restricted forwarded port; do not expose it
directly to the internet. Uploads are limited to 4 GiB total and 1 MiB chunks.

Run this service with **one Uvicorn worker**. Its duplicate-job scheduling
guard is process-local; multiple workers could each schedule the same job.
Background processing runs inside the service process, not a separate task
queue. If the service stops, restart it and resume the saved job with the same
source video and Job ID. Completed checkpoints are reused only after their
saved artifacts pass integrity checks.

This workflow accepts **Live Forex teacher-source lessons** and **Live Binary Options source lessons**. OTC is prohibited. Forex-source observations retain their original market label and remain pending for human review; they are not automatically converted into Binary Options rules, learner-ready records, or signals. Uploaded videos with multiple audio streams require an explicit Urdu/English track selection before processing.
If a lesson video is already present in the Codespaces `uploaded_videos/`
folder, choose it from the page's **Use Existing Video** list. This loads its
audio streams directly from Codespaces; the file does not need to be uploaded
again. Select the Urdu track (or the language actually spoken by the teacher)
before pressing Process.

The upload service does not place trades or connect to a broker. A successful
pipeline run checks processing, timestamp, frame-coverage, and saved-artifact
integrity; it does not certify Urdu transcription accuracy, chart-semantic
understanding, strategy correctness, or profitability. Review the original
audio and chart evidence before approving any rule.

## Live market and signal safety

The intended signal scope is live Binary Options on normal Forex currency pairs only. OTC and all non-Forex instruments are rejected. Quotex is explicitly disabled and is not a supported integration. Other platform labels do not prove that a compliant working quote adapter exists. The market-data module deliberately has no provider
configured by default: without a trusted platform-compatible feed, fresh
timestamped quotes, and explicit open status, it reports unavailable and the
signal engine returns NO_SIGNAL.

A signal additionally requires a human-approved Binary Options strategy with
checked source evidence, a tested evaluator, a valid entry price, and an
explicit expiry. Forex teacher-source observations remain distinct from
Binary Options approval and cannot enter signal generation unless a separate,
explicit review and approval path is implemented and completed. The market-open watcher exposes a
transition callback, but a real notification channel and trusted quote/status
provider must be configured before automatic open-market notifications can be
claimed. No broker login, private session token, or order execution is used.

The real-media acceptance helper for this restartable pipeline is documented
below. It can also test one controlled interruption and resume using
`--verify-resume`; it should be run only after a representative lesson video
has been selected for acceptance testing.

---

## Lesson Learning: real-media smoke test

The automated unit tests mock Whisper and native media libraries. To verify the
actual video/audio pipeline, run this smoke test in an environment with the
project dependencies installed:

```bash
pip install -r requirements-lesson-test.txt
python scripts/smoke_test_lesson.py "/path/to/a/short-lesson-video.mp4" --market-type binary_options_live --audio-track-index 0
```

The test uses real FFmpeg audio extraction with an explicit stream mapping, OpenCV frame extraction,
Faster-Whisper transcription, timestamp/frame linking, and SQLite persistence.
The first run may download the Whisper `small` model and can take several
minutes; CPU-only processing may be slow. The Python packages are installed
from `requirements-lesson-test.txt` so the full web application stack is not
needed. FFmpeg is provided through the imageio-ffmpeg dependency.

Use a short lesson clip (about 1–3 minutes) containing audible speech. Urdu-led
lessons use Urdu as the configured transcription language. The trading-term
recognition prompt is disabled by default because it reduced accuracy in a
real-audio comparison; enable it only for a deliberate comparison with
`TRADING_AI_WHISPER_USE_PROMPT=1`. Review the printed transcript manually to
assess Urdu/English accuracy.

The smoke test runs in a temporary working directory. Its test database,
extracted audio, frames, and JSON artifacts are removed automatically when it
finishes. The source video is read in place and is not modified.

### Compare transcription settings on the same audio

To compare the existing pipeline transcript with an experimental automatic
language-detection + medium-model pass, run:

```bash
python scripts/smoke_test_lesson.py "/path/to/a/short-lesson-video.mp4" --market-type binary_options_live --audio-track-index 0 --compare-transcription
```

Both transcripts are generated from the same extracted audio in one run. The
experimental pass uses `auto` language detection, the `medium` model, and
beam size 5. It is printed for review only; it does not replace the saved
baseline transcript or change project defaults. The extra pass takes longer
and needs more memory. Compare both against the actual audio, ideally with a
fluent Urdu speaker. The script does not claim an accuracy score.

You can also set `TRADING_AI_WHISPER_LANGUAGE=auto`,
`TRADING_AI_WHISPER_MODEL=medium`, and
`TRADING_AI_WHISPER_BEAM_SIZE=5` to change the main pipeline settings for a
separate run. The optional prompt setting accepts `1`/ `true` to enable and
`0`/ `false` to disable; invalid values are rejected. The source video remains read-only and is never copied into the
repository by this script.

### Restartable real-video acceptance test

For the actual seven-stage resumable pipeline, use the dedicated acceptance
helper rather than the legacy smoke test above. Install the minimal media
dependencies if they are not already present:

```bash
python -m pip install -r requirements-lesson-test.txt
```

After choosing one representative **Live Binary Options** teacher video (select `binary_options_live` as its source market) and inspecting its audio tracks, run:

```bash
python scripts/smoke_test_resumable_lesson.py "/path/to/lesson.mp4" --market-type binary_options_live --audio-track-index 0 --verify-resume --keep-artifacts
```

This performs real audio extraction, chunked Faster-Whisper transcription,
chart-frame extraction, evidence linking, candidate extraction, and lesson
persistence. It deliberately interrupts once after the transcription
checkpoints, then resumes with the same source video to confirm that completed
stages are reused. Processing may take several minutes or longer on a CPU and
the first Whisper run may download its model.

The helper keeps its test database and review artifacts in a separate
acceptance directory under the current working directory. Inspect the
transcript, chart frames, evidence-alignment report, and rule candidates
against the original video. Passing confirms pipeline and checkpoint
integrity—not Urdu transcription accuracy, semantic chart understanding,
strategy correctness, or profitability. Do not put the video or generated
media artifacts into Git.

---

### Transcript review diagnostics

When Faster-Whisper supplies them, each transcript segment also stores the
detected language and model diagnostics such as average log probability,
no-speech probability, and compression ratio. These values can help flag
segments for human review, but they are not calibrated accuracy percentages
and must not be treated as proof that a transcript is correct.
