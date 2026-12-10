import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from paper_trading import PaperTradingError, PaperTradingLedger


class PaperTradingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = PaperTradingLedger(
            self.tmp.name + "/paper.db", max_trades_per_day=10,
            max_daily_loss=2, max_consecutive_losses=2,
            fixed_stake=1, max_stake=1,
        )
        self.now = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)
        self.signal = {
            "status": "SIGNAL", "market_type": "binary_options_live",
            "is_otc": False, "direction": "CALL", "entry_price": 1.2,
            "expiry_seconds": 60, "source_evidence_approved": True,
            "strategy_approved": True,
        }

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, ident="sig-1", signal=None):
        return self.ledger.record_signal(
            signal or self.signal, signal_id=ident, platform="Quotex",
            instrument="EUR/USD", payout_rate=0.8, now=self.now,
        )

    def test_rejects_otc_and_unapproved_signals(self):
        for change in ({"is_otc": True}, {"market_type": "forex"},
                       {"source_evidence_approved": False},
                       {"strategy_approved": False}, {"status": "NO_SIGNAL"}):
            candidate = dict(self.signal, **change)
            with self.assertRaises(PaperTradingError):
                self.record(signal=candidate)

    def test_records_and_settles_call_win(self):
        trade = self.record()
        settled = self.ledger.settle_trade(
            trade["id"], 1.3, settled_at=self.now + timedelta(seconds=60))
        self.assertEqual(settled["outcome"], "WIN")
        self.assertAlmostEqual(settled["profit"], 0.8)

    def test_put_loss_and_equal_price_push(self):
        put = dict(self.signal, direction="PUT")
        trade = self.record("put", put)
        result = self.ledger.settle_trade(
            trade["id"], 1.3, settled_at=self.now + timedelta(seconds=60))
        self.assertEqual(result["outcome"], "LOSS")
        push_signal = dict(self.signal, direction="CALL")
        trade2 = self.ledger.record_signal(
            push_signal, signal_id="push", platform="Quotex",
            instrument="EUR/USD", payout_rate=.8,
            now=self.now + timedelta(seconds=1))
        result2 = self.ledger.settle_trade(
            trade2["id"], 1.2, settled_at=self.now + timedelta(seconds=61))
        self.assertEqual(result2["outcome"], "PUSH")
        self.assertEqual(result2["profit"], 0)

    def test_cannot_settle_before_expiry_or_twice(self):
        trade = self.record()
        with self.assertRaises(PaperTradingError):
            self.ledger.settle_trade(trade["id"], 1.3, settled_at=self.now + timedelta(seconds=59))
        self.ledger.settle_trade(trade["id"], 1.3, settled_at=self.now + timedelta(seconds=60))
        with self.assertRaises(PaperTradingError):
            self.ledger.settle_trade(trade["id"], 1.3, settled_at=self.now + timedelta(seconds=120))

    def test_duplicate_signal_and_missing_market_proof_rejected(self):
        self.record()
        with self.assertRaises(PaperTradingError):
            self.record()
        with self.assertRaises(PaperTradingError):
            self.record("missing", dict(self.signal, is_otc=None))

    def test_daily_trade_count_limit(self):
        limited = PaperTradingLedger(self.tmp.name + "/limited.db",
            max_trades_per_day=1, max_daily_loss=10, fixed_stake=1, max_stake=1)
        limited.record_signal(self.signal, signal_id="a", platform="Quotex",
            instrument="EUR/USD", payout_rate=.8, now=self.now)
        with self.assertRaises(PaperTradingError):
            limited.record_signal(self.signal, signal_id="b", platform="Quotex",
                instrument="EUR/USD", payout_rate=.8, now=self.now)

    def test_consecutive_loss_stop(self):
        for index in range(2):
            trade = self.record("loss-" + str(index), dict(self.signal, direction="CALL"))
            self.ledger.settle_trade(trade["id"], 1.1,
                settled_at=self.now + timedelta(seconds=60 + index))
        self.assertFalse(self.ledger.risk_status(now=self.now)["allowed"])
        with self.assertRaises(PaperTradingError):
            self.record("blocked")

    def test_summary_never_claims_real_money(self):
        self.record()
        summary = self.ledger.performance_summary(now=self.now)
        self.assertFalse(summary["is_real_money"])
        self.assertEqual(summary["pending_trades"], 1)
        self.assertIsNone(summary["win_rate"])

    def test_stake_and_expiry_validation(self):
        with self.assertRaises(PaperTradingError):
            PaperTradingLedger(self.tmp.name + "/bad.db", fixed_stake=2, max_stake=1)
        with self.assertRaises(PaperTradingError):
            self.record("bad-expiry", dict(self.signal, expiry_seconds=True))


if __name__ == "__main__":
    unittest.main()
