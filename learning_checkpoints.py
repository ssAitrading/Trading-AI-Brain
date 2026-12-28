"""SQLite-backed per-item checkpoints for long-running teacher-learning workflows.

A checkpoint is reusable only while its input fingerprint is unchanged. Running
items have expiring leases so a process crash does not strand work forever.
"""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


DEFAULT_DB_PATH = "processing_jobs.sqlite3"


class LearningCheckpointError(ValueError):
    """Raised for invalid checkpoint requests or state transitions."""


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.astimezone(timezone.utc).isoformat()


def _connect(db_path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


def initialize_checkpoint_store(db_path=DEFAULT_DB_PATH):
    with _connect(db_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS learning_checkpoints (
                job_id TEXT NOT NULL,
                workflow TEXT NOT NULL,
                item_key TEXT NOT NULL,
                input_sha256 TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','running','completed','failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                output_json TEXT,
                error TEXT,
                retry_at TEXT,
                retryable INTEGER NOT NULL DEFAULT 1,
                lease_until TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(job_id, workflow, item_key)
            )
        """)
        columns = {
            row["name"] for row in connection.execute(
                "PRAGMA table_info(learning_checkpoints)"
            ).fetchall()
        }
        if "retryable" not in columns:
            connection.execute(
                "ALTER TABLE learning_checkpoints ADD COLUMN retryable INTEGER NOT NULL DEFAULT 1"
            )
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_learning_checkpoints_ready
            ON learning_checkpoints(job_id, workflow, status, retry_at)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS teacher_translation_cache (
                source_sha256 TEXT NOT NULL,
                segment_sha256 TEXT NOT NULL,
                translation_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(source_sha256, segment_sha256)
            )
        """)


def _decode(row):
    if row is None:
        return None
    result = dict(row)
    raw = result.pop("output_json")
    try:
        result["output"] = json.loads(raw) if raw is not None else None
    except json.JSONDecodeError:
        result["output"] = None
        result["output_corrupt"] = True
    return result


def ensure_checkpoint(job_id, workflow, item_key, input_sha256, db_path=DEFAULT_DB_PATH):
    values = (job_id, workflow, item_key, input_sha256)
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise LearningCheckpointError("job_id, workflow, item_key and input_sha256 are required.")
    if len(input_sha256) != 64 or any(c not in "0123456789abcdef" for c in input_sha256.lower()):
        raise LearningCheckpointError("input_sha256 must be a 64-character SHA-256 hex digest.")
    initialize_checkpoint_store(db_path)
    now = _iso(_now())
    with _connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """SELECT input_sha256, status, lease_until FROM learning_checkpoints
               WHERE job_id=? AND workflow=? AND item_key=?""",
            (job_id, workflow, item_key),
        ).fetchone()
        if row is None:
            connection.execute(
                """INSERT INTO learning_checkpoints
                   (job_id, workflow, item_key, input_sha256, status, updated_at)
                   VALUES (?, ?, ?, ?, 'pending', ?)""",
                (*values, now),
            )
        elif row["input_sha256"] != input_sha256:
            if row["status"] == "running" and row["lease_until"]:
                try:
                    active_lease = datetime.fromisoformat(row["lease_until"]) > _now()
                except (TypeError, ValueError, OverflowError):
                    active_lease = False
                if active_lease:
                    raise LearningCheckpointError(
                        "Cannot replace checkpoint input while another worker holds an active lease."
                    )
            connection.execute(
                """UPDATE learning_checkpoints SET input_sha256=?, status='pending',
                   attempts=0, output_json=NULL, error=NULL, retry_at=NULL,
                   retryable=1, lease_until=NULL, updated_at=?
                   WHERE job_id=? AND workflow=? AND item_key=?""",
                (input_sha256, now, job_id, workflow, item_key),
            )
    return get_checkpoint(job_id, workflow, item_key, db_path)


def get_checkpoint(job_id, workflow, item_key, db_path=DEFAULT_DB_PATH):
    initialize_checkpoint_store(db_path)
    with _connect(db_path) as connection:
        row = connection.execute(
            """SELECT * FROM learning_checkpoints
               WHERE job_id=? AND workflow=? AND item_key=?""",
            (job_id, workflow, item_key),
        ).fetchone()
    return _decode(row)


def claim_checkpoint(job_id, workflow, item_key, db_path=DEFAULT_DB_PATH,
                     lease_seconds=900, max_attempts=5):
    if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or lease_seconds < 1:
        raise LearningCheckpointError("lease_seconds must be a positive integer.")
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise LearningCheckpointError("max_attempts must be a positive integer.")
    initialize_checkpoint_store(db_path)
    now = _now()
    now_text = _iso(now)
    lease_text = _iso(now + timedelta(seconds=lease_seconds))
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """UPDATE learning_checkpoints
               SET status='running', attempts=attempts+1, error=NULL,
                   retry_at=NULL, lease_until=?, updated_at=?
               WHERE job_id=? AND workflow=? AND item_key=?
                 AND attempts < ?
                 AND (
                   status='pending'
                   OR (status='failed' AND retryable=1 AND (retry_at IS NULL OR retry_at <= ?))
                   OR (status='running' AND (lease_until IS NULL OR lease_until <= ?))
                 )""",
            (lease_text, now_text, job_id, workflow, item_key,
             max_attempts, now_text, now_text),
        )
        claimed = cursor.rowcount == 1
    return get_checkpoint(job_id, workflow, item_key, db_path) if claimed else None


def complete_checkpoint(job_id, workflow, item_key, output, db_path=DEFAULT_DB_PATH):
    try:
        encoded = json.dumps(output, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise LearningCheckpointError(f"Checkpoint output must be JSON-safe: {error}") from error
    initialize_checkpoint_store(db_path)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """UPDATE learning_checkpoints SET status='completed', output_json=?,
               error=NULL, retry_at=NULL, retryable=0, lease_until=NULL, updated_at=?
               WHERE job_id=? AND workflow=? AND item_key=? AND status='running'""",
            (encoded, _iso(_now()), job_id, workflow, item_key),
        )
        if cursor.rowcount != 1:
            raise LearningCheckpointError("Only a claimed checkpoint can be completed.")
    return get_checkpoint(job_id, workflow, item_key, db_path)


def fail_checkpoint(job_id, workflow, item_key, error, db_path=DEFAULT_DB_PATH,
                    retryable=True, base_delay_seconds=30, max_delay_seconds=3600,
                    max_attempts=5, retry_after_seconds=None):
    if base_delay_seconds < 0 or max_delay_seconds < 0:
        raise LearningCheckpointError("Retry delays cannot be negative.")
    initialize_checkpoint_store(db_path)
    with _connect(db_path) as connection:
        row = connection.execute(
            """SELECT attempts, status FROM learning_checkpoints
               WHERE job_id=? AND workflow=? AND item_key=?""",
            (job_id, workflow, item_key),
        ).fetchone()
        if row is None or row["status"] != "running":
            raise LearningCheckpointError("Only a claimed checkpoint can be failed.")
        attempts = row["attempts"]
        should_retry = bool(retryable) and attempts < max_attempts
        delay = min(base_delay_seconds * (2 ** max(0, attempts - 1)), max_delay_seconds)
        if retry_after_seconds is not None:
            try:
                delay = max(delay, float(retry_after_seconds))
            except (TypeError, ValueError, OverflowError) as error:
                raise LearningCheckpointError("retry_after_seconds must be numeric.") from error
            if delay < 0:
                raise LearningCheckpointError("retry_after_seconds cannot be negative.")
        retry_at = _iso(_now() + timedelta(seconds=delay)) if should_retry else None
        connection.execute(
            """UPDATE learning_checkpoints SET status='failed', error=?,
               retry_at=?, retryable=?, lease_until=NULL, updated_at=?
               WHERE job_id=? AND workflow=? AND item_key=?""",
            (str(error).strip()[:2000] or "Unknown error", retry_at, int(should_retry), _iso(_now()),
             job_id, workflow, item_key),
        )
    return get_checkpoint(job_id, workflow, item_key, db_path)



def next_checkpoint_available_at(job_id, db_path=DEFAULT_DB_PATH, workflows=None):
    """Return the next persisted retry/lease time for a job's outstanding items."""
    if not isinstance(job_id, str) or not job_id.strip():
        raise LearningCheckpointError("job_id is required.")
    initialize_checkpoint_store(db_path)
    params: list[Any] = [job_id]
    query = """
        SELECT status, retry_at, lease_until FROM learning_checkpoints
        WHERE job_id=? AND (
            (status='failed' AND retryable=1)
            OR status='running'
        )
    """
    if workflows:
        placeholders = ",".join("?" for _ in workflows)
        query = query.replace(
            "WHERE job_id=? AND (",
            f"WHERE job_id=? AND workflow IN ({placeholders}) AND (",
        )
        params.extend(workflows)
    with _connect(db_path) as connection:
        rows = connection.execute(query, params).fetchall()
    if not rows:
        return None
    now = time.time()
    candidates = []
    for row in rows:
        raw = row["retry_at"] if row["status"] == "failed" else row["lease_until"]
        if not raw:
            candidates.append(now)
            continue
        try:
            candidates.append(datetime.fromisoformat(raw).timestamp())
        except (TypeError, ValueError, OverflowError):
            candidates.append(now)
    return min(candidates) if candidates else None



def get_translation_cache(source_sha256, segment_sha256, db_path=DEFAULT_DB_PATH):
    """Return a reusable translated segment for the same source and exact input."""
    initialize_checkpoint_store(db_path)
    with _connect(db_path) as connection:
        row = connection.execute(
            """SELECT translation_json FROM teacher_translation_cache
               WHERE source_sha256=? AND segment_sha256=?""",
            (source_sha256, segment_sha256),
        ).fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row["translation_json"])
    except json.JSONDecodeError as error:
        raise LearningCheckpointError("Cached teacher translation is corrupt.") from error
    return value if isinstance(value, dict) else None


def save_translation_cache(source_sha256, segment_sha256, translation,
                           db_path=DEFAULT_DB_PATH):
    if not isinstance(source_sha256, str) or len(source_sha256) != 64:
        raise LearningCheckpointError("source_sha256 must be a 64-character digest.")
    if not isinstance(segment_sha256, str) or len(segment_sha256) != 64:
        raise LearningCheckpointError("segment_sha256 must be a 64-character digest.")
    try:
        encoded = json.dumps(translation, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise LearningCheckpointError(f"Cached translation must be JSON-safe: {error}") from error
    initialize_checkpoint_store(db_path)
    with _connect(db_path) as connection:
        connection.execute(
            """INSERT INTO teacher_translation_cache
               (source_sha256, segment_sha256, translation_json, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(source_sha256, segment_sha256) DO NOTHING""",
            (source_sha256, segment_sha256, encoded, _iso(_now())),
        )
    return get_translation_cache(source_sha256, segment_sha256, db_path)


def rebind_completed_checkpoint(
    job_id, workflow, item_key, expected_input_sha256, new_input_sha256,
    output, db_path=DEFAULT_DB_PATH,
):
    """Update a completed item's fingerprint only after its caller revalidates output."""
    digests = (expected_input_sha256, new_input_sha256)
    if any(
        not isinstance(value, str) or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value.lower())
        for value in digests
    ):
        raise LearningCheckpointError("Checkpoint fingerprints must be SHA-256 hex digests.")
    try:
        encoded = json.dumps(output, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise LearningCheckpointError(f"Checkpoint output must be JSON-safe: {error}") from error
    initialize_checkpoint_store(db_path)
    with _connect(db_path) as connection:
        cursor = connection.execute(
            """UPDATE learning_checkpoints
               SET input_sha256=?, output_json=?, updated_at=?
               WHERE job_id=? AND workflow=? AND item_key=?
                 AND status='completed' AND input_sha256=?""",
            (
                new_input_sha256, encoded, _iso(_now()),
                job_id, workflow, item_key, expected_input_sha256,
            ),
        )
        if cursor.rowcount != 1:
            raise LearningCheckpointError(
                "Only the expected completed checkpoint can be safely rebound."
            )
    # Read only after the write transaction commits; otherwise a second
    # SQLite connection can wait on the uncommitted update.
    return get_checkpoint(job_id, workflow, item_key, db_path)
