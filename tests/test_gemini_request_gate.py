import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path

from gemini_request_gate import (
    _extend_cooldown, _reserve_slot, _retry_delay, call_gemini,
    initialize_request_gate,
)


class GeminiRequestGateTests(unittest.TestCase):
    def test_reservations_share_model_schedule_across_callers(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            initialize_request_gate(db)
            with patch("gemini_request_gate.time.time", side_effect=[100.0, 100.0, 100.0]):
                first_wait = _reserve_slot("project-a", "model-a", db, 15)
                second_wait = _reserve_slot("project-a", "model-a", db, 15)
                other_model_wait = _reserve_slot("project-a", "model-b", db, 15)
        self.assertEqual(first_wait, 0)
        self.assertAlmostEqual(second_wait, 4.0, delta=0.01)
        self.assertEqual(other_model_wait, 0)

    def test_retryable_503_retries_and_returns_result(self):
        calls = []
        sleeps = []

        def operation():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("503 temporarily unavailable")
            return {"ok": True}

        with tempfile.TemporaryDirectory() as directory:
            result = call_gemini(
                operation, project_key="project-a", model="model-a",
                db_path=Path(directory) / "gate.sqlite3",
                requests_per_minute=100000, max_attempts=2,
                base_retry_seconds=0, sleep=sleeps.append,
            )
        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(calls), 2)
        self.assertTrue(sleeps)

    def test_non_retryable_error_is_not_retried(self):
        calls = []

        def operation():
            calls.append(1)
            raise ValueError("invalid request")

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "invalid request"):
                call_gemini(
                    operation, project_key="project-a", model="model-a",
                    db_path=Path(directory) / "gate.sqlite3",
                    requests_per_minute=100000, sleep=lambda _: None,
                )
        self.assertEqual(len(calls), 1)

    def test_retry_cooldown_is_shared_with_other_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            initialize_request_gate(db)
            _extend_cooldown("project-a", "model-a", db, 20)
            wait = _reserve_slot("project-a", "model-a", db, 15)
        self.assertGreater(wait, 10)

    def test_parses_gemini_daily_quota_retry_duration_without_truncation(self):
        error = RuntimeError(
            "RESOURCE_EXHAUSTED. Please retry in 20h12m36.892751632s."
        )
        delay = _retry_delay(error, 1, 30, 3600)
        self.assertAlmostEqual(delay, 20 * 3600 + 12 * 60 + 36.892751632, places=3)

    def test_retry_after_attribute_is_not_truncated_by_short_retry_cap(self):
        error = RuntimeError("429 RESOURCE_EXHAUSTED")
        error.retry_delay = SimpleNamespace(seconds=20 * 3600)
        self.assertEqual(_retry_delay(error, 1, 30, 3600), 20 * 3600)

    def test_long_server_retry_delay_fails_fast_and_persists_cooldown(self):
        calls = []
        sleeps = []
        error = RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 20h12m36s.")

        def operation():
            calls.append(1)
            raise error

        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            with self.assertRaisesRegex(RuntimeError, "20h12m36s"):
                call_gemini(
                    operation, project_key="project-a", model="model-a",
                    db_path=db, requests_per_minute=100000,
                    max_attempts=5, max_retry_seconds=3600, sleep=sleeps.append,
                )
            with sqlite3.connect(db) as connection:
                blocked_until = connection.execute(
                    "SELECT blocked_until FROM gemini_request_gate "
                    "WHERE project_key='project-a' AND model='model-a'"
                ).fetchone()[0]
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleeps, [])
        self.assertGreater(blocked_until, __import__("time").time() + 19 * 3600)

    def test_retry_after_timedelta_preserves_days_component(self):
        from datetime import timedelta
        error = RuntimeError("429 RESOURCE_EXHAUSTED")
        error.retry_delay = timedelta(days=2, hours=3)
        self.assertEqual(_retry_delay(error, 1, 30, 3600), 2 * 86400 + 3 * 3600)

    def test_existing_long_cooldown_fails_fast_without_sleeping_or_calling_api(self):
        calls = []
        sleeps = []
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            initialize_request_gate(db)
            _extend_cooldown("project-a", "model-a", db, 20 * 3600)
            with self.assertRaisesRegex(RuntimeError, "persisted server cooldown") as raised:
                call_gemini(
                    lambda: calls.append(1), project_key="project-a", model="model-a",
                    db_path=db, requests_per_minute=100000,
                    max_retry_seconds=3600, sleep=sleeps.append,
                )
        self.assertGreater(raised.exception.retry_delay, 19 * 3600)
        self.assertEqual(calls, [])
        self.assertEqual(sleeps, [])

    def test_cooldown_longer_than_worker_wait_budget_fails_fast(self):
        calls = []
        sleeps = []
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            initialize_request_gate(db)
            _extend_cooldown("project-a", "model-a", db, 120)
            with self.assertRaisesRegex(RuntimeError, "persisted server cooldown"):
                call_gemini(
                    lambda: calls.append(1), project_key="project-a", model="model-a",
                    db_path=db, requests_per_minute=100000, sleep=sleeps.append,
                )
        self.assertEqual(calls, [])
        self.assertEqual(sleeps, [])

    def test_gate_persists_blocked_until(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            initialize_request_gate(db)
            with sqlite3.connect(db) as connection:
                connection.execute(
                    "INSERT INTO gemini_request_gate "
                    "(project_key, model, next_slot, blocked_until, updated_at) "
                    "VALUES ('project-a','model-a',0,9999999999,'test')"
                )
            wait = _reserve_slot("project-a", "model-a", db, 15)
        self.assertGreater(wait, 0)


if __name__ == "__main__":
    unittest.main()
