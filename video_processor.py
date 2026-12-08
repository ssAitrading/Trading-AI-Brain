"""Video I/O helpers with a bundled FFmpeg fallback for constrained environments."""
import math
import os
import shutil

# MoviePy normally expects a system FFmpeg executable. Codespaces and other
# managed Python environments may not have one on PATH, so use the portable
# imageio-ffmpeg binary installed with the project dependencies when needed.
if not shutil.which("ffmpeg"):
    try:
        import imageio_ffmpeg
        os.environ.setdefault("FFMPEG_BINARY", imageio_ffmpeg.get_ffmpeg_exe())
    except ImportError:
        pass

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
        raw_metadata = (
            video.get(cv2.CAP_PROP_FPS),
            video.get(cv2.CAP_PROP_FRAME_COUNT),
            video.get(cv2.CAP_PROP_FRAME_WIDTH),
            video.get(cv2.CAP_PROP_FRAME_HEIGHT),
        )
        try:
            metadata = tuple(float(value) for value in raw_metadata)
        except (TypeError, ValueError, OverflowError):
            metadata = ()
        if len(metadata) != 4 or any(
            not math.isfinite(value) or value <= 0 for value in metadata
        ):
            print("Video has invalid frame rate, frame count, or dimensions.")
            return None

        fps, frame_count, width, height = metadata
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
