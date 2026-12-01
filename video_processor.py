import math

import cv2
from moviepy import VideoFileClip


def extract_audio(video_path, audio_path="lesson_audio.wav"):
    """Extract the audio track and always close the MoviePy video clip."""
    video = None
    try:
        video = VideoFileClip(video_path)

        if video.audio is None:
            print("No audio found in video.")
            return False

        video.audio.write_audiofile(audio_path)
        print("Audio extracted successfully!")
        return True
    except Exception as error:
        print(f"Audio extraction failed: {error}")
        return False
    finally:
        if video is not None:
            video.close()


def get_video_info(video_path):
    video = cv2.VideoCapture(video_path)

    if not video.isOpened():
        video.release()
        print("Could not open video.")
        return None

    try:
        fps = video.get(cv2.CAP_PROP_FPS)
        frame_count = video.get(cv2.CAP_PROP_FRAME_COUNT)
        width = video.get(cv2.CAP_PROP_FRAME_WIDTH)
        height = video.get(cv2.CAP_PROP_FRAME_HEIGHT)
        metadata = (fps, frame_count, width, height)
        if (
            any(not math.isfinite(value) for value in metadata)
            or fps <= 0
            or frame_count <= 0
            or width <= 0
            or height <= 0
        ):
            print("Video has invalid frame rate, frame count, or dimensions.")
            return None

        return {
            "fps": fps,
            "frames": frame_count,
            "width": width,
            "height": height,
        }
    finally:
        video.release()


if __name__ == "__main__":
    print("Video Processor Ready")
