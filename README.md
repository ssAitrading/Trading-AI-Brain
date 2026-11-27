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
minutes; CPU-only processing may be slow. The Python packages are installed from\n`requirements-lesson-test.txt` so the full web application stack is not needed.\nMoviePy uses FFmpeg through its imageio-ffmpeg dependency.

Use a short lesson clip (about 1–3 minutes) containing audible speech. Urdu-led
lessons use Urdu as the configured transcription language; common English
trading terms are included in the recognition prompt. Review the printed
transcript manually to assess Urdu/English accuracy.

The smoke test runs in a temporary working directory. Its test database,
extracted audio, frames, and JSON artifacts are removed automatically when it
finishes. The source video is read in place and is not modified.
