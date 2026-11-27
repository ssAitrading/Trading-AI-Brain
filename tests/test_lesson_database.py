import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import lesson_database


class LessonDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temp_dir.name, "test_memory.db")
        self.database_setting = patch.object(
            lesson_database, "DB_NAME", self.database_path
        )
        self.database_setting.start()
        lesson_database.initialize_database()

    def tearDown(self):
        self.database_setting.stop()
        self.temp_dir.cleanup()

    def test_lesson_and_strong_rules_are_saved_without_auto_approving_review(self):
        lesson_id = lesson_database.save_lesson(
            "Test lesson",
            [{"start": 0.0, "end": 2.0, "text": "Wait for support."}],
            {"fps": 30.0},
            [{"path": "frames/frame_0.jpg", "timestamp": 0.0}]
        )

        rules = [
            {
                "rule_text": "If price reaches support, wait for confirmation.",
                "confidence_level": "strong"
            },
            {
                "rule_text": "Buy after the next candle closes.",
                "confidence_level": "review"
            }
        ]
        lesson_database.save_trading_rules(rules, lesson_id)

        with sqlite3.connect(self.database_path) as connection:
            lesson = connection.execute(
                "SELECT lesson_name, transcript, frames FROM lessons WHERE id = ?",
                (lesson_id,)
            ).fetchone()
            saved_rules = connection.execute(
                "SELECT rule_description, verified FROM trading_rules"
            ).fetchall()

        self.assertEqual(lesson[0], "Test lesson")
        self.assertIn("Wait for support", lesson[1])
        self.assertIn("frame_0.jpg", lesson[2])
        self.assertEqual(
            saved_rules,
            [("If price reaches support, wait for confirmation.", 0)]
        )

    def test_duplicate_strong_rules_are_not_saved_twice(self):
        lesson_id = lesson_database.save_lesson("Duplicate test", [], {}, [])
        rule = {
            "rule_text": "Wait for support before entering.",
            "confidence_level": "strong"
        }

        lesson_database.save_trading_rules([rule], lesson_id)
        lesson_database.save_trading_rules(
            [{"rule_text": "  WAIT   FOR SUPPORT before entering. ", "confidence_level": "strong"}],
            lesson_id
        )

        with sqlite3.connect(self.database_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM trading_rules"
            ).fetchone()[0]

        self.assertEqual(count, 1)


if __name__ == "__main__":
    unittest.main()
