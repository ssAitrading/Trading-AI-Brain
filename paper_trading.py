"""Fail-closed local paper ledger for approved live Binary Options Forex signals.

No broker connectivity, order placement, or real-money functionality exists.
"""
from __future__ import annotations
import json, math, sqlite3
from datetime import datetime, timezone

CURRENCIES = frozenset("USD EUR GBP JPY CHF CAD AUD NZD CNY HKD SGD INR MXN BRL ZAR TRY SEK NOK DKK PLN CZK HUF ILS KRW THB MYR IDR PHP AED SAR QAR KWD BHD OMR EGP RUB CNH".split())
PLATFORMS = frozenset(("quotex", "pocket option", "binomo", "olymp trade", "iq option"))

def _is_forex_pair(value):
    if not isinstance(value, str): return False
    compact = value.strip().upper().replace("/", "").replace("-", "").replace("_", "")
    return len(compact) == 6 and compact[:3] in CURRENCIES and compact[3:] in CURRENCIES and compact[:3] != compact[3:]

SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_trades (
 id INTEGER PRIMARY KEY AUTOINCREMENT, signal_id TEXT NOT NULL UNIQUE,
 created_at TEXT NOT NULL, settled_at TEXT, platform TEXT NOT NULL,
 instrument TEXT NOT NULL, direction TEXT NOT NULL CHECK(direction IN ('CALL','PUT')),
 entry_price REAL NOT NULL CHECK(entry_price > 0), expiry_seconds INTEGER NOT NULL CHECK(expiry_seconds > 0),
 stake REAL NOT NULL CHECK(stake > 0), payout_rate REAL NOT NULL CHECK(payout_rate >= 0 AND payout_rate <= 1),
 settlement_price REAL, outcome TEXT CHECK(outcome IN ('WIN','LOSS','PUSH')), profit REAL,
 settlement_source TEXT, settlement_reference TEXT, settlement_verified INTEGER NOT NULL DEFAULT 0,
 metadata_json TEXT NOT NULL
);
"""

class PaperTradingError(ValueError): pass

def _now(value=None):
    if value is None: value=datetime.now(timezone.utc)
    if isinstance(value,str):
        try: value=datetime.fromisoformat(value.replace("Z","+00:00"))
        except ValueError as e: raise PaperTradingError("Timestamp is invalid.") from e
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise PaperTradingError("Timestamp must be timezone-aware.")
    return value.astimezone(timezone.utc)

def _number(value,label,allow_zero=False):
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise PaperTradingError(f"{label} must be a finite {'non-negative' if allow_zero else 'positive'} number.")
    try: valid=math.isfinite(value) and (value >= 0 if allow_zero else value > 0)
    except (OverflowError,TypeError,ValueError): valid=False
    if not valid: raise PaperTradingError(f"{label} must be a finite {'non-negative' if allow_zero else 'positive'} number.")
    return float(value)

class PaperTradingLedger:
    def __init__(self,database_path,*,max_trades_per_day=20,max_daily_loss=5.0,max_consecutive_losses=3,fixed_stake=1.0,max_stake=1.0):
        self.database_path=str(database_path)
        if type(max_trades_per_day) is not int or max_trades_per_day<1 or type(max_consecutive_losses) is not int or max_consecutive_losses<1:
            raise PaperTradingError("Trade and loss limits must be positive integers.")
        self.max_daily_loss=_number(max_daily_loss,"max_daily_loss")
        self.fixed_stake=_number(fixed_stake,"fixed_stake"); self.max_stake=_number(max_stake,"max_stake")
        if self.fixed_stake>self.max_stake: raise PaperTradingError("Fixed stake cannot exceed max_stake.")
        self.max_trades_per_day=max_trades_per_day; self.max_consecutive_losses=max_consecutive_losses
        with self._connect() as db:
            db.executescript(SCHEMA)
            columns={r["name"] for r in db.execute("PRAGMA table_info(paper_trades)")}
            for name,decl in (("settlement_source","TEXT"),("settlement_reference","TEXT"),("settlement_verified","INTEGER NOT NULL DEFAULT 0")):
                if name not in columns: db.execute(f"ALTER TABLE paper_trades ADD COLUMN {name} {decl}")

    def _connect(self):
        db=sqlite3.connect(self.database_path,timeout=20,isolation_level=None)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA busy_timeout=20000")
        return db

    def _day_rows(self,db,now):
        return db.execute("SELECT * FROM paper_trades WHERE substr(created_at,1,10)=? ORDER BY id",(now.date().isoformat(),)).fetchall()

    def _risk(self,rows):
        settled=[r for r in rows if r["outcome"] is not None]
        profit=sum(float(r["profit"] or 0) for r in settled)
        consecutive=0
        for r in reversed(settled):
            if r["outcome"]=="LOSS": consecutive+=1
            else: break
        reasons=[]
        if len(rows)>=self.max_trades_per_day: reasons.append("Daily paper-trade count limit reached.")
        if profit<=-self.max_daily_loss: reasons.append("Daily paper-loss limit reached.")
        if consecutive>=self.max_consecutive_losses: reasons.append("Consecutive paper-loss stop reached.")
        if any(r["outcome"] is None for r in rows): reasons.append("An earlier paper trade is still awaiting settlement.")
        return {"allowed":not reasons,"reasons":reasons,"trades_today":len(rows),"settled_profit_today":round(profit,8),"consecutive_losses":consecutive,"fixed_stake":self.fixed_stake,"max_daily_loss":self.max_daily_loss}

    def risk_status(self,*,now=None):
        now=_now(now)
        with self._connect() as db: return self._risk(self._day_rows(db,now))

    def record_signal(self,signal,*,signal_id,platform,instrument,payout_rate,now=None):
        now=_now(now)
        if not isinstance(signal,dict) or signal.get("status")!="SIGNAL": raise PaperTradingError("Only a validated SIGNAL may enter paper trading.")
        if signal.get("market_type")!="binary_options_live" or signal.get("is_otc") is not False: raise PaperTradingError("Only explicitly confirmed live non-OTC Binary Options signals are eligible.")
        if signal.get("direction") not in ("CALL","PUT"): raise PaperTradingError("Signal direction must be CALL or PUT.")
        if not isinstance(signal_id,str) or not signal_id.strip(): raise PaperTradingError("A stable non-empty signal_id is required.")
        if not isinstance(platform,str) or platform.casefold().strip() not in PLATFORMS: raise PaperTradingError("A supported platform identity is required.")
        if platform.casefold().strip()=="quotex": raise PaperTradingError("Quotex paper intake is disabled pending compliance clearance.")
        if not _is_forex_pair(instrument): raise PaperTradingError("Only valid Forex currency pairs are permitted.")
        if (signal.get("platform") != platform or not isinstance(signal.get("instrument"), str)
                or signal["instrument"].upper().replace("-", "/").replace("_", "/")
                != instrument.upper().replace("-", "/").replace("_", "/")):
            raise PaperTradingError("Signal platform and instrument must exactly match the paper-trade request.")
        entry=_number(signal.get("entry_price"),"entry_price")
        expiry=signal.get("expiry_seconds")
        if type(expiry) is not int or expiry<=0: raise PaperTradingError("Approved positive integer expiry is required.")
        payout=_number(payout_rate,"payout_rate",allow_zero=True)
        if payout>1: raise PaperTradingError("payout_rate must be a decimal from 0 to 1.")
        if signal.get("source_evidence_approved") is not True or signal.get("strategy_approved") is not True:
            raise PaperTradingError("Signal must carry explicit approved source evidence and strategy approval.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if db.execute("SELECT 1 FROM paper_trades WHERE signal_id=?",(signal_id,)).fetchone():
                    raise PaperTradingError("This signal_id has already been paper-traded.")
                status=self._risk(self._day_rows(db,now))
                if not status["allowed"]: raise PaperTradingError("Paper trading stopped: "+" ".join(status["reasons"]))
                cur=db.execute("""INSERT INTO paper_trades
                (signal_id,created_at,platform,instrument,direction,entry_price,expiry_seconds,stake,payout_rate,metadata_json)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",(signal_id,now.isoformat(),platform.strip(),instrument.strip().upper().replace("-","/"),signal["direction"],entry,expiry,self.fixed_stake,payout,json.dumps({"market_type":"binary_options_live","is_otc":False},sort_keys=True)))
                trade_id=cur.lastrowid
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK"); raise
        return self.get_trade(trade_id)

    def settle_trade(self,trade_id,settlement_price,*,settled_at=None,settlement_source=None,settlement_reference=None,settlement_verified=False):
        price=_number(settlement_price,"settlement_price"); settled_at=_now(settled_at)
        if settled_at > datetime.now(timezone.utc):
            raise PaperTradingError("Cannot settle a paper trade using a future timestamp.")
        if not isinstance(settlement_source,str) or not settlement_source.strip() or not isinstance(settlement_reference,str) or not settlement_reference.strip() or settlement_verified is not True:
            raise PaperTradingError("Settlement requires a named source, reference, and explicit verification.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row=db.execute("SELECT * FROM paper_trades WHERE id=?",(trade_id,)).fetchone()
                if row is None: raise PaperTradingError("Paper trade not found.")
                if row["outcome"] is not None: raise PaperTradingError("Paper trade is already settled.")
                created=_now(row["created_at"])
                if (settled_at-created).total_seconds()<row["expiry_seconds"]: raise PaperTradingError("Cannot settle before the approved expiry.")
                entry=float(row["entry_price"])
                if price==entry: outcome,profit="PUSH",0.0
                elif (row["direction"]=="CALL" and price>entry) or (row["direction"]=="PUT" and price<entry): outcome,profit="WIN",float(row["stake"])*float(row["payout_rate"])
                else: outcome,profit="LOSS",-float(row["stake"])
                db.execute("""UPDATE paper_trades SET settled_at=?,settlement_price=?,outcome=?,profit=?,settlement_source=?,settlement_reference=?,settlement_verified=1 WHERE id=?""",(settled_at.isoformat(),price,outcome,profit,settlement_source.strip(),settlement_reference.strip(),trade_id))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK"); raise
        return self.get_trade(trade_id)

    def get_trade(self,trade_id):
        with self._connect() as db: row=db.execute("SELECT * FROM paper_trades WHERE id=?",(trade_id,)).fetchone()
        if row is None: return None
        result=dict(row); result["metadata"]=json.loads(result.pop("metadata_json")); return result

    def performance_summary(self,*,now=None):
        now=_now(now)
        with self._connect() as db:
            rows=self._day_rows(db,now); all_rows=db.execute("SELECT * FROM paper_trades ORDER BY id").fetchall()
        settled=[r for r in all_rows if r["outcome"] is not None]
        wins=sum(r["outcome"]=="WIN" for r in settled); losses=sum(r["outcome"]=="LOSS" for r in settled); pushes=sum(r["outcome"]=="PUSH" for r in settled)
        profit=sum(float(r["profit"] or 0) for r in settled); daily=sum(float(r["profit"] or 0) for r in rows if r["outcome"] is not None); resolved=wins+losses
        return {"total_trades":len(all_rows),"settled_trades":len(settled),"pending_trades":len(all_rows)-len(settled),"wins":wins,"losses":losses,"pushes":pushes,"win_rate":round(wins/resolved,4) if resolved else None,"net_paper_profit":round(profit,8),"settled_profit_today":round(daily,8),"is_real_money":False}
