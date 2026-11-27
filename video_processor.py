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
        info = {
            "fps": video.get(cv2.CAP_PROP_FPS),
            "frames": video.get(cv2.CAP_PROP_FRAME_COUNT),
            "width": video.get(cv2.CAP_PROP_FRAME_WIDTH),
            "height": video.get(cv2.CAP_PROP_FRAME_HEIGHT),
        }
        return info
    finally:
        video.release()


if __name__ == "__main__":
    print("Video Processor Ready")
