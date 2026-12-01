import json
import os
import uuid

from video_processor import extract_audio, get_video_info
from transcription import transcribe_audio
from visual_analyzer import extract_frames
from lesson_database import initialize_database, save_lesson_with_rules
from rule_extractor import extract_rule_candidates


def _link_transcript_to_frames(transcript, frames, max_fallback_offset_seconds=5.0):
    """Attach in-interval frames or a nearby frame within a bounded offset."""
    linked_transcript = []

    for segment in transcript:
        item = dict(segment)
        start = float(item.get("start", 0) or 0)
        end = float(item.get("end", start) or start)
        related = [
            frame for frame in frames
            if start <= float(frame["timestamp"]) <= end
        ]

        match_type = "within_segment"
        midpoint = (start + end) / 2
        if not related and frames:
            nearest = min(
                frames,
                key=lambda frame: abs(float(frame["timestamp"]) - midpoint)
            )
            offset = float(nearest["timestamp"]) - midpoint
            if abs(offset) <= max_fallback_offset_seconds:
                related = [nearest]
                match_type = "nearest_fallback"

        item["related_frames"] = [
            {
                "path": frame["path"],
                "timestamp": frame["timestamp"],
                "match_type": match_type,
                "offset_from_segment_midpoint_seconds": round(
                    float(frame["timestamp"]) - midpoint, 3
                )
            }
            for frame in related
        ]
        linked_transcript.append(item)

    return linked_transcript


def process_lesson(video_path, lesson_name="Trading Lesson"):
    """
    Process one lesson into its own artifact directory.

    Each run receives a unique directory so repeated uploads cannot overwrite
    another lesson's audio, frames, or JSON result.
    """
    try:
        if not video_path or not os.path.isfile(video_path):
            return False, "Video file does not exist."

        initialize_database()

        lesson_key = uuid.uuid4().hex
        output_folder = os.path.join("lesson_output", lesson_key)
        frames_folder = os.path.join(output_folder, "frames")
        audio_path = os.path.join(output_folder, "lesson_audio.wav")
        output_path = os.path.join(output_folder, "lesson_data.json")

        os.makedirs(frames_folder, exist_ok=False)

        print("Starting lesson processing...")
        info = get_video_info(video_path)

        if info is None:
            return False, "Video could not be opened."

        if not extract_audio(video_path, audio_path):
            return False, "Audio extraction failed or the video has no audio."

        print("Transcribing teacher's voice...")
        transcript = transcribe_audio(audio_path)

        if not isinstance(transcript, list):
            return False, "Transcription returned an invalid result."

        if not transcript:
            return False, "Transcription returned no speech segments; lesson was not saved."

        print("Extracting video frames...")
        frames = extract_frames(
            video_path,
            output_folder=frames_folder,
            interval=10,
            include_metadata=True
        )

        if not frames:
            return False, "No video frames could be extracted."

        linked_transcript = _link_transcript_to_frames(transcript, frames)

        # Rule candidates retain the chart-frame references linked to their
        # source transcript segment, making later human review evidence-based.
        rules = extract_rule_candidates(linked_transcript)
        print("Trading rule candidates found:", len(rules))

        video_metadata = dict(info)
        video_metadata["lesson_artifacts"] = {
            "artifact_directory": output_folder,
            "audio_path": audio_path,
            "lesson_data_path": output_path
        }

        lesson_id = save_lesson_with_rules(
            lesson_name,
            linked_transcript,
            video_metadata,
            frames,
            rules
        )

        result = {
            "lesson_id": lesson_id,
            "lesson_key": lesson_key,
            "lesson_name": lesson_name,
            "video": os.path.abspath(video_path),
            "video_info": video_metadata,
            "transcript": linked_transcript,
            "frames": frames,
            "rules": rules,
            "artifacts": {
                "directory": output_folder,
                "audio": audio_path,
                "data": output_path
            }
        }

        try:
            with open(output_path, "w", encoding="utf-8") as file:
                json.dump(result, file, ensure_ascii=False, indent=4)
        except OSError as error:
            message = (
                f"Lesson saved to database (ID: {lesson_id}), but JSON export failed: {error}"
            )
            print(message)
            return True, message

        print("Lesson processed and saved to database!")
        print("Lesson ID:", lesson_id)
        return True, f"Lesson processed successfully. Lesson ID: {lesson_id}"

    except Exception as error:
        print(f"Lesson processing failed: {error}")
        return False, f"Lesson processing failed: {error}"


if __name__ == "__main__":
    print("Lesson Processor Ready")
