import unittest
import tempfile
from datetime import datetime, timezone

from signal_session import generate_signal_over_window


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def monotonic(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


class SignalSessionTests(unittest.TestCase):
    def snapshot(self, **updates):
        value = {
            "market_type": "binary_options_live",
            "is_otc": False,
            "market_open": True,
            "provider": "test-feed",
            "platform": "Pocket Option",
            "instrument": "EUR/USD",
            "timestamp": datetime.now(timezone.utc),
            "candle_interval_seconds": 60,
            "candles": [{
                "timestamp": datetime.now(timezone.utc),
                "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1,
            }],
        }
        value.update(updates)
        return value

    def test_only_5_10_or_15_minute_windows_are_allowed(self):
        result = generate_signal_over_window(
            lambda: self.snapshot(), analysis_minutes=7,
            evaluator=lambda *_: {"direction": "CALL"},
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertIn("5, 10, or 15", result["reason"])

    def test_missing_provider_or_evaluator_fails_without_waiting(self):
        clock = FakeClock()
        missing_provider = generate_signal_over_window(
            None, evaluator=lambda *_: {}, monotonic=clock.monotonic,
            sleep=clock.sleep,
        )
        missing_evaluator = generate_signal_over_window(
            lambda: self.snapshot(), evaluator=None, monotonic=clock.monotonic,
            sleep=clock.sleep,
        )
        self.assertEqual(missing_provider["status"], "NO_SIGNAL")
        self.assertEqual(missing_evaluator["status"], "NO_SIGNAL")
        self.assertEqual(clock.value, 0)

    def test_otc_or_unavailable_snapshot_aborts_session(self):
        clock = FakeClock()
        calls = []
        result = generate_signal_over_window(
            lambda: self.snapshot(is_otc=True),
            evaluator=lambda *_: self.fail("OTC must never reach evaluator"),
            analysis_minutes=5, monotonic=clock.monotonic, sleep=clock.sleep,
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertEqual(result["samples_collected"], 0)

    def test_window_evaluator_runs_only_after_full_selected_window(self):
        clock = FakeClock()
        provider_calls = []
        evaluator_calls = []

        def provider():
            provider_calls.append(clock.value)
            return self.snapshot()

        def evaluator(snapshots, strategy):
            evaluator_calls.append((clock.value, len(snapshots)))
            return {"direction": "CALL", "entry_price": 1.1, "expiry_seconds": 60}

        with tempfile.NamedTemporaryFile() as frame:
            approved_strategy = {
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
                    "signal_logic": {
                        "version": 1,
                        "direction": "CALL",
                        "conditions": [{
                            "left": "latest.close",
                            "operator": "gt",
                            "right": {"field": "previous.close"},
                        }],
                    },
                    "parse_status": "explicit_conditional",
                    "condition": "reviewed price condition",
                    "action": "reviewed entry action",
                    "expiry_seconds": 60,
                    "source_lesson_id": 1,
                    "source_evidence": {
                        "evidence_checked": True,
                        "source_excerpt": "human-reviewed teacher excerpt",
                        "start": 1.0, "end": 2.0,
                        "related_frames": [{"path": frame.name, "timestamp": 1.5}],
                        "review_attestation": {"linked_chart_frames_checked": True},
                    },
                },
            }
            result = generate_signal_over_window(
                provider, approved_strategy=approved_strategy, evaluator=evaluator,
                analysis_minutes=5, poll_interval_seconds=150,
                monotonic=clock.monotonic, sleep=clock.sleep,
            )
        self.assertEqual(clock.value, 300)
        self.assertEqual(len(provider_calls), 3)
        self.assertEqual(evaluator_calls, [(300, 3)])
        self.assertEqual(result["status"], "SIGNAL")
        self.assertEqual(result["analysis_window_minutes"], 5)
        self.assertEqual(result["samples_collected"], 3)


    def test_repeated_quote_timestamp_aborts_without_evaluation(self):
        clock = FakeClock()
        snapshot = self.snapshot()
        calls = []

        def provider():
            calls.append(clock.value)
            return snapshot

        result = generate_signal_over_window(
            provider,
            evaluator=lambda *_: self.fail("Repeated quote must not reach evaluator"),
            analysis_minutes=5, poll_interval_seconds=1,
            monotonic=clock.monotonic, sleep=clock.sleep,
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertEqual(result["samples_collected"], 1)
        self.assertIn("timestamps did not advance", result["reason"])

    def test_instrument_change_aborts_analysis_session(self):
        clock = FakeClock()
        calls = []

        def provider():
            calls.append(clock.value)
            if len(calls) == 1:
                return self.snapshot()
            return self.snapshot(instrument="GBP/USD")

        result = generate_signal_over_window(
            provider,
            evaluator=lambda *_: self.fail("Changed instrument must not reach evaluator"),
            analysis_minutes=5, poll_interval_seconds=1,
            monotonic=clock.monotonic, sleep=clock.sleep,
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertEqual(result["samples_collected"], 1)
        self.assertIn("changed during analysis", result["reason"])

    def test_provider_exception_aborts_safely(self):
        clock = FakeClock()

        def provider():
            raise OSError("feed disconnected")

        result = generate_signal_over_window(
            provider, evaluator=lambda *_: self.fail("Disconnected feed must not reach evaluator"),
            analysis_minutes=5, monotonic=clock.monotonic, sleep=clock.sleep,
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertEqual(result["samples_collected"], 0)
        self.assertIn("feed disconnected", result["reason"])

    def test_non_finite_poll_intervals_are_rejected_without_waiting(self):
        clock = FakeClock()
        for interval in (float("nan"), float("inf"), float("-inf"), True, 0):
            result = generate_signal_over_window(
                lambda: self.snapshot(), evaluator=lambda *_: {},
                poll_interval_seconds=interval,
                monotonic=clock.monotonic, sleep=clock.sleep,
            )
            self.assertEqual(result["status"], "NO_SIGNAL")
            self.assertIn("positive finite", result["reason"])
        self.assertEqual(clock.value, 0)

    def test_invalid_monotonic_clock_fails_closed(self):
        result = generate_signal_over_window(
            lambda: self.snapshot(), evaluator=lambda *_: {},
            monotonic=lambda: float("nan"), sleep=lambda _seconds: None,
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertIn("clock returned an invalid", result["reason"])


if __name__ == "__main__":
    unittest.main()
