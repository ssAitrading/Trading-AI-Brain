"""Cross-process persistent pacing and bounded retries for Gemini API calls.

The gate uses SQLite so concurrent workers share one per-project/model schedule.
It never changes billing or selects a paid model. Callers choose the model.
"""
from __future__ import annotations

import random
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")
DEFAULT_DB_PATH = "processing_jobs.sqlite3"
DEFAULT_REQUESTS_PER_MINUTE = 15
DEFAULT_MAX_ATTEMPTS = 5


class GeminiCooldownError(RuntimeError):
    """Raised instead of sleeping through a persisted server cooldown."""

    def __init__(self, retry_after_seconds: float):
        self.retry_delay = float(retry_after_seconds)
        self.status_code = 429
        super().__init__(
            f"Gemini request is paused by a persisted server cooldown; "
            f"retry in {self.retry_delay:.3f} seconds."
        )


def _connect(db_path: str | Path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=30000")
    return connection


def initialize_request_gate(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    with _connect(db_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS gemini_request_gate (
                project_key TEXT NOT NULL,
                model TEXT NOT NULL,
                next_slot REAL NOT NULL DEFAULT 0,
                blocked_until REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(project_key, model)
            )
        """)


def _reserve_slot(project_key: str, model: str, db_path: str | Path,
                  requests_per_minute: int) -> float:
    if not project_key.strip() or not model.strip():
        raise ValueError("project_key and model are required.")
    if isinstance(requests_per_minute, bool) or requests_per_minute < 1:
        raise ValueError("requests_per_minute must be positive.")
    initialize_request_gate(db_path)
    interval = 60.0 / requests_per_minute
    now = time.time()
    with _connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            INSERT OR IGNORE INTO gemini_request_gate
                (project_key, model, next_slot, blocked_until, updated_at)
            VALUES (?, ?, 0, 0, ?)
        """, (project_key, model, datetime.now(timezone.utc).isoformat()))
        row = connection.execute("""
            SELECT next_slot, blocked_until FROM gemini_request_gate
            WHERE project_key=? AND model=?
        """, (project_key, model)).fetchone()
        slot = max(now, float(row[0]), float(row[1]))
        connection.execute("""
            UPDATE gemini_request_gate SET next_slot=?, updated_at=?
            WHERE project_key=? AND model=?
        """, (slot + interval, datetime.now(timezone.utc).isoformat(),
              project_key, model))
        connection.commit()
    return max(0.0, slot - now)



def _extend_cooldown(project_key: str, model: str, db_path: str | Path,
                     delay_seconds: float) -> None:
    """Publish a server-directed cooldown to every process sharing this SQLite DB."""
    initialize_request_gate(db_path)
    blocked_until = time.time() + max(0.0, delay_seconds)
    with _connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            INSERT OR IGNORE INTO gemini_request_gate
                (project_key, model, next_slot, blocked_until, updated_at)
            VALUES (?, ?, 0, 0, ?)
        """, (project_key, model, datetime.now(timezone.utc).isoformat()))
        connection.execute("""
            UPDATE gemini_request_gate
            SET blocked_until=MAX(blocked_until, ?),
                next_slot=MAX(next_slot, ?),
                updated_at=?
            WHERE project_key=? AND model=?
        """, (
            blocked_until, blocked_until, datetime.now(timezone.utc).isoformat(),
            project_key, model,
        ))
        connection.commit()


def _retry_delay(error: Exception, attempt: int, base: float, cap: float) -> float | None:
    message = str(error).lower()
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    try:
        status = int(status)
    except (TypeError, ValueError):
        status = None
    retryable = status in (408, 429, 500, 502, 503, 504)
    retryable = retryable or bool(re.search(r"(?<!\d)(408|429|500|502|503|504)(?!\d)", message))
    retryable = retryable or any(token in message for token in (
        "rate limit", "resource_exhausted", "unavailable",
        "temporarily unavailable", "timeout", "timed out",
    ))
    if not retryable:
        return None
    retry_after = getattr(error, "retry_delay", None)
    if retry_after is not None:
        total_seconds = getattr(retry_after, "total_seconds", None)
        if callable(total_seconds):
            try:
                return max(0.0, float(total_seconds()))
            except (TypeError, ValueError, OverflowError):
                pass
        seconds = getattr(retry_after, "seconds", None)
        if seconds is not None:
            return max(0.0, float(seconds))
        try:
            return max(0.0, float(retry_after))
        except (TypeError, ValueError):
            pass
    # Honor Gemini's human-readable daily-quota durations, e.g. 20h12m36.8s.
    match = re.search(
        r"retry(?:\s+in|delay)\s*[:=]?\s*"
        r"(?:(\d+(?:\.\d+)?)h)?"
        r"(?:(\d+(?:\.\d+)?)m)?"
        r"(?:(\d+(?:\.\d+)?)s)?",
        message,
    )
    if match and any(match.groups()):
        hours, minutes, seconds = (float(value or 0) for value in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    return min(cap, base * (2 ** max(0, attempt - 1)) + random.uniform(0, 1))



def gemini_retry_delay_seconds(error: Exception) -> float:
    """Return a parsed server retry delay, or a bounded backoff estimate."""
    return _retry_delay(error, 1, 30.0, 7 * 24 * 60 * 60) or 0.0


def is_retryable_gemini_error(error: Exception) -> bool:
    """Use the same status/message classification for durable item retries."""
    return _retry_delay(error, 1, 1.0, 1.0) is not None


def call_gemini(
    operation: Callable[[], T],
    *,
    project_key: str,
    model: str,
    db_path: str | Path = DEFAULT_DB_PATH,
    requests_per_minute: int = DEFAULT_REQUESTS_PER_MINUTE,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    base_retry_seconds: float = 30.0,
    max_retry_seconds: float = 3600.0,
    max_wait_seconds: float = 60.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Run a synchronous Gemini request with shared pacing and bounded retries."""
    if isinstance(max_attempts, bool) or max_attempts < 1:
        raise ValueError("max_attempts must be positive.")
    if isinstance(max_wait_seconds, bool) or max_wait_seconds < 0:
        raise ValueError("max_wait_seconds must be non-negative.")
    for attempt in range(1, max_attempts + 1):
        wait = _reserve_slot(project_key, model, db_path, requests_per_minute)
        if wait > max_wait_seconds:
            # A server-directed daily quota cooldown can last many hours. Do not
            # block a worker/process for that duration; let the durable item
            # checkpoint persist this exact retry deadline and exit cleanly.
            raise GeminiCooldownError(wait)
        if wait:
            sleep(wait)
        try:
            return operation()
        except Exception as error:
            delay = _retry_delay(error, attempt, base_retry_seconds, max_retry_seconds)
            if delay is None:
                raise
            # Persist server-directed cooldown; never block a worker for hours.
            _extend_cooldown(project_key, model, db_path, delay)
            if delay > max_retry_seconds or attempt >= max_attempts:
                raise
            sleep(delay)
    raise RuntimeError("Gemini request retry loop ended unexpectedly.")
