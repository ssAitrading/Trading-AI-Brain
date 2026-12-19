import hashlib
import json
import os
import uuid

from video_processor import extract_audio, get_video_info
from transcription import transcribe_audio
from visual_analyzer import extract_frames
from lesson_database import (
    get_lesson_evidence, initialize_database, save_lesson_with_rules,
    update_lesson_artifacts,
)
from rule_extractor import extract_rule_candidates


def _link_transcript_to_frames(transcript, frames, max_fallback_offset_seconds=5.0):
    """Attach valid frames without allowing malformed metadata to break linking."""
    import math

    def finite_number(value):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    fallback_limit = finite_number(max_fallback_offset_seconds)
    if fallback_limit is None or fallback_limit < 0:
        fallback_limit = 5.0

    valid_frames = []
    if isinstance(frames, list):
        for frame in frames:
            if not isinstance(frame, dict):
                continue
            timestamp = finite_number(frame.get("timestamp"))
            path = frame.get("path")
            if timestamp is None or not isinstance(path, str) or not path.strip():
                continue
            # Preserve visual-sampling provenance (for example fixed interval
            # vs scene-change capture) alongside the sanitized identity fields.
            normalized_frame = dict(frame)
            normalized_frame["path"] = path
            normalized_frame["timestamp"] = timestamp
            valid_frames.append(normalized_frame)

    linked_transcript = []
    for segment in transcript:
        # Keep one output entry per source segment so evidence indexes never shift.
        item = dict(segment) if isinstance(segment, dict) else {"text": ""}
        start = finite_number(item.get("start"))
        start = start if start is not None else 0.0
        end = finite_number(item.get("end"))
        end = end if end is not None else start
        if end < start:
            end = start

        # Store the sanitized values too; downstream persistence and review
        # must never receive malformed source timestamps.
        item["start"] = start
        item["end"] = end

        related = [
            frame for frame in valid_frames
            if start <= frame["timestamp"] <= end
        ]

        match_type = "within_segment"
        midpoint = (start + end) / 2
        if not related and valid_frames:
            nearest = min(
                valid_frames,
                key=lambda frame: abs(frame["timestamp"] - midpoint)
            )
            offset = nearest["timestamp"] - midpoint
            if abs(offset) <= fallback_limit:
                related = [nearest]
                match_type = "nearest_fallback"

        item["related_frames"] = [
            {
                **frame,
                "path": frame["path"],
                "timestamp": frame["timestamp"],
                "match_type": match_type,
                "offset_from_segment_midpoint_seconds": round(
                    frame["timestamp"] - midpoint, 3
                )
            }
            for frame in related
        ]
        linked_transcript.append(item)

    return linked_transcript



def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def restore_lesson_artifacts(lesson_id, video_path):
    """Recover audio and chart frames for an existing lesson without rerunning ASR."""
    try:
        if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
            return False, "A valid existing lesson ID is required."
        if not isinstance(video_path, str) or not os.path.isfile(video_path):
            return False, "Selected source video does not exist."

        initialize_database()
        source_lesson = get_lesson_evidence(lesson_id)
        if not isinstance(source_lesson, dict):
            return False, "Existing lesson could not be found."
        source_info = source_lesson.get("video_info")
        artifacts = (
            source_info.get("lesson_artifacts")
            if isinstance(source_info, dict) else None
        )
        expected_digest = (
            artifacts.get("source_video_sha256")
            if isinstance(artifacts, dict) else None
        )
        if (
            not isinstance(expected_digest, str)
            or len(expected_digest) != 64
            or any(character not in "0123456789abcdef" for character in expected_digest)
        ):
            return False, (
                "This older lesson has no saved source-video fingerprint. "
                "Its media cannot be safely restored; process it as a new lesson."
            )
        if _sha256_file(video_path) != expected_digest:
            return False, (
                "Selected video does not match this lesson's original source. "
                "No audio or chart frames were attached."
            )

        from video_processor import list_audio_tracks
        tracks = list_audio_tracks(video_path)
        stored_track_index = (
            source_info.get("audio_track_index")
            if isinstance(source_info, dict) else None
        )
        if stored_track_index is None:
            if len(tracks) != 1:
                return False, (
                    "This lesson has no saved audio-track selection and its source has "
                    "multiple tracks. Reprocess it as a new lesson and choose the correct track."
                )
            stored_track_index = 0
        if (isinstance(stored_track_index, bool)
                or not isinstance(stored_track_index, int)
                or stored_track_index < 0 or stored_track_index >= len(tracks)):
            return False, "Saved audio-track selection is invalid for this source video."

        output_folder = os.path.join(
            "lesson_output", f"recovered_{lesson_id}_{uuid.uuid4().hex}"
        )
        frames_folder = os.path.join(output_folder, "frames")
        audio_path = os.path.join(output_folder, "lesson_audio.wav")
        os.makedirs(frames_folder, exist_ok=False)

        info = get_video_info(video_path)
        if info is None:
            return False, "Selected source video could not be opened."
        if not extract_audio(video_path, audio_path, stored_track_index):
            return False, "Audio extraction failed or the selected video has no audio."

        frames = extract_frames(
            video_path, output_folder=frames_folder,
            interval=10, include_metadata=True
        )
        if not frames:
            return False, "No chart frames could be extracted from the selected video."

        updates = dict(info)
        updates["audio_track_index"] = stored_track_index
        updates["lesson_artifacts"] = {
            "artifact_directory": output_folder,
            "audio_path": audio_path,
            "original_video_path": os.path.abspath(video_path),
            "source_video_sha256": expected_digest,
            "recovered_without_retranscription": True,
        }
        if not update_lesson_artifacts(lesson_id, updates, frames):
            return False, "Existing lesson record was not found; no lesson data was changed."

        return True, (
            f"Source audio and {len(frames)} chart frames restored for Lesson #{lesson_id}. "
            "The saved transcript and trading rules were not reprocessed or changed."
        )
    except Exception as error:
        print(f"Lesson artifact recovery failed: {error}")
        return False, f"Lesson artifact recovery failed: {error}"


def process_lesson(video_path, lesson_name="Trading Lesson", market_type=None, audio_track_index=0):
    """
    Process one lesson into its own artifact directory.

    Each run receives a unique directory so repeated uploads cannot overwrite
    another lesson's audio, frames, or JSON result.
    """
    try:
        if not video_path or not os.path.isfile(video_path):
            return False, "Video file does not exist."

        if market_type is not None:
            if not isinstance(market_type, str) or market_type.casefold().strip() != "binary_options_live":
                return False, "Only live Binary Options lessons are supported; OTC is disabled."
            market_type = "binary_options_live"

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

        if isinstance(audio_track_index, bool) or not isinstance(audio_track_index, int) or audio_track_index < 0:
            return False, "Audio track index must be a non-negative integer."
        if not extract_audio(video_path, audio_path, audio_track_index):
            return False, "Audio extraction failed or the selected audio track is unavailable."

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
        video_metadata["market_type"] = market_type or "unknown"
        video_metadata["audio_track_index"] = audio_track_index
        # A successful ASR/persistence pipeline does not prove that the teacher's
        # words were understood correctly. Require source review for every ASR transcript.
        video_metadata["transcription_review_status"] = "needs_audio_review"
        video_metadata["lesson_artifacts"] = {
            "artifact_directory": output_folder,
            "audio_path": audio_path,
            "lesson_data_path": output_path,
            "original_video_path": os.path.abspath(video_path),
            "source_video_sha256": _sha256_file(video_path),
        }

        lesson_id = save_lesson_with_rules(
            lesson_name,
            linked_transcript,
            video_metadata,
            frames,
            rules,
            market_type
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
