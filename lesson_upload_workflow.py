"""Application adapter for the full resumable teacher-learning pipeline."""


def process_uploaded_lesson(video_path, lesson_name, market_type, audio_track_index):
    """Run the same resumable end-to-end pipeline used by lesson acceptance tests."""
    from lesson_job_runner import process_lesson_resumable

    return process_lesson_resumable(
        video_path,
        lesson_name,
        market_type=market_type,
        audio_track_index=audio_track_index,
    )
