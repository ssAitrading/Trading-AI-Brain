import cv2
from moviepy import VideoFileClip


def extract_audio(video_path, audio_path="lesson_audio.wav"):
    video = VideoFileClip(video_path)

    if video.audio is None:
        print("No audio found in video.")
        video.close()
        return False

    video.audio.write_audiofile(audio_path)
    video.close()

    print("Audio extracted successfully!")
    return True


def get_video_info(video_path):
    video = cv2.VideoCapture(video_path)

    if not video.isOpened():
        print("Could not open video.")
        return None

    info = {
        "fps": video.get(cv2.CAP_PROP_FPS),
        "frames": video.get(cv2.CAP_PROP_FRAME_COUNT),
        "width": video.get(cv2.CAP_PROP_FRAME_WIDTH),
        "height": video.get(cv2.CAP_PROP_FRAME_HEIGHT),
    }

    video.release()
    return info
