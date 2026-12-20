import math
import os

import cv2


def _scene_change_score(previous_frame, current_frame):
    """Return mean grayscale change on a small image; failures are non-fatal."""
    try:
        previous = cv2.resize(previous_frame, (64, 36))
        current = cv2.resize(current_frame, (64, 36))
        previous = cv2.cvtColor(previous, cv2.COLOR_BGR2GRAY)
        current = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY)
        difference = cv2.absdiff(previous, current)
        return float(cv2.mean(difference)[0])
    except Exception:
        # Some codecs/frames cannot be compared. Fixed-interval sampling
        # remains available and must not fail because adaptive scoring failed.
        return 0.0


def _format_timestamp(timestamp):
    """Format video-relative seconds as a stable HH:MM:SS.mmm label."""
    total_milliseconds = max(0, int(round(float(timestamp) * 1000)))
    hours, remainder = divmod(total_milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def _draw_timestamp_overlay(frame, timestamp):
    """Burn a high-contrast video-relative timestamp into every saved frame."""
    label = _format_timestamp(timestamp)
    origin = (18, 38)
    font = getattr(cv2, "FONT_HERSHEY_SIMPLEX", 0)
    line_type = getattr(cv2, "LINE_AA", 16)
    # A dark, thick stroke keeps the white timestamp readable over chart content.
    cv2.putText(frame, label, origin, font, 0.85, (0, 0, 0), 5, line_type)
    cv2.putText(frame, label, origin, font, 0.85, (255, 255, 255), 2, line_type)
    return label


def extract_frames(
    video_path,
    output_folder="video_frames",
    interval=5,
    include_metadata=False,
    include_diagnostics=False,
    adaptive_scene_sampling=True,
    scene_threshold=18.0,
    min_scene_gap=1.0,
):
    """Sample fixed intervals plus visually significant scene changes.

    Scene-change detection improves temporal capture but is not chart
    interpretation and cannot guarantee that every brief event is captured.
    """
    if isinstance(interval, bool):
        raise ValueError("interval must be a finite number greater than zero")
    try:
        interval = float(interval)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("interval must be a finite number greater than zero")
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("interval must be a finite number greater than zero")
    if not isinstance(adaptive_scene_sampling, bool):
        raise ValueError("adaptive_scene_sampling must be a boolean")
    for value, name, allow_zero in (
        (scene_threshold, "scene_threshold", False),
        (min_scene_gap, "min_scene_gap", True),
    ):
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a finite valid number")
        try:
            numeric = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"{name} must be a finite valid number")
        if not math.isfinite(numeric) or numeric < 0 or (not allow_zero and numeric == 0):
            raise ValueError(f"{name} must be a finite valid number")
        if name == "scene_threshold":
            scene_threshold = numeric
        else:
            min_scene_gap = numeric

    os.makedirs(output_folder, exist_ok=True)
    video = cv2.VideoCapture(video_path)

    if not video.isOpened():
        video.release()
        print("Could not open video.")
        return {"frames": [], "diagnostics": {"status": "unreadable"}} if include_diagnostics else []

    saved_frames = []
    diagnostics = {
        "status": "incomplete",
        "sampling_interval_seconds": interval,
        "adaptive_scene_sampling": adaptive_scene_sampling,
        "scene_threshold": scene_threshold,
        "minimum_scene_gap_seconds": min_scene_gap,
        "scene_change_sample_count": 0,
        "fps": None,
        "total_frames": 0,
        "duration_seconds": 0.0,
        "expected_sample_count": 0,
        "fixed_interval_sample_count": 0,
        "actual_sample_count": 0,
        "coverage_basis": "fixed-interval samples across successfully decoded frames",
        "max_sample_gap_seconds": None,
        "coverage_complete": False,
        "limitations": (
            "Fixed-interval and visual-change samples can still miss brief chart events; "
            "scene changes are not proof of chart-event understanding."
        ),
    }
    try:
        raw_fps = video.get(cv2.CAP_PROP_FPS)
        try:
            fps = float(raw_fps)
        except (TypeError, ValueError, OverflowError):
            fps = None
        if fps is None or not math.isfinite(fps) or fps <= 0:
            print("Invalid video frame rate.")
            return {"frames": [], "diagnostics": diagnostics} if include_diagnostics else []

        frame_interval = max(1, round(fps * interval))
        frame_number = 0
        timestamps = []
        previous_frame = None
        last_saved_timestamp = None
        scene_sample_count = 0
        fixed_sample_count = 0
        while True:
            success, frame = video.read()
            if not success:
                break

            timestamp = frame_number / fps
            fixed_sample = frame_number % frame_interval == 0
            scene_sample = False
            if adaptive_scene_sampling and previous_frame is not None:
                score = _scene_change_score(previous_frame, frame)
                enough_time = (
                    last_saved_timestamp is None
                    or timestamp - last_saved_timestamp >= min_scene_gap
                )
                scene_sample = score >= scene_threshold and enough_time

            if fixed_sample or scene_sample:
                if fixed_sample:
                    fixed_sample_count += 1
                timestamp_label = _draw_timestamp_overlay(frame, timestamp)
                filename = os.path.join(output_folder, f"frame_{frame_number}.jpg")
                if not cv2.imwrite(filename, frame):
                    raise OSError(f"Could not save extracted frame: {filename}")

                timestamps.append(round(timestamp, 3))
                if scene_sample and not fixed_sample:
                    scene_sample_count += 1
                if include_metadata or include_diagnostics:
                    saved_frames.append({
                        "path": filename,
                        "frame_number": frame_number,
                        "timestamp": round(timestamp, 3),
                        "timestamp_label": timestamp_label,
                        "timestamp_burned_in": True,
                        "sample_reason": (
                            "fixed_interval_and_scene_change"
                            if fixed_sample and scene_sample
                            else "fixed_interval" if fixed_sample
                            else "scene_change"
                        ),
                    })
                else:
                    saved_frames.append(filename)
                last_saved_timestamp = timestamp

            previous_frame = frame
            frame_number += 1

        duration = frame_number / fps
        expected = (frame_number + frame_interval - 1) // frame_interval if frame_number else 0
        gaps = [
            timestamps[index] - timestamps[index - 1]
            for index in range(1, len(timestamps))
        ]
        max_gap = max(gaps) if gaps else (timestamps[0] if timestamps else None)
        diagnostics.update({
            "status": "complete" if frame_number > 0 and saved_frames else "empty",
            "fps": fps,
            "total_frames": frame_number,
            "duration_seconds": round(duration, 3),
            "expected_sample_count": expected,
            "fixed_interval_sample_count": fixed_sample_count,
            "actual_sample_count": len(saved_frames),
            "scene_change_sample_count": scene_sample_count,
            "max_sample_gap_seconds": round(max_gap, 3) if max_gap is not None else None,
            "coverage_complete": bool(
                frame_number > 0 and fixed_sample_count >= expected
            ),
        })
    finally:
        video.release()

    print(f"Frames extracted: {len(saved_frames)}")
    if include_diagnostics:
        return {"frames": saved_frames, "diagnostics": diagnostics}
    return saved_frames


if __name__ == "__main__":
    print("Visual Analyzer Ready")
