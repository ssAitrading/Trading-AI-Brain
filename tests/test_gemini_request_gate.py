import sqlite3
import tempfile
import unittest
from pathlib import Path

from gemini_request_gate import _extend_cooldown, _reserve_slot, call_gemini, initialize_request_gate


class GeminiRequestGateTests(unittest.TestCase):
    def test_reservations_share_model_schedule_across_callers(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "gate.sqlite3"
            initialize_request_gate(db)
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
