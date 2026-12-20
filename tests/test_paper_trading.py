import tempfile, unittest
from datetime import datetime,timedelta,timezone
from paper_trading import PaperTradingError,PaperTradingLedger

class PaperTradingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.ledger=PaperTradingLedger(self.tmp.name+"/paper.db",max_trades_per_day=10,max_daily_loss=2,max_consecutive_losses=2,fixed_stake=1,max_stake=1)
  self.now=datetime(2026,12,10,10,tzinfo=timezone.utc)
  self.signal={"status":"SIGNAL","market_type":"binary_options_live","is_otc":False,"direction":"CALL","entry_price":1.2,"expiry_seconds":60,"source_evidence_approved":True,"strategy_approved":True,"platform":"Pocket Option","instrument":"EUR/USD"}
 def tearDown(self): self.tmp.cleanup()
 def record(self,ident="sig-1",signal=None,platform="Pocket Option",instrument="EUR/USD"):
  return self.ledger.record_signal(signal or self.signal,signal_id=ident,platform=platform,instrument=instrument,payout_rate=.8,now=self.now)
 def settle(self,trade,price=1.3,offset=60):
  return self.ledger.settle_trade(trade["id"],price,settled_at=self.now+timedelta(seconds=offset),settlement_source="fixture-reference",settlement_reference="test://candle/1",settlement_verified=True)
 def test_valid_trade_and_auditable_settlement(self):
  trade=self.record(); result=self.settle(trade)
  self.assertEqual(result["outcome"],"WIN"); self.assertTrue(result["settlement_verified"]); self.assertEqual(result["settlement_source"],"fixture-reference")
 def test_rejects_otc_unapproved_and_non_forex(self):
  for change in ({"is_otc":True},{"market_type":"forex"},{"source_evidence_approved":False},{"strategy_approved":False},{"status":"NO_SIGNAL"}):
   with self.assertRaises(PaperTradingError): self.record(signal=dict(self.signal,**change))
  for pair in ("EUR/USD-OTC","BTC/USD","EUR","USDEURX","EUR/EUR"):
   with self.assertRaises(PaperTradingError): self.record("bad-"+pair,signal=self.signal,instrument=pair)
 def test_signal_platform_and_instrument_must_match(self):
  with self.assertRaises(PaperTradingError): self.record(signal=dict(self.signal,platform="Binomo"))
  with self.assertRaises(PaperTradingError): self.record(instrument="GBP/USD")
 def test_paper_platform_allowlist_matches_live_market_gate(self):
  from market_data import SUPPORTED_PLATFORMS
  from paper_trading import PLATFORMS
  self.assertEqual(PLATFORMS, frozenset(SUPPORTED_PLATFORMS))
  self.assertNotIn("quotex", PLATFORMS)

 def test_quotex_intake_is_disabled(self):
  with self.assertRaises(PaperTradingError): self.record(platform="Quotex",signal=dict(self.signal,platform="Quotex"))
 def test_put_loss_and_equal_price_push(self):
  put=dict(self.signal,direction="PUT"); trade=self.record("put",put); self.assertEqual(self.settle(trade)["outcome"],"LOSS")
  push=self.record("push",dict(self.signal)); result=self.ledger.settle_trade(push["id"],1.2,settled_at=self.now+timedelta(seconds=60),settlement_source="fixture",settlement_reference="fixture://tie",settlement_verified=True); self.assertEqual(result["outcome"],"PUSH")
 def test_settlement_requires_provenance_and_verification(self):
  trade=self.record()
  with self.assertRaises(PaperTradingError): self.ledger.settle_trade(trade["id"],1.3,settled_at=self.now+timedelta(seconds=60))
  with self.assertRaises(PaperTradingError): self.ledger.settle_trade(trade["id"],1.3,settled_at=self.now+timedelta(seconds=60),settlement_source="feed",settlement_reference="ref",settlement_verified=False)
 def test_rejects_future_settlement_timestamp(self):
  trade=self.record("future-settlement")
  future=datetime.now(timezone.utc)+timedelta(hours=1)
  with self.assertRaises(PaperTradingError):
   self.ledger.settle_trade(trade["id"],1.3,settled_at=future,settlement_source="fixture",settlement_reference="future://settlement",settlement_verified=True)

 def test_expiry_duplicate_and_daily_limit(self):
  trade=self.record()
  with self.assertRaises(PaperTradingError): self.ledger.settle_trade(trade["id"],1.3,settled_at=self.now+timedelta(seconds=59),settlement_source="feed",settlement_reference="ref",settlement_verified=True)
  self.settle(trade)
  with self.assertRaises(PaperTradingError): self.record()
  limited=PaperTradingLedger(self.tmp.name+"/limited.db",max_trades_per_day=1,max_daily_loss=10)
  limited.record_signal(self.signal,signal_id="a",platform="Pocket Option",instrument="EUR/USD",payout_rate=.8,now=self.now)
  with self.assertRaises(PaperTradingError): limited.record_signal(self.signal,signal_id="b",platform="Pocket Option",instrument="EUR/USD",payout_rate=.8,now=self.now)
 def test_consecutive_loss_stop(self):
  for i in range(2):
   trade=self.record("loss-"+str(i)); self.ledger.settle_trade(trade["id"],1.1,settled_at=self.now+timedelta(seconds=60+i),settlement_source="fixture",settlement_reference="loss/"+str(i),settlement_verified=True)
  self.assertFalse(self.ledger.risk_status(now=self.now)["allowed"])
  with self.assertRaises(PaperTradingError): self.record("blocked")
 def test_zero_payout_is_valid_but_above_one_is_not(self):
  self.ledger.record_signal(self.signal,signal_id="zero",platform="Pocket Option",instrument="EUR/USD",payout_rate=0,now=self.now)
  with self.assertRaises(PaperTradingError): self.ledger.record_signal(self.signal,signal_id="bad",platform="Pocket Option",instrument="EUR/USD",payout_rate=1.1,now=self.now)
 def test_summary_is_paper_only(self):
  self.record(); summary=self.ledger.performance_summary(now=self.now)
  self.assertFalse(summary["is_real_money"]); self.assertEqual(summary["pending_trades"],1); self.assertIsNone(summary["win_rate"])
 def test_legacy_schema_migrates(self):
  import sqlite3
  path=self.tmp.name+"/legacy.db"; db=sqlite3.connect(path); db.execute("CREATE TABLE paper_trades (id INTEGER PRIMARY KEY, signal_id TEXT, created_at TEXT, settled_at TEXT, platform TEXT, instrument TEXT, direction TEXT, entry_price REAL, expiry_seconds INTEGER, stake REAL, payout_rate REAL, settlement_price REAL, outcome TEXT, profit REAL, metadata_json TEXT)"); db.commit(); db.close()
  migrated=PaperTradingLedger(path); cols={r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(paper_trades)")}; self.assertIn("settlement_verified",cols)

if __name__=="__main__": unittest.main()
