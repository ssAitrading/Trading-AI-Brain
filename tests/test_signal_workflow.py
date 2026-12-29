import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from signal_workflow import generate_ready_signals
from structured_signal_evaluator import evaluate_approved_window


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def monotonic(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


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

    def _snapshot(self, interval=60, latest_close=1.2):
        now = datetime.now(timezone.utc)
        return {
            "market_type": "binary_options_live",
            "is_otc": False,
            "market_open": True,
            "provider": "test-provider",
            "platform": "Binomo",
            "instrument": "EUR/USD",
            "timestamp": (now + timedelta(milliseconds=100)).isoformat(),
            "candle_interval_seconds": interval,
            "candles": [
                {
                    "timestamp": (now - timedelta(seconds=55)).isoformat(),
                    "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0,
                },
                {
                    "timestamp": (now - timedelta(seconds=5)).isoformat(),
                    "open": 1.0, "high": 1.3,
                    "low": min(0.95, latest_close), "close": latest_close,
                },
            ],
        }

    def _run(self, provider, evaluator, records, *, analysis_minutes=5):
        clock = FakeClock()
        return generate_ready_signals(
            provider,
            evaluator,
            records,
            analysis_minutes=analysis_minutes,
            poll_interval_seconds=300,
            monotonic=clock.monotonic,
            sleep=clock.sleep,
        )

    def _advancing_provider(self, *, latest_close=1.2, change_after_first=None):
        calls = []

        def provider():
            calls.append(len(calls) + 1)
            snapshot = self._snapshot(latest_close=latest_close)
            snapshot["timestamp"] = (
                datetime.now(timezone.utc) + timedelta(milliseconds=100 + len(calls))
            ).isoformat()
            if change_after_first and len(calls) > 1:
                snapshot.update(change_after_first)
            return snapshot

        return provider, calls

    def test_no_provider_fails_closed(self):
        result = self._run(None, evaluate_approved_window, [{}])
        self.assertEqual(result[0]["status"], "NO_SIGNAL")

    def test_learning_hypothesis_is_not_signal_approved(self):
        provider, calls = self._advancing_provider()
        result = self._run(provider, evaluate_approved_window, [{"status": "hypothesis"}])
        self.assertEqual(result[0]["status"], "NO_SIGNAL")
        self.assertEqual(len(calls), 2)

    def test_human_approved_strategy_reaches_real_structured_signal_evaluator(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / "reviewed-frame.jpg"
            frame.write_bytes(b"reviewed chart evidence")
            record = self._approved_record(frame)
            provider, calls = self._advancing_provider()
            result = self._run(provider, evaluate_approved_window, [record])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["status"], "SIGNAL")
        self.assertEqual(result[0]["direction"], "CALL")
        self.assertEqual(result[0]["is_otc"], False)
        self.assertEqual(result[0]["platform"], "Binomo")
        self.assertEqual(result[0]["instrument"], "EUR/USD")
        self.assertEqual(result[0]["expiry_seconds"], 60)
        self.assertEqual(result[0]["analysis_window_minutes"], 5)
        self.assertEqual(result[0]["samples_collected"], 2)
        self.assertEqual(len(calls), 2)

    def test_unmet_teacher_condition_returns_no_signal(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / "reviewed-frame.jpg"
            frame.write_bytes(b"reviewed chart evidence")
            record = self._approved_record(frame)
            provider, _ = self._advancing_provider(latest_close=0.8)
            result = self._run(provider, evaluate_approved_window, [record])
        self.assertEqual(result[0]["status"], "NO_SIGNAL")

    def test_conflicting_approved_strategies_abstain(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / "reviewed-frame.jpg"
            frame.write_bytes(b"reviewed chart evidence")
            records = [
                self._approved_record(frame, "CALL"),
                self._approved_record(frame, "PUT"),
            ]
            provider, calls = self._advancing_provider()
            result = self._run(provider, evaluate_approved_window, records)
        self.assertEqual(result[0]["status"], "NO_SIGNAL")
        self.assertIn("disagree", result[0]["reason"])
        self.assertEqual(len(calls), 2)

    def test_analysis_duration_is_observed_before_any_signal_is_returned(self):
        with tempfile.TemporaryDirectory() as directory:
            frame = Path(directory) / "reviewed-frame.jpg"
            frame.write_bytes(b"reviewed chart evidence")
            record = self._approved_record(frame)
            provider, calls = self._advancing_provider()
            result = self._run(provider, evaluate_approved_window, [record], analysis_minutes=10)
        self.assertEqual(result[0]["status"], "SIGNAL")
        self.assertEqual(result[0]["analysis_window_minutes"], 10)
        self.assertEqual(result[0]["samples_collected"], 3)
        self.assertEqual(len(calls), 3)

    def test_platform_or_instrument_change_aborts_the_window(self):
        provider, calls = self._advancing_provider(
            change_after_first={"instrument": "GBP/USD"}
        )
        result = self._run(provider, evaluate_approved_window, [{"status": "hypothesis"}])
        self.assertEqual(result[0]["status"], "NO_SIGNAL")
        self.assertIn("changed during analysis", result[0]["reason"])
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
