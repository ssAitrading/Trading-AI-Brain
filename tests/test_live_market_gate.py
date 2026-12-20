import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

from market_data import LiveMarketUnavailable, MarketOpenWatcher, get_market_data, get_market_status, validate_live_snapshot
from signal_engine import generate_signal


class LiveMarketGateTests(unittest.TestCase):
    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.chart_frame = os.path.join(self._temp_dir.name, "reviewed-frame.jpg")
        with open(self.chart_frame, "wb") as frame:
            frame.write(b"reviewed test chart frame")

    def tearDown(self):
        self._temp_dir.cleanup()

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
            "candles": [{"timestamp": datetime.now(timezone.utc),
                         "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1}],
        }
        value.update(updates)
        return value

    def test_no_provider_fails_closed(self):
        with self.assertRaises(LiveMarketUnavailable):
            get_market_data()
        self.assertFalse(get_market_status()["market_open"])

    def test_only_explicit_live_non_otc_snapshot_is_accepted(self):
        self.assertEqual(validate_live_snapshot(self.snapshot())["instrument"], "EUR/USD")
        for updates in ({"market_type": "forex"}, {"market_type": "otc"},
                        {"is_otc": True}, {"is_otc": None},
                        {"market_open": False}, {"market_open": None}):
            with self.subTest(updates=updates):
                with self.assertRaises(LiveMarketUnavailable):
                    validate_live_snapshot(self.snapshot(**updates))

    def test_non_forex_and_quotex_snapshots_are_rejected(self):
        for instrument in ("BTC/USD", "XAU/USD", "EUR/USD-OTC", "EUR/EUR", "EUR"):
            with self.subTest(instrument=instrument):
                with self.assertRaises(LiveMarketUnavailable):
                    validate_live_snapshot(self.snapshot(instrument=instrument))
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(platform="Quotex"))

    def test_market_status_distinguishes_explicitly_closed_from_unavailable(self):
        closed = self.snapshot(market_open=False)
        status = get_market_status(lambda: closed)
        self.assertEqual(status["status"], "closed")
        self.assertFalse(status["market_open"])
        unavailable = get_market_status(lambda: self.snapshot(market_open=None))
        self.assertEqual(unavailable["status"], "unavailable")

    def test_closed_market_status_rejects_non_forex_and_otc_instruments(self):
        for instrument in ("BTC/USD", "XAU/USD", "EUR/USD-OTC", "EUR/EUR", "EUR"):
            with self.subTest(instrument=instrument):
                status = get_market_status(
                    lambda instrument=instrument: self.snapshot(
                        market_open=False, instrument=instrument
                    )
                )
                self.assertEqual(status["status"], "unavailable")
                self.assertFalse(status["market_open"])

    def test_stale_or_timezone_naive_data_is_rejected(self):
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(timestamp=datetime.now(timezone.utc)-timedelta(seconds=30)))
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(timestamp=datetime.now()))

    def test_invalid_ohlc_is_rejected(self):
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(candles=[{"timestamp": datetime.now(timezone.utc), "open": 2, "high": 1, "low": 0.5, "close": 1}]))

    def test_unrepresentably_large_ohlc_values_are_rejected(self):
        huge = 10 ** 10000
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(candles=[{
                "timestamp": datetime.now(timezone.utc),
                "open": huge, "high": huge, "low": 1, "close": 1
            }]))

    def test_non_positive_ohlc_prices_are_rejected(self):
        for value in (0, -0.1):
            with self.subTest(value=value):
                candle = {"timestamp": datetime.now(timezone.utc),
                          "open": 1.0, "high": 1.2, "low": value, "close": 1.1}
                with self.assertRaises(LiveMarketUnavailable):
                    validate_live_snapshot(self.snapshot(candles=[candle]))

    def test_stale_candles_are_rejected_even_when_snapshot_timestamp_is_fresh(self):
        old_candle = {"timestamp": datetime.now(timezone.utc) - timedelta(seconds=120),
                      "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1}
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(candles=[old_candle]))

    def test_candle_timestamps_must_be_present_ordered_and_not_future(self):
        now = datetime.now(timezone.utc)
        valid = {"timestamp": now, "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1}
        missing = dict(valid)
        missing.pop("timestamp")
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(candles=[missing]))
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(candles=[valid, dict(valid, timestamp=now - timedelta(seconds=1))]))
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(candles=[dict(valid, timestamp=now + timedelta(seconds=30))]))

    def test_candle_interval_is_required_and_positive(self):
        for interval in (None, 0, -1, True, 1.5, 30, 1800, 10 ** 10000):
            with self.subTest(interval=interval):
                with self.assertRaises(LiveMarketUnavailable):
                    validate_live_snapshot(self.snapshot(candle_interval_seconds=interval))

    def test_invalid_quote_age_configuration_and_naive_clock_are_rejected(self):
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(), max_age_seconds=10 ** 10000)
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(), now=datetime.now())

    def test_live_data_without_teacher_strategy_never_generates_signal(self):
        self.assertEqual(generate_signal(self.snapshot())["status"], "NO_SIGNAL")

    def test_signal_approval_requires_available_reviewed_chart_frames(self):
        strategy = {
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": True,
            "needs_human_review": False,
            "signal_approved": True,
            "signal_approval": {
                "source_excerpt_reviewed": True,
                "entry_conditions_reviewed": True,
                "expiry_reviewed": True,
                "approved_for_signal_generation": True,
            },
            "parse_status": "explicit_conditional",
            "condition": "price closes beyond the reviewed level",
            "action": "enter only after the reviewed confirmation",
            "expiry_seconds": 60,
            "source_lesson_id": 1,
            "source_evidence": {
                "evidence_checked": True,
                "source_excerpt": "checked teacher excerpt",
                "start": 1.0,
                "end": 2.0,
                "review_attestation": {"linked_chart_frames_checked": True},
            },
        }
        result = generate_signal(
            self.snapshot(),
            approved_strategy={"status": "approved",
                               "source_market_type": "binary_options_live",
                               "source_market_confirmed": True,
                               "strategy": strategy},
            evaluator=lambda *_: {"direction": "CALL",
                                  "entry_price": 1.1,
                                  "expiry_seconds": 60},
        )
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_human_reviewed_observation_alone_is_not_signal_approved(self):
        strategy = {
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": True,
            "needs_human_review": False,
            "parse_status": "explicit_conditional",
            "condition": "price closes beyond the reviewed level",
            "action": "enter only after the reviewed confirmation",
            "expiry_seconds": 60,
            "source_lesson_id": 1,
            "source_evidence": {"evidence_checked": True,
                                "source_excerpt": "checked teacher excerpt",
                                "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}},
        }
        result = generate_signal(
            self.snapshot(),
            approved_strategy={"status": "approved",
                               "source_market_type": "binary_options_live",
                               "source_market_confirmed": True,
                               "strategy": strategy},
            evaluator=lambda *_: {"direction": "CALL",
                                  "entry_price": 1.1,
                                  "expiry_seconds": 60},
        )
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_strategy_requires_explicit_condition_action_and_approved_expiry(self):
        base = {
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": True,
            "needs_human_review": False,
            "parse_status": "explicit_conditional",
            "condition": "price closes beyond the reviewed level",
            "action": "enter only after the reviewed confirmation",
            "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
            "source_lesson_id": 1,
            "source_evidence": {"evidence_checked": True,
                                "source_excerpt": "checked teacher excerpt",
                                "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}},
        }
        invalid_updates = (
            {"parse_status": "unparsed"},
            {"condition": None},
            {"action": ""},
            {"expiry_seconds": None},
            {"expiry_seconds": 0},
            {"expiry_seconds": True},
        )
        for updates in invalid_updates:
            with self.subTest(updates=updates):
                strategy = dict(base)
                strategy.update(updates)
                result = generate_signal(
                    self.snapshot(),
                    approved_strategy={"status": "approved",
                                        "source_market_type": "binary_options_live",
                                        "source_market_confirmed": True,
                                        "strategy": strategy},
                    evaluator=lambda *_: {"direction": "CALL",
                                          "entry_price": 1.1,
                                          "expiry_seconds": 60},
                )
                self.assertEqual(result["status"], "NO_SIGNAL")

    def test_evaluator_expiry_must_match_human_approved_strategy(self):
        strategy = {
            "market_type": "binary_options_live",
            "eligible_for_strategy_learning": True,
            "human_verified": True,
            "needs_human_review": False,
            "parse_status": "explicit_conditional",
            "condition": "price closes beyond the reviewed level",
            "action": "enter only after the reviewed confirmation",
            "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
            "source_lesson_id": 1,
            "source_evidence": {"evidence_checked": True,
                                "source_excerpt": "checked teacher excerpt",
                                "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}},
        }
        result = generate_signal(
            self.snapshot(),
            approved_strategy={"status": "approved",
                               "source_market_type": "binary_options_live",
                               "source_market_confirmed": True,
                               "strategy": strategy},
            evaluator=lambda *_: {"direction": "CALL",
                                  "entry_price": 1.1,
                                  "expiry_seconds": 30},
        )
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_signal_rejects_unrepresentably_large_evidence_timestamps(self):
        huge = 10 ** 10000
        strategy = {"status": "approved", "source_market_type": "binary_options_live",
                    "source_market_confirmed": True,
                    "strategy": {"market_type": "binary_options_live",
                                 "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                                 "human_verified": True, "needs_human_review": False,
                                 "source_lesson_id": 1,
                                 "source_evidence": {"evidence_checked": True,
                                                     "source_excerpt": "checked teacher excerpt",
                                                     "start": huge, "end": huge + 1,
                                                     "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                                     "review_attestation": {"linked_chart_frames_checked": True}}}}
        result = generate_signal(self.snapshot(), approved_strategy=strategy,
                                 evaluator=lambda *_: {"direction": "CALL",
                                                       "entry_price": 1.1,
                                                       "expiry_seconds": 60})
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_unverified_strategy_never_generates_signal(self):
        result = generate_signal(self.snapshot(), approved_strategy={
            "status": "approved", "source_market_type": "binary_options_live",
            "source_market_confirmed": True,
            "strategy": {"market_type": "binary_options_live",
                         "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                         "human_verified": False, "needs_human_review": False,
                         "source_lesson_id": 1,
                         "source_evidence": {"evidence_checked": True,
                                             "source_excerpt": "checked excerpt",
                                             "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}}},
        }, evaluator=lambda *_: {"direction": "CALL",
                                 "entry_price": 1.1, "expiry_seconds": 60})
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_evaluator_cannot_override_market_closed_or_otc_gate(self):
        evaluator = lambda *_: {"direction": "CALL"}
        strategy = {"status": "approved", "source_market_type": "binary_options_live",
                    "source_market_confirmed": True,
                    "strategy": {"market_type": "binary_options_live", "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                                 "human_verified": True, "needs_human_review": False,
                                 "source_lesson_id": 1,
                                 "source_evidence": {"evidence_checked": True, "source_excerpt": "checked teacher excerpt",
                                                     "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}}}}
        for updates in ({"market_open": False}, {"is_otc": True}):
            result = generate_signal(self.snapshot(**updates), approved_strategy=strategy,
                                     evaluator=evaluator)
            self.assertEqual(result["status"], "NO_SIGNAL")

    def test_otc_instrument_name_is_rejected_even_if_flag_is_false(self):
        with self.assertRaises(LiveMarketUnavailable):
            validate_live_snapshot(self.snapshot(instrument="EURUSD-OTC"))

    def test_provider_exception_means_market_unavailable(self):
        status = get_market_status(lambda: (_ for _ in ()).throw(TimeoutError("feed timeout")))
        self.assertFalse(status["market_open"])

    def test_market_open_watcher_notifies_only_on_transition(self):
        watcher = MarketOpenWatcher()
        events = []
        closed = self.snapshot(market_open=False)
        opened = self.snapshot()
        watcher.poll(lambda: closed, events.append)
        watcher.poll(lambda: opened, events.append)
        watcher.poll(lambda: opened, events.append)
        watcher.poll(lambda: closed, events.append)
        watcher.poll(lambda: opened, events.append)
        self.assertEqual(len(events), 2)

    def test_legacy_forex_strategy_cannot_generate_binary_signal(self):
        strategy = {"status": "approved", "source_market_type": "forex",
                    "source_market_confirmed": True,
                    "strategy": {"market_type": "forex", "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                                 "human_verified": True, "needs_human_review": False,
                                 "source_lesson_id": 1,
                                 "source_evidence": {"evidence_checked": True,
                                                     "source_excerpt": "checked teacher excerpt",
                                                     "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}}}}
        result = generate_signal(self.snapshot(), approved_strategy=strategy,
                                 evaluator=lambda *_: {"direction": "CALL",
                                                       "entry_price": 1.1, "expiry_seconds": 60})
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_signal_requires_expiry_and_entry_price(self):
        strategy = {"status": "approved", "source_market_type": "binary_options_live",
                    "source_market_confirmed": True,
                    "strategy": {"market_type": "binary_options_live", "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                                 "human_verified": True, "needs_human_review": False,
                                 "source_lesson_id": 1,
                                 "source_evidence": {"evidence_checked": True, "source_excerpt": "checked teacher excerpt",
                                                     "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}}}}
        result = generate_signal(self.snapshot(), approved_strategy=strategy,
                                 evaluator=lambda *_: {"direction": "CALL"})
        self.assertEqual(result["status"], "NO_SIGNAL")

    def test_evaluator_cannot_fabricate_entry_price(self):
        strategy = {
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
                    "version": 1, "direction": "CALL",
                    "conditions": [{
                        "left": "latest.close", "operator": "gt",
                        "right": {"field": "previous.close"},
                    }],
                },
                "parse_status": "explicit_conditional",
                "condition": "price closes above the reviewed level",
                "action": "enter after the reviewed confirmation",
                "expiry_seconds": 60,
                "source_lesson_id": 1,
                "source_evidence": {
                    "evidence_checked": True,
                    "source_excerpt": "checked teacher excerpt",
                    "start": 1.0,
                    "end": 2.0,
                    "related_frames": [{"path": self.chart_frame}],
                    "review_attestation": {"linked_chart_frames_checked": True},
                },
            },
        }
        result = generate_signal(
            self.snapshot(),
            approved_strategy=strategy,
            evaluator=lambda *_: {
                "direction": "CALL", "entry_price": 9.99, "expiry_seconds": 60
            },
        )
        self.assertEqual(result["status"], "NO_SIGNAL")
        self.assertIn("does not match", result["reason"])

    def test_open_notification_waits_until_delivery_callback_is_available(self):
        watcher = MarketOpenWatcher()
        opened = self.snapshot()
        events = []
        watcher.poll(lambda: opened, None)
        watcher.poll(lambda: opened, events.append)
        watcher.poll(lambda: opened, events.append)
        self.assertEqual(len(events), 1)

    def test_valid_evaluator_can_emit_only_call_or_put(self):
        strategy = {"status": "approved", "source_market_type": "binary_options_live",
                    "source_market_confirmed": True,
                    "strategy": {"market_type": "binary_options_live", "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                                 "human_verified": True, "needs_human_review": False,
                                 "source_lesson_id": 1,
                                 "source_evidence": {"evidence_checked": True, "source_excerpt": "checked teacher excerpt",
                                                     "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}}}}
        strategy["strategy"]["signal_logic"] = {
            "version": 1, "direction": "CALL",
            "conditions": [{"left": "latest.close", "operator": "gt",
                            "right": {"field": "previous.close"}}],
        }
        result = generate_signal(self.snapshot(), approved_strategy=strategy,
                                 evaluator=lambda *_: {"direction": "CALL", "reason": "test",
                                                       "entry_price": 1.1, "expiry_seconds": 60})
        self.assertEqual(result["status"], "SIGNAL")
        self.assertEqual(result["direction"], "CALL")

        wrong_direction = generate_signal(
            self.snapshot(), approved_strategy=strategy,
            evaluator=lambda *_: {"direction": "PUT", "entry_price": 1.1,
                                  "expiry_seconds": 60},
        )
        self.assertEqual(wrong_direction["status"], "NO_SIGNAL")
        self.assertIn("does not match", wrong_direction["reason"])
        missing_conditions = {**strategy, "strategy": dict(strategy["strategy"])}
        missing_conditions["strategy"]["signal_logic"] = {
            "version": 1, "direction": "CALL", "conditions": []
        }
        blocked_logic = generate_signal(
            self.snapshot(), approved_strategy=missing_conditions,
            evaluator=lambda *_: {
                "direction": "CALL", "entry_price": 1.1, "expiry_seconds": 60
            },
        )
        self.assertEqual(blocked_logic["status"], "NO_SIGNAL")
        self.assertIn("does not match", blocked_logic["reason"])
        malformed_logic = {**strategy, "strategy": dict(strategy["strategy"])}
        malformed_logic["strategy"]["signal_logic"] = {
            "version": 1, "direction": "CALL",
            "conditions": [{
                "left": ["latest.close"], "operator": "gt",
                "right": {"field": "previous.close"},
            }],
        }
        blocked_malformed = generate_signal(
            self.snapshot(), approved_strategy=malformed_logic,
            evaluator=lambda *_: {
                "direction": "CALL", "entry_price": 1.1, "expiry_seconds": 60
            },
        )
        self.assertEqual(blocked_malformed["status"], "NO_SIGNAL")



        unreviewed = {**strategy, "strategy": dict(strategy["strategy"])}
        unreviewed["strategy"]["signal_approval"] = dict(
            unreviewed["strategy"]["signal_approval"]
        )
        unreviewed["strategy"]["signal_approval"].pop("structured_logic_reviewed")
        blocked = generate_signal(
            self.snapshot(), approved_strategy=unreviewed,
            evaluator=lambda *_: self.fail("Unreviewed structured logic must not run"),
        )
        self.assertEqual(blocked["status"], "NO_SIGNAL")
        self.assertIn("evidence-backed", blocked["reason"])


    def test_signal_rejects_non_positive_or_non_finite_entry_price(self):
        strategy = {"status": "approved", "source_market_type": "binary_options_live",
                    "source_market_confirmed": True,
                    "strategy": {"market_type": "binary_options_live",
                                 "eligible_for_strategy_learning": True,
                         "parse_status": "explicit_conditional",
                         "condition": "price closes beyond the reviewed level",
                         "action": "enter only after the reviewed confirmation",
                         "expiry_seconds": 60,
                         "signal_approved": True,
                         "signal_approval": {
                             "source_excerpt_reviewed": True,
                             "entry_conditions_reviewed": True,
                             "expiry_reviewed": True,
                             "chart_frames_reviewed": True,
                             "structured_logic_reviewed": True,
                             "approved_for_signal_generation": True
                         },
                                 "human_verified": True, "needs_human_review": False,
                                 "source_lesson_id": 1,
                                 "source_evidence": {"evidence_checked": True,
                                                     "source_excerpt": "checked teacher excerpt",
                                                     "start": 1.0, "end": 2.0,
                                "related_frames": [{"path": self.chart_frame, "timestamp": 1.5}],
                                "review_attestation": {"linked_chart_frames_checked": True}}}}
        for entry in (0, -1, float("nan"), float("inf"), -float("inf"), True, 10 ** 10000):
            with self.subTest(entry=entry):
                result = generate_signal(
                    self.snapshot(), approved_strategy=strategy,
                    evaluator=lambda *_args, price=entry: {
                        "direction": "CALL", "entry_price": price,
                        "expiry_seconds": 60})
                self.assertEqual(result["status"], "NO_SIGNAL")


if __name__ == "__main__":
    unittest.main()
