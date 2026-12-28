"""Restartable orchestration for the real lesson-learning pipeline."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from chunked_transcription import transcribe_audio_checkpointed
from evidence_alignment import summarize_evidence_alignment
from lesson_database import initialize_database, save_lesson_with_rules
from completed_job_integrity import verify_completed_job
from processing_jobs import (
    STAGES, ProcessingJobError, begin_stage, complete_stage, create_job,
    fail_job, fail_stage, get_job, resume_job, validate_job_source,
)
from rule_extractor import extract_rule_candidates
from video_processor import FFMPEG_EXE, extract_audio, get_video_info
from visual_analyzer import extract_frames
from strategy_clip_builder import build_strategy_clips, propose_teaching_windows


def _link_transcript_to_frames(transcript, frames):
    """Load the legacy linker only when the evidence-linking stage is reached."""
    from lesson_processor import _link_transcript_to_frames as link_evidence
    return link_evidence(transcript, frames)


def _write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, target)
    return str(target)


def _read_json(path):
    with open(path, "r", encoding="utf-8") as stream:
        return json.load(stream)


def _stage_artifact_paths(output):
    """Return all file-backed checkpoints, including the transcription manifest."""
    paths = {
        key: value for key, value in output.items()
        if (key.endswith("_path") or key == "checkpoint_manifest")
        and isinstance(value, str)
    }
    for index, value in enumerate(output.get("artifact_paths", [])):
        if isinstance(value, str):
            paths[f"artifact_{index:04d}_path"] = value
    return paths


def _nested_json_file_paths(json_path):
    """Find frame/image file references stored inside a JSON artifact."""
    try:
        payload = _read_json(json_path)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ProcessingJobError(
            f"JSON stage artifact is unreadable: {json_path}."
        ) from error

    resolved_json_path = Path(json_path).resolve()
    artifact_root = next(
        (
            parent for parent in resolved_json_path.parents
            if len(parent.name) == 32
            and all(character in "0123456789abcdef" for character in parent.name)
        ),
        None,
    )
    if artifact_root is None:
        raise ProcessingJobError(
            "JSON stage artifact is not located inside a recognized job directory."
        )
    found = set()

    def visit(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "path" and isinstance(child, str) and child.strip():
                    candidate = Path(child).resolve()
                    try:
                        candidate.relative_to(artifact_root)
                    except ValueError as error:
                        raise ProcessingJobError(
                            "Nested stage artifact path escapes its job directory."
                        ) from error
                    found.add(str(candidate))
                else:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(payload)
    return sorted(found)


def _collect_nested_artifact_digests(paths):
    nested = {}
    for key, value in paths.items():
        artifact = Path(value)
        if artifact.suffix.lower() != ".json":
            continue
        for nested_path in _nested_json_file_paths(artifact):
            nested_file = Path(nested_path)
            if not nested_file.is_file():
                raise ProcessingJobError(
                    f"Nested stage artifact referenced by {key} is missing."
                )
            nested[nested_path] = _sha256_file(nested_file)
    return nested


def _strategy_clip_manifest_core_sha256(path):
    """Fingerprint immutable clip-manifest content, excluding translation sidecars."""
    manifest = _read_json(path)
    if not isinstance(manifest, dict):
        raise ProcessingJobError(f"Strategy clip manifest is invalid: {path}.")
    core = dict(manifest)
    core.pop("transcript_translation", None)
    segments = core.get("transcript_segments")
    if isinstance(segments, list):
        core["transcript_segments"] = [
            {
                key: value for key, value in segment.items()
                if key not in {
                    "english_translation", "translation_status",
                    "translation_uncertain_terms",
                }
            } if isinstance(segment, dict) else segment
            for segment in segments
        ]
    payload = json.dumps(
        core, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _has_valid_clip_translation_sidecar(path):
    """Validate a legacy translated manifest before accepting its changed file hash."""
    try:
        manifest = _read_json(path)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(manifest, dict):
        return False
    segments = manifest.get("transcript_segments")
    metadata = manifest.get("transcript_translation")
    if not isinstance(segments, list) or not segments or not isinstance(metadata, dict):
        return False
    if (
        metadata.get("status") != "complete"
        or metadata.get("original_transcript_preserved") is not True
        or metadata.get("target_language") != "en"
        or not isinstance(metadata.get("translation_model"), str)
        or not metadata.get("translation_model").strip()
    ):
        return False
    original = []
    sidecar = []
    for segment in segments:
        if not isinstance(segment, dict):
            return False
        english = segment.get("english_translation")
        if not isinstance(english, str) or not english.strip():
            return False
        original.append({
            key: value for key, value in segment.items()
            if key not in {
                "english_translation", "translation_status",
                "translation_uncertain_terms",
            }
        })
        sidecar.append({
            "english_translation": segment.get("english_translation"),
            "translation_status": segment.get("translation_status"),
            "translation_uncertain_terms": segment.get("translation_uncertain_terms"),
        })
    canonical = lambda value: json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    source_digest = hashlib.sha256(canonical(original)).hexdigest()
    sidecar_digest = hashlib.sha256(canonical(sidecar)).hexdigest()
    return (
        metadata.get("source_transcript_sha256") == source_digest
        and metadata.get("translation_output_sha256") == sidecar_digest
    )


def _seal_stage_artifacts(output):
    """Attach SHA-256 digests to stage files and nested chart-image artifacts."""
    sealed = dict(output)
    paths = _stage_artifact_paths(sealed)
    digests = {}
    for key, value in paths.items():
        path = Path(value)
        if not path.is_file():
            raise ProcessingJobError(f"Stage artifact is missing: {key}.")
        digests[key] = _sha256_file(path)
    sealed["artifact_sha256"] = digests
    sealed["artifact_semantic_sha256"] = {
        key: _strategy_clip_manifest_core_sha256(value)
        for key, value in paths.items()
        if Path(value).name == "clip_manifest.json"
    }
    sealed["nested_artifact_sha256"] = _collect_nested_artifact_digests(paths)
    return sealed


def _verify_stage_artifacts(output, stage):
    """Reject missing, changed, or unsealed files when reusing a completed stage."""
    paths = _stage_artifact_paths(output)
    if not paths:
        return
    digests = output.get("artifact_sha256")
    if not isinstance(digests, dict):
        raise ProcessingJobError(
            f"Saved artifacts for completed stage {stage} have no integrity checkpoint; restart this job."
        )
    for key, path_value in paths.items():
        expected = digests.get(key)
        if not isinstance(expected, str) or len(expected) != 64:
            raise ProcessingJobError(f"Saved artifact checksum for {stage}.{key} is missing or invalid.")
        path = Path(path_value)
        if not path.is_file():
            raise ProcessingJobError(f"Saved artifact for completed stage {stage}.{key} is missing or changed.")
        actual_digest = _sha256_file(path)
        if actual_digest != expected:
            if path.name != "clip_manifest.json":
                raise ProcessingJobError(f"Saved artifact for completed stage {stage}.{key} is missing or changed.")
            semantic = output.get("artifact_semantic_sha256")
            expected_semantic = semantic.get(key) if isinstance(semantic, dict) else None
            if isinstance(expected_semantic, str) and len(expected_semantic) == 64:
                if _strategy_clip_manifest_core_sha256(path) != expected_semantic:
                    raise ProcessingJobError(f"Saved artifact for completed stage {stage}.{key} is missing or changed.")
            elif not _has_valid_clip_translation_sidecar(path):
                raise ProcessingJobError(f"Saved artifact for completed stage {stage}.{key} is missing or changed.")

    expected_nested = output.get("nested_artifact_sha256")
    if not isinstance(expected_nested, dict):
        raise ProcessingJobError(
            f"Nested artifacts for completed stage {stage} have no integrity checkpoint; restart this job."
        )
    actual_nested = _collect_nested_artifact_digests(paths)
    if actual_nested != expected_nested:
        raise ProcessingJobError(
            f"Nested chart/image artifacts for completed stage {stage} are missing or changed."
        )


def _run_stage(job_id, stage, operation):
    current = get_job(job_id)
    record = next(item for item in current["stages"] if item["stage_name"] == stage)
    if record["status"] == "completed":
        output = record.get("output")
        if not isinstance(output, dict):
            raise ProcessingJobError(f"Saved output for {stage} is missing or invalid.")
        _verify_stage_artifacts(output, stage)
        return output

    begin_stage(job_id, stage)
    try:
        output = operation()
        if not isinstance(output, dict):
            raise ProcessingJobError(f"Stage {stage} did not return a checkpoint object.")
        output = _seal_stage_artifacts(output)
        complete_stage(job_id, stage, output)
        return output
    except Exception as error:
        try:
            fail_stage(job_id, stage, str(error))
        except ProcessingJobError:
            pass
        raise


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _normalize_market_type(market_type):
    """Accept explicit Live Forex or Live Binary Options source lessons; reject OTC."""
    if not isinstance(market_type, str):
        raise ValueError("Choose an explicit Live Forex or Live Binary Options source; OTC is disabled.")
    normalized = market_type.casefold().strip()
    if normalized not in ("forex", "binary_options_live"):
        raise ValueError("Only Live Forex or Live Binary Options source lessons are supported; OTC is disabled.")
    return normalized




def process_lesson_resumable(
    video_path,
    lesson_name="Trading Lesson",
    market_type=None,
    job_id=None,
    audio_track_index=0,
):
    """Run or resume the actual lesson pipeline using durable stage checkpoints.

    The caller may retain job_id and pass it again after an interruption.
    Completed stages are reused only when their persisted artifacts still exist.
    """
    if not isinstance(video_path, str) or not os.path.isfile(video_path):
        return False, "Video file does not exist.", None
    try:
        market_type = _normalize_market_type(market_type)
        if isinstance(audio_track_index, bool) or not isinstance(audio_track_index, int) or audio_track_index < 0:
            raise ValueError("Audio track selection must be a non-negative track number.")
    except ValueError as error:
        return False, str(error), None

    initialize_database()
    try:
        if job_id is None:
            job = create_job(
                video_path, lesson_name, market_type=market_type,
                audio_track_index=audio_track_index,
            )
            job_id = job["job_id"]
            try:
                video_path = validate_job_source(job, video_path)
            except ProcessingJobError as error:
                fail_job(job_id, str(error))
                return False, str(error), job_id
        else:
            job = get_job(job_id)
            if job is None:
                return False, "Processing job was not found.", job_id
            if job.get("market_type", "binary_options_live") != market_type:
                return False, "Selected source market does not match this saved Job ID.", job_id
            # A resumed job keeps its original lesson identity even if the
            # browser form was edited after the first submission.
            lesson_name = job["lesson_name"]
            try:
                video_path = validate_job_source(job, video_path)
            except ProcessingJobError as error:
                return False, str(error), job_id
            if job["status"] != "completed":
                resume_job(job_id)

        job = get_job(job_id)
        if job["status"] == "completed":
            lesson_id = verify_completed_job(job, job_id)
            return True, f"Lesson already completed. Lesson ID: {lesson_id}", job_id

        output_dir = Path("lesson_output") / job_id
        frames_dir = output_dir / "frames"
        audio_path = output_dir / "lesson_audio.wav"
        transcript_path = output_dir / "transcript.json"
        frames_path = output_dir / "frames.json"
        linked_path = output_dir / "linked_transcript.json"
        rules_path = output_dir / "rule_candidates.json"
        lesson_data_path = output_dir / "lesson_data.json"
        output_dir.mkdir(parents=True, exist_ok=True)
        frames_dir.mkdir(parents=True, exist_ok=True)

        def inspect():
            info = get_video_info(video_path)
            if not isinstance(info, dict):
                raise RuntimeError("Video could not be opened or metadata is invalid.")
            return {"video_info": info}

        info = _run_stage(job_id, "inspect_video", inspect)["video_info"]

        def extract_sound():
            if not extract_audio(video_path, str(audio_path), audio_track_index):
                raise RuntimeError("Selected audio track could not be extracted.")
            return {"audio_path": str(audio_path), "audio_track_index": audio_track_index}

        audio_result = _run_stage(job_id, "extract_audio", extract_sound)
        if audio_result.get("audio_track_index") != audio_track_index:
            raise ProcessingJobError(
                "This Job ID was created with a different audio track. Start a new Job ID "
                "to change tracks; the original audio checkpoint will not be silently reused."
            )
        audio_file = audio_result["audio_path"]
        if not os.path.isfile(audio_file):
            raise RuntimeError("Saved audio checkpoint is missing; refusing to skip extraction.")

        def transcribe():
            chunked = transcribe_audio_checkpointed(
                audio_file, output_dir / "transcription_checkpoints",
                chunk_seconds=60, overlap_seconds=3
            )
            transcript = chunked["transcript"]
            if not isinstance(transcript, list) or not transcript:
                raise RuntimeError("Transcription returned no valid speech segments.")
            return {
                "transcript_path": _write_json(transcript_path, transcript),
                "segment_count": len(transcript),
                "audio_duration": chunked["audio_duration"],
                "chunk_count": chunked["chunk_count"],
                "completed_chunk_count": chunked["completed_chunk_count"],
                "coverage_complete": chunked["coverage_complete"],
                "checkpoint_manifest": chunked["checkpoint_manifest"],
            }

        transcript_result = _run_stage(job_id, "transcribe_audio", transcribe)
        if transcript_result.get("coverage_complete") is not True:
            raise RuntimeError("Audio transcription coverage is not confirmed complete.")
        transcript_file = transcript_result["transcript_path"]
        transcript = None
        if os.path.isfile(transcript_file):
            try:
                transcript = _read_json(transcript_file)
            except (OSError, json.JSONDecodeError):
                transcript = None
        if not isinstance(transcript, list) or not transcript:
            # The aggregate JSON can be rebuilt from individually completed
            # audio chunks without running Whisper again.
            rebuilt = transcribe_audio_checkpointed(
                audio_file, output_dir / "transcription_checkpoints",
                chunk_seconds=60, overlap_seconds=3
            )
            if rebuilt.get("coverage_complete") is not True or not rebuilt["transcript"]:
                raise RuntimeError("Saved transcript is invalid and chunk checkpoints cannot rebuild it.")
            transcript = rebuilt["transcript"]
            _write_json(transcript_file, transcript)

        def sample_frames():
            frame_result = extract_frames(
                video_path, output_folder=str(frames_dir),
                interval=5, include_metadata=True, include_diagnostics=True
            )
            if not isinstance(frame_result, dict):
                raise RuntimeError("Frame extraction did not return coverage diagnostics.")
            frames = frame_result.get("frames")
            diagnostics = frame_result.get("diagnostics")
            if not isinstance(frames, list) or not frames:
                raise RuntimeError("No video frames could be extracted.")
            if not isinstance(diagnostics, dict) or diagnostics.get("coverage_complete") is not True:
                raise RuntimeError("Frame extraction coverage could not be confirmed.")
            return {
                "frames_path": _write_json(frames_path, frames),
                "frame_count": len(frames),
                "frame_diagnostics": diagnostics,
            }

        frames_result = _run_stage(job_id, "extract_frames", sample_frames)
        if not os.path.isfile(frames_result["frames_path"]):
            raise RuntimeError("Saved frame checkpoint is missing.")
        frames = _read_json(frames_result["frames_path"])
        if not isinstance(frames, list) or not frames:
            raise RuntimeError("Saved frame checkpoint is invalid.")

        # Persist frame coverage metadata alongside the frame manifest for audit.
        _write_json(output_dir / "frame_coverage.json", frames_result.get("frame_diagnostics", {}))

        def link_evidence():
            linked_segments = _link_transcript_to_frames(transcript, frames)
            diagnostics = summarize_evidence_alignment(linked_segments)
            return {
                "linked_path": _write_json(linked_path, linked_segments),
                "alignment_diagnostics": diagnostics,
                "diagnostics_path": _write_json(
                    output_dir / "evidence_alignment.json", diagnostics
                ),
            }

        linked_result = _run_stage(job_id, "link_evidence", link_evidence)
        linked = _read_json(linked_result["linked_path"])
        alignment_diagnostics = linked_result.get("alignment_diagnostics")
        if not isinstance(alignment_diagnostics, dict):
            alignment_diagnostics = summarize_evidence_alignment(linked)
            _write_json(output_dir / "evidence_alignment.json", alignment_diagnostics)

        rules_result = _run_stage(
            job_id, "extract_candidates",
            lambda: {"rules_path": _write_json(
                rules_path, extract_rule_candidates(linked)
            )}
        )
        rules = _read_json(rules_result["rules_path"])

        video_metadata = dict(info)
        video_metadata["market_type"] = market_type
        video_metadata["audio_track_index"] = audio_track_index
        video_metadata["transcription_review_status"] = "needs_audio_review"
        video_metadata["lesson_artifacts"] = {
            "artifact_directory": str(output_dir),
            "audio_path": audio_file,
            "lesson_data_path": str(lesson_data_path),
            "processing_job_id": job_id,
            "original_video_path": os.path.abspath(video_path),
            "source_video_sha256": _sha256_file(video_path),
        }

        def save():
            lesson_id = save_lesson_with_rules(
                lesson_name, linked, video_metadata, frames, rules,
                market_type, processing_job_id=job_id
            )
            result = {
                "lesson_id": lesson_id,
                "processing_job_id": job_id,
                "lesson_name": lesson_name,
                "video": os.path.abspath(video_path),
                "video_info": video_metadata,
                "transcript": linked,
                "frames": frames,
                "rules": rules,
                "artifacts": {
                    "directory": str(output_dir),
                    "audio": audio_file,
                    "data": str(lesson_data_path),
                },
            }
            _write_json(lesson_data_path, result)
            lesson_data_sha256 = _sha256_file(lesson_data_path)
            return {
                "lesson_id": lesson_id,
                "lesson_data_path": str(lesson_data_path),
                "lesson_data_sha256": lesson_data_sha256,
            }

        saved = _run_stage(job_id, "save_lesson", save)

        review_windows_path = output_dir / "proposed_review_windows.json"

        def build_windows():
            duration = info.get("duration")
            if duration is None:
                fps = info.get("fps")
                frame_total = info.get("frames")
                if isinstance(fps, (int, float)) and fps > 0 and isinstance(frame_total, (int, float)):
                    duration = frame_total / fps
            if not isinstance(duration, (int, float)) or duration <= 0:
                raise RuntimeError("Video duration is unavailable; cannot build timestamped teaching windows.")
            windows = propose_teaching_windows(transcript, float(duration))
            if not windows:
                raise RuntimeError("No timestamped teaching windows could be proposed from the lesson transcript.")
            return {
                "review_windows_path": _write_json(review_windows_path, windows),
                "window_count": len(windows),
                "duration_seconds": float(duration),
                "status": "review_windows_only_not_strategy_labels",
            }

        windows_result = _run_stage(job_id, "build_teaching_windows", build_windows)
        windows = _read_json(windows_result["review_windows_path"])

        clip_output_dir = output_dir / "strategy_clips"

        def extract_clips():
            index = build_strategy_clips(
                video_path, windows, transcript, clip_output_dir, frames,
                market_type=market_type, lesson_id=str(saved["lesson_id"]),
                ffmpeg=FFMPEG_EXE, source_audio_path=audio_file,
            )
            index_path = clip_output_dir / "clip_index.json"
            artifact_paths = [str(index_path), windows_result["review_windows_path"]]
            for package in index.get("clips", []):
                for key in ("video", "audio", "manifest"):
                    value = package.get(key)
                    if isinstance(value, str):
                        artifact_paths.append(value)
            return {
                "clip_index_path": str(index_path),
                "clip_count": index.get("clip_count", 0),
                "artifact_paths": artifact_paths,
                "understanding_status": "not_performed",
                "approved_for_signal_engine": False,
            }

        clips_result = _run_stage(job_id, "extract_strategy_clips", extract_clips)

        def understand_strategies():
            from teacher_learning_pipeline import run_teacher_learning
            return run_teacher_learning(
                clips_result["clip_index_path"],
                output_dir / "strategy_learning",
                market_type=market_type,
                analysis_model=os.environ.get("GEMINI_MODEL"),
                translation_model=os.environ.get("GEMINI_TRANSLATION_MODEL"),
                request_gate_db_path=Path.cwd() / "processing_jobs.sqlite3",
                # _run_stage already verified every clip/audio/manifest digest.
                clip_artifacts_verified=True,
            )

        learning_result = _run_stage(
            job_id, "understand_strategies", understand_strategies,
        )
        if learning_result.get("status") == "quarantined_non_binary_options_source":
            learning_message = (
                "Forex-source lesson is quarantined from Binary Options strategy learning; "
                "no strategy hypotheses or signals were created."
            )
        else:
            learning_message = (
                f"Strategy hypotheses saved: {learning_result.get('synthesis_count', 0)}. "
                "All hypotheses require human review; independent assessment is still pending."
            )
        return True, (
            f"Lesson processing completed. Lesson ID: {saved['lesson_id']}. "
            f"Timestamped clips: {clips_result['clip_count']}. "
            f"{learning_message}"
        ), job_id

    except Exception as error:
        if job_id:
            try:
                fail_job(job_id, str(error))
            except ProcessingJobError:
                pass
        return False, f"Lesson processing paused/failed: {error} (Job ID: {job_id})", job_id
