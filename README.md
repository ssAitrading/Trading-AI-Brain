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

The test uses the real MoviePy/FFmpeg audio extraction, OpenCV frame extraction,
Faster-Whisper transcription, timestamp/frame linking, and SQLite persistence.
The first run may download the Whisper `small` model and can take several
minutes; CPU-only processing may be slow. The Python packages are installed from
`requirements-lesson-test.txt` so the full web application stack is not needed.
MoviePy uses FFmpeg through its imageio-ffmpeg dependency.

Use a short lesson clip (about 1–3 minutes) containing audible speech. Urdu-led
lessons use Urdu as the configured transcription language; common English
trading terms are included in the recognition prompt. Review the printed
transcript manually to assess Urdu/English accuracy.

The smoke test runs in a temporary working directory. Its test database,
extracted audio, frames, and JSON artifacts are removed automatically when it
finishes. The source video is read in place and is not modified.


### Comparing Urdu transcription settings

The default remains Urdu + the small model. To evaluate automatic language
detection and a larger model on the same local lesson without changing source
code, run the smoke test with environment overrides:

```bash
TRADING_AI_WHISPER_LANGUAGE=auto TRADING_AI_WHISPER_MODEL=medium python scripts/smoke_test_lesson.py "/path/to/a/short-lesson-video.mp4"
```

For the fairest comparison, compare the timestamped transcript with the
default run and have a fluent Urdu speaker review both. Automatic detection
and a larger model are experiments, not guaranteed accuracy improvements;
the medium model also needs more memory and processing time. The source video
is still read in place and is not modified.
