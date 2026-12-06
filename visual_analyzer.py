import math
import os

import cv2


def extract_frames(
    video_path,
    output_folder="video_frames",
    interval=10,
    include_metadata=False
):
    """
    Extract one frame per interval seconds.

    By default, return file paths for backward compatibility. When
    include_metadata=True, return dictionaries containing each frame path,
    frame number, and timestamp in seconds.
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
        return []

    saved_frames = []
    try:
        raw_fps = video.get(cv2.CAP_PROP_FPS)
        try:
            fps = float(raw_fps)
        except (TypeError, ValueError, OverflowError):
            fps = None
        if fps is None or not math.isfinite(fps) or fps <= 0:
            print("Invalid video frame rate.")
            return []

        frame_interval = max(1, round(fps * interval))
        frame_number = 0

        while True:
            success, frame = video.read()
            if not success:
                break

            if frame_number % frame_interval == 0:
                timestamp = frame_number / fps
                filename = os.path.join(
                    output_folder,
                    f"frame_{frame_number}.jpg"
                )

                if not cv2.imwrite(filename, frame):
                    raise OSError(f"Could not save extracted frame: {filename}")

                if include_metadata:
                    saved_frames.append({
                        "path": filename,
                        "frame_number": frame_number,
                        "timestamp": round(timestamp, 3)
                    })
                else:
                    saved_frames.append(filename)

            frame_number += 1
    finally:
        video.release()

    print(f"Frames extracted: {len(saved_frames)}")
    return saved_frames


if __name__ == "__main__":
    print("Visual Analyzer Ready")
