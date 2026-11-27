import os
import json

from video_processor import extract_audio, get_video_info
from transcription import transcribe_audio
from visual_analyzer import extract_frames
from lesson_database import initialize_database, save_lesson, save_trading_rules
from rule_extractor import extract_rule_candidates


def process_lesson(video_path, lesson_name="Trading Lesson"):
    initialize_database()

    output_folder = "lesson_output"
    os.makedirs(output_folder, exist_ok=True)

    audio_path = os.path.join(output_folder, "lesson_audio.wav")
    frames_folder = os.path.join(output_folder, "frames")

    print("Starting lesson processing...")

    info = get_video_info(video_path)

    if info is None:
        print("Video could not be opened.")
        return False, "Video could not be opened."

    if not extract_audio(video_path, audio_path):
        print("Audio extraction failed.")
        return False, "Audio extraction failed"

    print("Transcribing teacher's voice...")
    transcript = transcribe_audio(audio_path)

    rules = extract_rule_candidates(transcript)
    print("Trading rule candidates found:", len(rules))

    print("Extracting video frames...")
    frames = extract_frames(
        video_path,
        output_folder=frames_folder,
        interval=10
    )

    lesson_id = save_lesson(
        lesson_name,
        transcript,
        info,
        frames
    )

    save_trading_rules(rules, lesson_id)

    result = {
        "lesson_id": lesson_id,
        "video": video_path,
        "video_info": info,
        "transcript": transcript,
        "frames": frames,
        "rules": rules
    }

    output_path = os.path.join(
        output_folder,
        "lesson_data.json"
    )

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=4)

    print("Lesson processed and saved to database!")
    print("Lesson ID:", lesson_id)
    return True, f"Lesson processed successfully. Lesson ID: {lesson_id}"



if __name__ == "__main__":
    print("Lesson Processor Ready")
