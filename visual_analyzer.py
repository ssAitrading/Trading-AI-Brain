import cv2
import os


def extract_frames(video_path, output_folder="video_frames", interval=10):
    os.makedirs(output_folder, exist_ok=True)

    video = cv2.VideoCapture(video_path)

    if not video.isOpened():
        print("Could not open video.")
        return []

    fps = video.get(cv2.CAP_PROP_FPS)

    if fps <= 0:
        video.release()
        print("Invalid video frame rate.")
        return []

    frame_interval = int(fps * interval)
    saved_frames = []
    frame_number = 0

    while True:
        success, frame = video.read()

        if not success:
            break

        if frame_number % frame_interval == 0:
            filename = os.path.join(
                output_folder,
                f"frame_{frame_number}.jpg"
            )

            cv2.imwrite(filename, frame)
            saved_frames.append(filename)

        frame_number += 1

    video.release()

    print(f"Frames extracted: {len(saved_frames)}")
    return saved_frames


if __name__ == "__main__":
    print("Visual Analyzer Ready")