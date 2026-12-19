"""Integrity checks for jobs whose processing ledger says they completed."""
import hashlib
import json
import re
from pathlib import Path

from lesson_database import get_lesson_id_by_processing_job_id
from processing_jobs import ProcessingJobError


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_completed_job(job, job_id):
    """Fail closed unless the final artifact and database lesson both verify."""
    stages = job.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ProcessingJobError("Completed job has no valid stage ledger.")
    save_stage = next(
        (item for item in stages if item.get("stage_name") == "save_lesson"),
        None,
    )
    if not isinstance(save_stage, dict) or save_stage.get("status") != "completed":
        raise ProcessingJobError("Job is marked completed but its save stage is not complete.")

    output = save_stage.get("output")
    if not isinstance(output, dict):
        raise ProcessingJobError("Completed job has no valid saved lesson checkpoint.")
    lesson_id = output.get("lesson_id")
    if isinstance(lesson_id, bool) or not isinstance(lesson_id, int) or lesson_id <= 0:
        raise ProcessingJobError("Completed job has an invalid lesson ID.")

    expected_path = Path("lesson_output") / job_id / "lesson_data.json"
    recorded_path = output.get("lesson_data_path")
    if not isinstance(recorded_path, str) or Path(recorded_path) != expected_path:
        raise ProcessingJobError("Completed job points to an unexpected lesson artifact path.")
    if not expected_path.is_file():
        raise ProcessingJobError("Completed lesson artifact is missing; integrity check failed.")

    expected_sha256 = output.get("lesson_data_sha256")
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ProcessingJobError("Completed lesson artifact has a missing or invalid SHA-256 checkpoint.")

    try:
        with expected_path.open("r", encoding="utf-8") as stream:
            lesson_data = json.load(stream)
        digest = _sha256_file(expected_path)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ProcessingJobError(
            "Completed lesson artifact is unreadable or corrupt; integrity check failed."
        ) from error

    if digest != expected_sha256:
        raise ProcessingJobError("Completed lesson artifact SHA-256 mismatch; integrity check failed.")

    if (
        not isinstance(lesson_data, dict)
        or lesson_data.get("processing_job_id") != job_id
        or lesson_data.get("lesson_id") != lesson_id
        or not isinstance(lesson_data.get("transcript"), list)
        or not isinstance(lesson_data.get("frames"), list)
    ):
        raise ProcessingJobError(
            "Completed lesson artifact does not match its job checkpoint."
        )

    database_lesson_id = get_lesson_id_by_processing_job_id(job_id)
    if database_lesson_id != lesson_id:
        raise ProcessingJobError(
            "Completed lesson database record is missing or mismatched; integrity check failed."
        )
    return lesson_id
