import tempfile
import unittest
from unittest.mock import patch

from lesson_database import get_signal_ready_strategies


class SignalReadinessTests(unittest.TestCase):
    def make_record(self, frame_path):
        strategy = {
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": True,
            "needs_human_review": False,
            "signal_approved": True,
            "signal_approval": {
                "approved_for_signal_generation": True,
                "source_excerpt_reviewed": True,
                "entry_conditions_reviewed": True,
                "expiry_reviewed": True,
                "chart_frames_reviewed": True,
                "structured_logic_reviewed": True,
            },
            "signal_logic": {
                "version": 1,
                "direction": "CALL",
                "conditions": [{
                    "left": "latest.close",
                    "operator": "gt",
                    "right": {"field": "previous.high"},
                }],
            },
            "parse_status": "explicit_conditional",
            "condition": "Reviewed support retest condition",
            "action": "CALL after approved confirmation",
            "expiry_seconds": 60,
            "source_lesson_id": 12,
            "source_evidence": {
                "evidence_checked": True,
                "source_excerpt": "Human-reviewed teacher instruction",
                "start": 10.0,
                "end": 14.0,
                "related_frames": [{"path": frame_path, "timestamp": 12.0}],
                "review_attestation": {"linked_chart_frames_checked": True},
            },
        }
        return {
            "id": 8,
            "source_lesson_id": 12,
            "status": "approved",
            "source_market_type": "binary_options_live",
            "source_market_confirmed": True,
            "source_duration": 100.0,
            "strategy": strategy,
        }

    def test_returns_only_fully_approved_signal_ready_records(self):
        with tempfile.NamedTemporaryFile() as frame:
            record = self.make_record(frame.name)
            with patch("lesson_database.get_strategy_records", return_value=[record]):
                result = get_signal_ready_strategies()
            self.assertEqual([item["id"] for item in result], [8])

    def test_pending_and_non_live_records_are_excluded(self):
        with tempfile.NamedTemporaryFile() as frame:
            pending = self.make_record(frame.name)
            pending["status"] = "pending"
            otc = self.make_record(frame.name)
            otc["source_market_type"] = "otc"
            with patch("lesson_database.get_strategy_records", return_value=[pending, otc]):
                self.assertEqual(get_signal_ready_strategies(), [])

    def test_missing_review_approval_or_chart_file_is_excluded(self):
        with tempfile.NamedTemporaryFile() as frame:
            no_approval = self.make_record(frame.name)
            no_approval["strategy"]["signal_approval"]["expiry_reviewed"] = False
            missing_frame = self.make_record(frame.name + ".missing")
            with patch("lesson_database.get_strategy_records", return_value=[no_approval, missing_frame]):
                self.assertEqual(get_signal_ready_strategies(), [])

    def test_rejects_boolean_schema_version_and_malformed_signal_logic(self):
        invalid_updates = (
            {"version": True},
            {"conditions": []},
            {"conditions": [{"left": "latest.balance", "operator": "gt", "right": 1.0}]},
            {"conditions": [{"left": "latest.close", "operator": "execute", "right": 1.0}]},
            {"conditions": [{"left": "latest.close", "operator": ["gt"], "right": 1.0}]},
            {"conditions": [{"left": "latest.close", "operator": "gt", "right": {"field": ["previous.close"]}}]},
            {"conditions": [{"left": "latest.close", "operator": "gt", "right": True}]},
            {"conditions": [{"left": "latest.close", "operator": "gt", "right": {"field": "previous.balance"}}]},
            {"conditions": [
                {"left": "latest.close", "operator": "gt", "right": 1.0}
            ] * 6},
        )
        with tempfile.NamedTemporaryFile() as frame:
            for update in invalid_updates:
                record = self.make_record(frame.name)
                record["strategy"]["signal_logic"].update(update)
                with self.subTest(update=update):
                    with patch("lesson_database.get_strategy_records", return_value=[record]):
                        self.assertEqual(get_signal_ready_strategies(), [])

    def test_unreviewed_transcript_or_missing_evidence_is_excluded(self):
        with tempfile.NamedTemporaryFile() as frame:
            missing_evidence = self.make_record(frame.name)
            missing_evidence["strategy"]["source_evidence"]["evidence_checked"] = False
            with patch("lesson_database.get_strategy_records", return_value=[missing_evidence]):
                self.assertEqual(get_signal_ready_strategies(), [])


if __name__ == "__main__":
    unittest.main()
