import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from signal_workflow import generate_ready_signals


class SignalWorkflowTests(unittest.TestCase):
    def _approved_record(self, frame_path, direction="CALL"):
        return {
            "status": "approved",
            "source_market_type": "binary_options_live",
            "source_market_confirmed": True,
            "strategy": {
                "market_type": "binary_options_live",
                "eligible_for_strategy_learning": True,
                "human_verified": True,
                "needs_human_review": False,
                "signal_approved": True,
                "signal_approval": {
                    "source_excerpt_reviewed": True,
                    "entry_conditions_reviewed": True,
                    "expiry_reviewed": True,
                    "chart_frames_reviewed": True,
                    "structured_logic_reviewed": True,
                    "approved_for_signal_generation": True,
                },
                "parse_status": "explicit_conditional",
                "condition": "latest.close > previous.close",
                "action": direction,
                "expiry_seconds": 60,
                "source_lesson_id": 1,
                "source_evidence": {
                    "related_frames": [{"path": str(frame_path)}],
                    "review_attestation": {"linked_chart_frames_checked": True},
                    "evidence_checked": True,
                    "source_excerpt": "Reviewed teacher instruction.",
                    "start": 10.0,
                    "end": 20.0,
                },
                "signal_logic": {
                    "version": 1,
                    "direction": direction,
                    "conditions": [{
                        "left": "latest.close",
                        "operator": "gt",
                        "right": {"field": "previous.close"},
                    }],
                },
            },
        }

    def _snapshot(self, interval=60):
        now = datetime.now(timezone.utc)
        return {
            "market_type": "binary_options_live",
            "is_otc": False,
            "market_open": True,
            "provider": "test-provider",
            "platform": "Binomo",
            "instrument": "EUR/USD",
            "timestamp": now.isoformat(),
            "candle_interval_seconds": interval,
            "candles": [
                {
                    "timestamp": (now - timedelta(seconds=55)).isoformat(),
                    "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0,
                },
                {
                    "timestamp": (now - timedelta(seconds=5)).isoformat(),
                    "open": 1.0, "high": 1.3, "low": 0.95, "close": 1.2,
                },
            ],
        }

    def test_no_provider_fails_closed(self):
        result = generate_ready_signals(None, lambda *_: {}, [{}])
        self.assertEqual(result[0]["status"], "NO_SIGNAL")

    def test_learning_hypothesis_is_not_signal_approved(self):
        result = generate_ready_signals(
            lambda: self._snapshot(), lambda *_: {}, [{"status": "hypothesis"}]
        )
        self.assertEqual(result[0]["status"], "NO_SIGNAL")

    def test_valid_human_approved_strategy_can_reach_signal_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / "reviewed-frame.jpg"
            frame.write_bytes(b"reviewed chart evidence")
            record = self._approved_record(frame)
            def evaluator(snapshot, strategy):
                return {
                    "direction": strategy["signal_logic"]["direction"],
                    "entry_price": snapshot["candles"][-1]["close"],
                    "expiry_seconds": strategy["expiry_seconds"],
                    "reason": "Approved test condition matched.",
                }
            result = generate_ready_signals(
                lambda: self._snapshot(), evaluator, [record],
                expected_candle_interval_seconds=60,
            )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["status"], "SIGNAL")
        self.assertEqual(result[0]["direction"], "CALL")

    def test_candle_interval_mismatch_returns_no_signal(self):
        result = generate_ready_signals(
            lambda: self._snapshot(interval=300), lambda *_: {}, [{}],
            expected_candle_interval_seconds=60,
        )
        self.assertEqual(result[0]["status"], "NO_SIGNAL")
        self.assertIn("does not match", result[0]["reason"])

    def test_conflicting_approved_strategies_abstain(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / "reviewed-frame.jpg"
            frame.write_bytes(b"reviewed chart evidence")
            records = [
                self._approved_record(frame, "CALL"),
                self._approved_record(frame, "PUT"),
            ]
            def evaluator(snapshot, strategy):
                return {
                    "direction": strategy["signal_logic"]["direction"],
                    "entry_price": snapshot["candles"][-1]["close"],
                    "expiry_seconds": strategy["expiry_seconds"],
                }
            result = generate_ready_signals(
                lambda: self._snapshot(), evaluator, records,
                expected_candle_interval_seconds=60,
            )
        self.assertEqual(result[0]["status"], "NO_SIGNAL")
        self.assertIn("disagree", result[0]["reason"])


if __name__ == "__main__":
    unittest.main()
