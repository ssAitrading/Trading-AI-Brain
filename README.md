# Trading-AI-Brain

An AI-powered trading signal system.

## Lesson Learning: real-media smoke test

The automated unit tests mock Whisper and native media libraries. To verify the
actual video/audio pipeline, run this smoke test in an environment with the
project dependencies installed:

```bash
pip install -r requirements-lesson-test.txt
python scripts/smoke_test_lesson.py "/path/to/a/short-lesson-video.mp4"
```

The test uses real MoviePy/FFmpeg audio extraction, OpenCV frame extraction,
Faster-Whisper transcription, timestamp/frame linking, and SQLite persistence.
The first run may download the Whisper `small` model and can take several
minutes; CPU-only processing may be slow. The Python packages are installed
from `requirements-lesson-test.txt` so the full web application stack is not
needed. MoviePy uses FFmpeg through its imageio-ffmpeg dependency.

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
python scripts/smoke_test_lesson.py "/path/to/a/short-lesson-video.mp4" --compare-transcription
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

### Transcript review diagnostics

When Faster-Whisper supplies them, each transcript segment also stores the
detected language and model diagnostics such as average log probability,
no-speech probability, and compression ratio. These values can help flag
segments for human review, but they are not calibrated accuracy percentages
and must not be treated as proof that a transcript is correct.
