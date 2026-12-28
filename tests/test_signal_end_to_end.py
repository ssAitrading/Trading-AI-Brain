"""Offline end-to-end coverage for reviewed strategy -> signal generation.

Uses synthetic market snapshots only. No broker, provider, or order execution.
"""
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

from signal_engine import generate_signal
from structured_signal_evaluator import evaluate_approved_window


class SignalEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.frame_path = os.path.join(self.temp_dir.name, "reviewed-chart.jpg")
        with open(self.frame_path, "wb") as frame:
            frame.write(b"human-reviewed chart evidence")
        now = datetime.now(timezone.utc)
        self.snapshot = {
            "market_type": "binary_options_live",
            "is_otc": False,
            "market_open": True,
            "provider": "offline-test-fixture",
            "platform": "Pocket Option",
            "instrument": "EUR/USD",
            "timestamp": now,
            "candle_interval_seconds": 60,
            "candles": [
                {"timestamp": now - timedelta(seconds=60),
                 "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1},
                {"timestamp": now,
                 "open": 1.1, "high": 1.4, "low": 1.0, "close": 1.3},
            ],
        }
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
            "condition": "Human-reviewed close above previous candle high",
            "action": "CALL after approved candle confirmation",
            "expiry_seconds": 60,
            "source_lesson_id": 1,
            "source_evidence": {
                "evidence_checked": True,
                "source_excerpt": "Human-reviewed teacher excerpt",
                "start": 10.0,
                "end": 14.0,
                "related_frames": [{"path": self.frame_path, "timestamp": 12.0}],
                "review_attestation": {"linked_chart_frames_checked": True},
            },
        }
        self.approved_record = {
            "id": 1,
            "status": "approved",
            "source_market_type": "binary_options_live",
            "source_market_confirmed": True,
            "strategy": strategy,
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_verified_strategy_generates_call_through_real_evaluator(self):
        result = generate_signal(
            self.snapshot,
            approved_strategy=self.approved_record,
            evaluator=lambda snapshot, strategy: evaluate_approved_window(
                (snapshot,), strategy
            ),
        )
        self.assertEqual(result["status"], "SIGNAL")
        self.assertEqual(result["direction"], "CALL")
        self.assertEqual(result["instrument"], "EUR/USD")
        self.assertEqual(result["expiry_seconds"], 60)
        self.assertIs(result["is_otc"], False)
        self.assertTrue(result["strategy_approved"])
        self.assertTrue(result["source_evidence_approved"])
        self.assertNotIn("order_id", result)
        self.assertNotIn("execution_status", result)

    def test_failed_candle_condition_returns_no_signal(self):
        snapshot = dict(self.snapshot)
        snapshot["candles"] = [dict(candle) for candle in self.snapshot["candles"]]
        snapshot["candles"][-1]["close"] = 1.15
        snapshot["candles"][-1]["high"] = 1.4
        result = generate_signal(
            snapshot,
            approved_strategy=self.approved_record,
            evaluator=lambda latest, strategy: evaluate_approved_window(
                (latest,), strategy
            ),
        )
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_provisional_unverified_strategy_never_reaches_signal(self):
        record = dict(self.approved_record)
        record["strategy"] = dict(self.approved_record["strategy"])
        record["strategy"]["human_verified"] = False
        result = generate_signal(
            self.snapshot,
            approved_strategy=record,
            evaluator=lambda *_: self.fail("Unverified strategy reached evaluator"),
        )
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_otc_snapshot_never_reaches_strategy_evaluator(self):
        snapshot = dict(self.snapshot, is_otc=True)
        result = generate_signal(
            snapshot,
            approved_strategy=self.approved_record,
            evaluator=lambda *_: self.fail("OTC snapshot reached evaluator"),
        )
        self.assertEqual(result["status"], "NO_SIGNAL")


if __name__ == "__main__":
    unittest.main()

# CI coverage: offline only; this module never submits broker orders.
