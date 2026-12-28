import hashlib
import tempfile
import unittest
from pathlib import Path

from learning_checkpoints import (
    LearningCheckpointError,
    claim_checkpoint,
    complete_checkpoint,
    ensure_checkpoint,
    fail_checkpoint,
    get_checkpoint,
    next_checkpoint_available_at,
    rebind_completed_checkpoint,
)


class LearningCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = str(Path(self.temp.name) / "jobs.sqlite3")
        self.digest = hashlib.sha256(b"same transcript batch").hexdigest()
        self.key = ("job-1", "translation", "clip-01:batch-000")
        ensure_checkpoint(*self.key, self.digest, db_path=self.db)

    def test_checkpoint_survives_reopen_and_stores_output(self):
        claim_checkpoint(*self.key, db_path=self.db)
        complete_checkpoint(*self.key, {"translations": ["hello"]}, db_path=self.db)
        reopened = get_checkpoint(*self.key, db_path=self.db)
        self.assertEqual(reopened["status"], "completed")
        self.assertEqual(reopened["output"], {"translations": ["hello"]})
        self.assertIsNone(claim_checkpoint(*self.key, db_path=self.db))

    def test_changed_input_fingerprint_invalidates_old_output(self):
        claim_checkpoint(*self.key, db_path=self.db)
        complete_checkpoint(*self.key, {"old": True}, db_path=self.db)
        new_digest = hashlib.sha256(b"changed transcript batch").hexdigest()
        updated = ensure_checkpoint(*self.key, new_digest, db_path=self.db)
        self.assertEqual(updated["status"], "pending")
        self.assertIsNone(updated["output"])
        self.assertEqual(updated["attempts"], 0)

    def test_active_lease_prevents_concurrent_input_invalidation(self):
        import sqlite3
        claim_checkpoint(*self.key, db_path=self.db, lease_seconds=900)
        changed_digest = hashlib.sha256(b"new input while worker active").hexdigest()
        with self.assertRaisesRegex(LearningCheckpointError, "active lease"):
            ensure_checkpoint(*self.key, changed_digest, db_path=self.db)
        still_running = get_checkpoint(*self.key, db_path=self.db)
        self.assertEqual(still_running["status"], "running")
        self.assertEqual(still_running["input_sha256"], self.digest)

        with sqlite3.connect(self.db) as connection:
            connection.execute(
                """UPDATE learning_checkpoints SET lease_until='2000-01-01T00:00:00+00:00'
                   WHERE job_id=? AND workflow=? AND item_key=?""",
                self.key,
            )
        reset = ensure_checkpoint(*self.key, changed_digest, db_path=self.db)
        self.assertEqual(reset["status"], "pending")
        self.assertEqual(reset["input_sha256"], changed_digest)

    def test_failed_checkpoint_has_durable_retry_schedule(self):
        claim_checkpoint(*self.key, db_path=self.db)
        failed = fail_checkpoint(*self.key, "429 rate limited", db_path=self.db,
                                 base_delay_seconds=120)
        self.assertEqual(failed["status"], "failed")
        self.assertIsNotNone(failed["retry_at"])
        self.assertIsNone(claim_checkpoint(*self.key, db_path=self.db))

    def test_server_retry_after_is_preserved_beyond_backoff_cap(self):
        import time
        from datetime import datetime
        claim_checkpoint(*self.key, db_path=self.db)
        before = time.time()
        failed = fail_checkpoint(
            *self.key, "429 daily quota", db_path=self.db,
            retryable=True, retry_after_seconds=20 * 3600,
        )
        retry_at = datetime.fromisoformat(failed["retry_at"]).timestamp()
        self.assertGreaterEqual(retry_at, before + 20 * 3600 - 1)
        self.assertIsNone(claim_checkpoint(*self.key, db_path=self.db))

    def test_non_retryable_failure_is_not_claimed_again(self):
        claim_checkpoint(*self.key, db_path=self.db)
        fail_checkpoint(*self.key, "invalid request", db_path=self.db,
                        retryable=False)
        self.assertIsNone(claim_checkpoint(*self.key, db_path=self.db))

    def test_expired_lease_can_be_reclaimed(self):
        claim_checkpoint(*self.key, db_path=self.db, lease_seconds=1)
        import sqlite3
        with sqlite3.connect(self.db) as connection:
            connection.execute(
                """UPDATE learning_checkpoints SET lease_until='2000-01-01T00:00:00+00:00'
                   WHERE job_id=? AND workflow=? AND item_key=?""", self.key
            )
        reclaimed = claim_checkpoint(*self.key, db_path=self.db)
        self.assertEqual(reclaimed["status"], "running")
        self.assertEqual(reclaimed["attempts"], 2)

    def test_invalid_output_and_unclaimed_transition_are_rejected(self):
        with self.assertRaises(LearningCheckpointError):
            complete_checkpoint(*self.key, {"bad": object()}, db_path=self.db)
        with self.assertRaises(LearningCheckpointError):
            complete_checkpoint(*self.key, {"ok": True}, db_path=self.db)

    def test_permanent_failure_is_not_claimed_again(self):
        claim_checkpoint(*self.key, db_path=self.db)
        fail_checkpoint(*self.key, "invalid model output", db_path=self.db, retryable=False)
        checkpoint = get_checkpoint(*self.key, db_path=self.db)
        self.assertEqual(checkpoint["status"], "failed")
        self.assertEqual(checkpoint["retryable"], 0)
        self.assertIsNone(claim_checkpoint(*self.key, db_path=self.db))

    def test_retry_exhaustion_becomes_terminal(self):
        for attempt in range(2):
            claim_checkpoint(*self.key, db_path=self.db, max_attempts=2)
            fail_checkpoint(
                *self.key, "temporary failure", db_path=self.db,
                retryable=True, base_delay_seconds=0, max_attempts=2,
            )
        checkpoint = get_checkpoint(*self.key, db_path=self.db)
        self.assertEqual(checkpoint["retryable"], 0)
        self.assertIsNone(claim_checkpoint(*self.key, db_path=self.db, max_attempts=2))

    def test_next_checkpoint_deadline_exposes_only_retryable_or_running_items(self):
        claim_checkpoint(*self.key, db_path=self.db)
        fail_checkpoint(
            *self.key, "temporary issue", db_path=self.db,
            retryable=True, base_delay_seconds=120,
        )
        permanent_key = ("job-1", "translation", "permanent-item")
        ensure_checkpoint(*permanent_key, self.digest, db_path=self.db)
        claim_checkpoint(*permanent_key, db_path=self.db)
        fail_checkpoint(*permanent_key, "invalid output", db_path=self.db, retryable=False)

        deadline = next_checkpoint_available_at("job-1", db_path=self.db)
        self.assertIsNotNone(deadline)
        self.assertGreater(deadline, __import__("time").time())


    def test_rebind_preserves_only_expected_completed_checkpoint(self):
        claim_checkpoint(*self.key, db_path=self.db)
        complete_checkpoint(*self.key, {"validated": True}, db_path=self.db)
        new_digest = hashlib.sha256(b"prompt-only revision").hexdigest()
        rebound = rebind_completed_checkpoint(
            *self.key, self.digest, new_digest, {"validated": True, "revision": 2},
            db_path=self.db,
        )
        self.assertEqual(rebound["status"], "completed")
        self.assertEqual(rebound["input_sha256"], new_digest)
        self.assertEqual(rebound["attempts"], 1)
        self.assertEqual(rebound["output"], {"validated": True, "revision": 2})
        with self.assertRaisesRegex(LearningCheckpointError, "expected completed checkpoint"):
            rebind_completed_checkpoint(
                *self.key, self.digest, new_digest, {"stale": True}, db_path=self.db,
            )

if __name__ == "__main__":
    unittest.main()
