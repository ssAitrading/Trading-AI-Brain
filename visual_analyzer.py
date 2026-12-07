import math
import os

import cv2


def extract_frames(
    video_path,
    output_folder="video_frames",
    interval=5,
    include_metadata=False,
    include_diagnostics=False,
):
    """Sample frames at a fixed interval and optionally report temporal coverage.

    Diagnostics describe sampling coverage only; they do not claim that every
    brief chart event or candle change has been visually understood.
    """
    if isinstance(interval, bool):
        raise ValueError("interval must be a finite number greater than zero")
    try:
        interval = float(interval)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("interval must be a finite number greater than zero")
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("interval must be a finite number greater than zero")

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
        "fps": None,
        "total_frames": 0,
        "duration_seconds": 0.0,
        "expected_sample_count": 0,
        "actual_sample_count": 0,
        "max_sample_gap_seconds": None,
        "coverage_complete": False,
        "limitations": "Fixed-interval samples can miss brief chart events between frames.",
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
        while True:
            success, frame = video.read()
            if not success:
                break

            if frame_number % frame_interval == 0:
                timestamp = frame_number / fps
                filename = os.path.join(output_folder, f"frame_{frame_number}.jpg")
                if not cv2.imwrite(filename, frame):
                    raise OSError(f"Could not save extracted frame: {filename}")

                timestamps.append(round(timestamp, 3))
                if include_metadata or include_diagnostics:
                    saved_frames.append({
                        "path": filename,
                        "frame_number": frame_number,
                        "timestamp": round(timestamp, 3),
                    })
                else:
                    saved_frames.append(filename)
            frame_number += 1

        duration = frame_number / fps
        expected = max(1, math.ceil(duration / interval)) if frame_number else 0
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
            "actual_sample_count": len(saved_frames),
            "max_sample_gap_seconds": round(max_gap, 3) if max_gap is not None else None,
            "coverage_complete": bool(frame_number > 0 and saved_frames),
        })
    finally:
        video.release()

    print(f"Frames extracted: {len(saved_frames)}")
    if include_diagnostics:
        return {"frames": saved_frames, "diagnostics": diagnostics}
    return saved_frames


if __name__ == "__main__":
    print("Visual Analyzer Ready")
