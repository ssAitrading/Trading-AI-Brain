"""Durable, restartable lesson-processing job state.

This module tracks stage checkpoints only; it does not claim a stage is complete
until its caller has safely persisted the stage output and calls complete_stage.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path


DEFAULT_DB_PATH = "processing_jobs.sqlite3"
STAGES = (
    "inspect_video",
    "extract_audio",
    "transcribe_audio",
    "extract_frames",
    "link_evidence",
    "extract_candidates",
    "save_lesson",
    "build_teaching_windows",
    "extract_strategy_clips",
    "understand_strategies",
)
JOB_STATUSES = {"queued", "running", "completed", "failed"}
STAGE_STATUSES = {"pending", "running", "completed", "failed"}


class ProcessingJobError(ValueError):
    """Raised when a processing job request or transition is invalid."""


def _connect(db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def initialize_job_store(db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS processing_jobs (
                job_id TEXT PRIMARY KEY,
                lesson_name TEXT NOT NULL,
                video_path TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed')),
                current_stage TEXT,
                error TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        columns = {
            row["name"] for row in connection.execute(
                "PRAGMA table_info(processing_jobs)"
            ).fetchall()
        }
        if "source_sha256" not in columns:
            connection.execute(
                "ALTER TABLE processing_jobs ADD COLUMN source_sha256 TEXT"
            )
        if "market_type" not in columns:
            connection.execute(
                "ALTER TABLE processing_jobs ADD COLUMN market_type TEXT NOT NULL DEFAULT 'binary_options_live'"
            )
        if "audio_track_index" not in columns:
            connection.execute(
                "ALTER TABLE processing_jobs ADD COLUMN audio_track_index INTEGER NOT NULL DEFAULT 0"
            )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS processing_job_stages (
                job_id TEXT NOT NULL,
                stage_name TEXT NOT NULL,
                stage_order INTEGER NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','running','completed','failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                output_json TEXT,
                error TEXT,
                started_at TEXT,
                completed_at TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(job_id, stage_name),
                FOREIGN KEY(job_id) REFERENCES processing_jobs(job_id) ON DELETE CASCADE
            )
        """)
        # Add newly introduced stages to legacy in-progress jobs without
        # rewriting completed historical jobs or disturbing existing checkpoints.
        active_jobs = connection.execute(
            "SELECT job_id FROM processing_jobs WHERE status != 'completed'"
        ).fetchall()
        for job_row in active_jobs:
            existing = {
                row["stage_name"] for row in connection.execute(
                    "SELECT stage_name FROM processing_job_stages WHERE job_id = ?",
                    (job_row["job_id"],),
                ).fetchall()
            }
            for stage_order, stage_name in enumerate(STAGES):
                if stage_name not in existing:
                    connection.execute(
                        """INSERT OR IGNORE INTO processing_job_stages
                           (job_id, stage_name, stage_order, status)
                           VALUES (?, ?, ?, 'pending')""",
                        (job_row["job_id"], stage_name, stage_order),
                    )

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_processing_jobs_status
            ON processing_jobs(status, updated_at)
        """)


def create_job(video_path, lesson_name="Trading Lesson", db_path=DEFAULT_DB_PATH,
               market_type="binary_options_live", audio_track_index=0):
    if not isinstance(video_path, str) or not video_path.strip():
        raise ProcessingJobError("video_path is required.")
    if not isinstance(lesson_name, str) or not lesson_name.strip():
        raise ProcessingJobError("lesson_name is required.")
    if not isinstance(market_type, str) or market_type.casefold().strip() not in (
        "binary_options_live", "forex"
    ):
        raise ProcessingJobError("Lesson source must be Live Forex or Live Binary Options; OTC is disabled.")
    market_type = market_type.casefold().strip()
    if isinstance(audio_track_index, bool) or not isinstance(audio_track_index, int) or audio_track_index < 0:
        raise ProcessingJobError("audio_track_index must be a non-negative integer.")
    initialize_job_store(db_path)
    job_id = uuid.uuid4().hex
    absolute_video_path = os.path.abspath(video_path)
    source_sha256 = (
        _sha256_file(absolute_video_path)
        if os.path.isfile(absolute_video_path) else None
    )
    with _connect(db_path) as connection:
        connection.execute(
            """INSERT INTO processing_jobs
               (job_id, lesson_name, video_path, source_sha256, market_type, audio_track_index, status)
               VALUES (?, ?, ?, ?, ?, ?, 'queued')""",
            (job_id, lesson_name.strip(), absolute_video_path, source_sha256, market_type, audio_track_index),
        )
        connection.executemany(
            """INSERT INTO processing_job_stages
               (job_id, stage_name, stage_order, status)
               VALUES (?, ?, ?, 'pending')""",
            [(job_id, name, index) for index, name in enumerate(STAGES)],
        )
    return get_job(job_id, db_path)


def _decode_stage(row):
    result = dict(row)
    raw = result.pop("output_json", None)
    try:
        result["output"] = json.loads(raw) if raw is not None else None
    except (TypeError, json.JSONDecodeError):
        result["output"] = None
        result["output_corrupt"] = True
    return result


def get_job(job_id, db_path=DEFAULT_DB_PATH):
    if not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ProcessingJobError("Invalid processing job ID.")
    initialize_job_store(db_path)
    with _connect(db_path) as connection:
        job = connection.execute(
            "SELECT * FROM processing_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if job is None:
            return None
        stages = connection.execute(
            "SELECT * FROM processing_job_stages WHERE job_id = ? ORDER BY stage_order",
            (job_id,),
        ).fetchall()
    result = dict(job)
    result["stages"] = [_decode_stage(row) for row in stages]
    result["completed_stages"] = [
        stage["stage_name"] for stage in result["stages"]
        if stage["status"] == "completed"
    ]
    result["next_stage"] = next(
        (stage["stage_name"] for stage in result["stages"]
         if stage["status"] != "completed"),
        None,
    )
    return result


def validate_job_source(job, selected_video_path):
    """Return the original path only when both files match the creation-time fingerprint."""
    expected = job.get("source_sha256")
    if not isinstance(expected, str) or len(expected) != 64:
        raise ProcessingJobError(
            "This job has no original video fingerprint; safe resume is not "
            "possible. Start a new job with the original video."
        )
    saved_path = job["video_path"]
    if not os.path.isfile(saved_path):
        raise ProcessingJobError(
            "Original video for this job is missing; safe resume is not possible."
        )
    saved_digest = _sha256_file(saved_path)
    if saved_digest != expected:
        raise ProcessingJobError(
            "The original video stored for this job has changed; safe resume "
            "is not possible."
        )
    try:
        same_source = os.path.samefile(saved_path, selected_video_path)
    except OSError:
        same_source = os.path.abspath(saved_path) == os.path.abspath(selected_video_path)
    if not same_source and _sha256_file(selected_video_path) != expected:
        raise ProcessingJobError(
            "Selected video does not match the original source for this job."
        )
    return saved_path


def begin_stage(job_id, stage_name, db_path=DEFAULT_DB_PATH):
    if stage_name not in STAGES:
        raise ProcessingJobError("Unknown processing stage.")
    initialize_job_store(db_path)
    with _connect(db_path) as connection:
        job = connection.execute(
            "SELECT status FROM processing_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if job is None:
            raise ProcessingJobError("Processing job does not exist.")
        stage = connection.execute(
            "SELECT stage_order, status FROM processing_job_stages WHERE job_id = ? AND stage_name = ?",
            (job_id, stage_name),
        ).fetchone()
        if stage is None:
            raise ProcessingJobError("Processing stage does not exist.")
        earlier = connection.execute(
            """SELECT stage_name FROM processing_job_stages
               WHERE job_id = ? AND stage_order < ? AND status != 'completed'
               ORDER BY stage_order LIMIT 1""",
            (job_id, stage["stage_order"]),
        ).fetchone()
        if earlier:
            raise ProcessingJobError(f"Cannot start {stage_name}; earlier stage {earlier['stage_name']} is incomplete.")
        if stage["status"] == "completed":
            raise ProcessingJobError("Completed stages cannot be started again.")
        connection.execute(
            """UPDATE processing_job_stages
               SET status='running', attempts=attempts+1, error=NULL,
                   started_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP
               WHERE job_id=? AND stage_name=?""",
            (job_id, stage_name),
        )
        connection.execute(
            """UPDATE processing_jobs SET status='running', current_stage=?,
               error=NULL, updated_at=CURRENT_TIMESTAMP WHERE job_id=?""",
            (stage_name, job_id),
        )
    return get_job(job_id, db_path)


def complete_stage(job_id, stage_name, output=None, db_path=DEFAULT_DB_PATH):
    if stage_name not in STAGES:
        raise ProcessingJobError("Unknown processing stage.")
    try:
        encoded = json.dumps(output, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ProcessingJobError(f"Stage output must be JSON-safe: {error}") from error
    initialize_job_store(db_path)
    with _connect(db_path) as connection:
        stage = connection.execute(
            "SELECT status, stage_order FROM processing_job_stages WHERE job_id=? AND stage_name=?",
            (job_id, stage_name),
        ).fetchone()
        if stage is None:
            raise ProcessingJobError("Processing stage does not exist.")
        if stage["status"] != "running":
            raise ProcessingJobError("Only a running stage can be completed.")
        earlier = connection.execute(
            """SELECT 1 FROM processing_job_stages
               WHERE job_id=? AND stage_order < ? AND status != 'completed' LIMIT 1""",
            (job_id, stage["stage_order"]),
        ).fetchone()
        if earlier:
            raise ProcessingJobError("Cannot complete a stage while an earlier stage is incomplete.")
        connection.execute(
            """UPDATE processing_job_stages
               SET status='completed', output_json=?, error=NULL,
                   completed_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP
               WHERE job_id=? AND stage_name=?""",
            (encoded, job_id, stage_name),
        )
        remaining = connection.execute(
            "SELECT COUNT(*) FROM processing_job_stages WHERE job_id=? AND status != 'completed'",
            (job_id,),
        ).fetchone()[0]
        next_stage = connection.execute(
            """SELECT stage_name FROM processing_job_stages
               WHERE job_id=? AND status != 'completed' ORDER BY stage_order LIMIT 1""",
            (job_id,),
        ).fetchone()
        connection.execute(
            """UPDATE processing_jobs SET status=?, current_stage=?,
               updated_at=CURRENT_TIMESTAMP WHERE job_id=?""",
            ("completed" if remaining == 0 else "running",
             next_stage["stage_name"] if next_stage else None, job_id),
        )
    return get_job(job_id, db_path)


def fail_stage(job_id, stage_name, error, db_path=DEFAULT_DB_PATH):
    if stage_name not in STAGES:
        raise ProcessingJobError("Unknown processing stage.")
    message = str(error).strip()[:2000] or "Unknown processing error"
    initialize_job_store(db_path)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """UPDATE processing_job_stages SET status='failed', error=?,
               updated_at=CURRENT_TIMESTAMP
               WHERE job_id=? AND stage_name=? AND status='running'""",
            (message, job_id, stage_name),
        )
        if cursor.rowcount != 1:
            raise ProcessingJobError("Only a running stage can be marked failed.")
        connection.execute(
            """UPDATE processing_jobs SET status='failed', error=?,
               current_stage=?, updated_at=CURRENT_TIMESTAMP WHERE job_id=?""",
            (message, stage_name, job_id),
        )
    return get_job(job_id, db_path)


def fail_job(job_id, error, db_path=DEFAULT_DB_PATH):
    """Mark a job failed when processing exits before a stage can record failure."""
    if not isinstance(job_id, str) or not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ProcessingJobError("Invalid processing job ID.")
    message = str(error).strip()[:2000] or "Unknown processing error"
    initialize_job_store(db_path)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """UPDATE processing_jobs SET status='failed', error=?,
               updated_at=CURRENT_TIMESTAMP WHERE job_id=?
               AND status != 'completed'""",
            (message, job_id),
        )
        if cursor.rowcount != 1:
            raise ProcessingJobError(
                "Job does not exist or is already completed."
            )
    return get_job(job_id, db_path)


def resume_job(job_id, db_path=DEFAULT_DB_PATH):
    """Return incomplete stage to pending after interruption; completed outputs remain."""
    job = get_job(job_id, db_path)
    if job is None:
        raise ProcessingJobError("Processing job does not exist.")
    if job["status"] == "completed":
        return job
    with _connect(db_path) as connection:
        connection.execute(
            """UPDATE processing_job_stages SET status='pending', error=NULL,
               started_at=NULL, updated_at=CURRENT_TIMESTAMP
               WHERE job_id=? AND status IN ('running','failed')""",
            (job_id,),
        )
        connection.execute(
            """UPDATE processing_jobs SET status='queued', error=NULL,
               current_stage=NULL, updated_at=CURRENT_TIMESTAMP WHERE job_id=?""",
            (job_id,),
        )
    return get_job(job_id, db_path)


def list_recoverable_jobs(db_path=DEFAULT_DB_PATH):
    initialize_job_store(db_path)
    with _connect(db_path) as connection:
        rows = connection.execute(
            """SELECT job_id FROM processing_jobs
               WHERE status IN ('queued','running','failed')
               ORDER BY updated_at, created_at"""
        ).fetchall()
    return [get_job(row["job_id"], db_path) for row in rows]
