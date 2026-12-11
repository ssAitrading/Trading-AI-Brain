import os
import tempfile
import unittest
from unittest.mock import patch

import lesson_database
from scripts.import_42_minute_observations import import_observations


class FortyTwoMinuteObservationImportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_patch = patch.object(
            lesson_database, "DB_NAME", os.path.join(self.temp_dir.name, "test.db")
        )
        self.db_patch.start()
        lesson_database.initialize_database()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def make_lesson(self, market_type):
        metadata = {"market_type": market_type}
        return lesson_database.save_lesson_with_rules(
            "42-minute teacher lesson", [], metadata, [], [],
            market_type=market_type if market_type in ("binary_options_live", "otc") else None,
        )

    def test_imports_all_candidates_as_pending_not_verified(self):
        lesson_id = self.make_lesson("binary_options_live")
        result = import_observations(lesson_id)
        self.assertEqual(result["imported"], 10)
        self.assertEqual(result["status"], "pending_only")
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 10)
        connection = lesson_database.connect_db()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) FROM trading_rules WHERE verified = 1")
            self.assertEqual(cursor.fetchone()[0], 0)
        finally:
            connection.close()

    def test_unknown_market_is_blocked(self):
        lesson_id = self.make_lesson("unknown")
        with self.assertRaisesRegex(ValueError, "explicitly confirmed"):
            import_observations(lesson_id)
        self.assertEqual(lesson_database.get_strategy_records(), [])

    def test_import_is_idempotent(self):
        lesson_id = self.make_lesson("binary_options_live")
        first = import_observations(lesson_id)
        second = import_observations(lesson_id)
        self.assertEqual(first["imported"], 10)
        self.assertEqual(second["imported"], 0)
        self.assertEqual(second["duplicates"], 10)
        self.assertEqual(len(lesson_database.get_strategy_records("pending")), 10)


if __name__ == "__main__":
    unittest.main()
