"""Local paper-trading ledger for explicitly approved live Binary Options signals.

This module never connects to a broker, submits orders, or uses real funds.
It accepts only already-generated, evidence-approved signals and stores a
simulated fixed-stake outcome in a local SQLite database.
"""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    settled_at TEXT,
    platform TEXT NOT NULL,
    instrument TEXT NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('CALL','PUT')),
    entry_price REAL NOT NULL CHECK(entry_price > 0),
    expiry_seconds INTEGER NOT NULL CHECK(expiry_seconds > 0),
    stake REAL NOT NULL CHECK(stake > 0),
    payout_rate REAL NOT NULL CHECK(payout_rate >= 0 AND payout_rate <= 1),
    settlement_price REAL,
    outcome TEXT CHECK(outcome IN ('WIN','LOSS','PUSH')),
    profit REAL,
    metadata_json TEXT NOT NULL
);
"""


class PaperTradingError(ValueError):
    """Raised when a paper trade is invalid or violates a risk limit."""


def _now(value=None):
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise PaperTradingError("Timestamp must be timezone-aware.")
    return value.astimezone(timezone.utc)


def _positive_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PaperTradingError(f"{label} must be a finite positive number.")
    if not math.isfinite(value) or value <= 0:
        raise PaperTradingError(f"{label} must be a finite positive number.")
    return float(value)


class PaperTradingLedger:
    """SQLite paper ledger with hard daily and consecutive-loss stop limits."""

    def __init__(self, database_path, *, max_trades_per_day=20,
                 max_daily_loss=5.0, max_consecutive_losses=3,
                 fixed_stake=1.0, max_stake=1.0):
        self.database_path = str(database_path)
        if (type(max_trades_per_day) is not int or max_trades_per_day < 1
                or type(max_consecutive_losses) is not int
                or max_consecutive_losses < 1):
            raise PaperTradingError("Trade and loss limits must be positive integers.")
        self.max_daily_loss = _positive_number(max_daily_loss, "max_daily_loss")
        self.fixed_stake = _positive_number(fixed_stake, "fixed_stake")
        self.max_stake = _positive_number(max_stake, "max_stake")
        if self.fixed_stake > self.max_stake:
            raise PaperTradingError("Fixed stake cannot exceed max_stake.")
        self.max_trades_per_day = max_trades_per_day
        self.max_consecutive_losses = max_consecutive_losses
        with self._connect() as db:
            db.executescript(SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def _day_rows(self, db, now):
        day = now.date().isoformat()
        return db.execute(
            "SELECT * FROM paper_trades WHERE substr(created_at,1,10)=? ORDER BY id",
            (day,),
        ).fetchall()

    def risk_status(self, *, now=None):
        now = _now(now)
        with self._connect() as db:
            rows = self._day_rows(db, now)
        settled = [r for r in rows if r["outcome"] is not None]
        daily_profit = sum(float(r["profit"] or 0) for r in settled)
        consecutive = 0
        for row in reversed(settled):
            if row["outcome"] == "LOSS":
                consecutive += 1
            else:
                break
        reasons = []
        if len(rows) >= self.max_trades_per_day:
            reasons.append("Daily paper-trade count limit reached.")
        if daily_profit <= -self.max_daily_loss:
            reasons.append("Daily paper-loss limit reached.")
        if consecutive >= self.max_consecutive_losses:
            reasons.append("Consecutive paper-loss stop reached.")
        if any(r["outcome"] is None for r in rows):
            reasons.append("An earlier paper trade is still awaiting settlement.")
        return {
            "allowed": not reasons,
            "reasons": reasons,
            "trades_today": len(rows),
            "settled_profit_today": round(daily_profit, 8),
            "consecutive_losses": consecutive,
            "fixed_stake": self.fixed_stake,
            "max_daily_loss": self.max_daily_loss,
        }

    def record_signal(self, signal, *, signal_id, platform, instrument,
                      payout_rate, now=None):
        now = _now(now)
        if not isinstance(signal, dict):
            raise PaperTradingError("Signal must be a structured dictionary.")
        if signal.get("status") != "SIGNAL":
            raise PaperTradingError("Only a validated SIGNAL may enter paper trading.")
        if signal.get("market_type") != "binary_options_live" or signal.get("is_otc") is not False:
            raise PaperTradingError("Only explicitly confirmed live non-OTC signals are eligible.")
        if signal.get("direction") not in ("CALL", "PUT"):
            raise PaperTradingError("Signal direction must be CALL or PUT.")
        if not isinstance(signal_id, str) or not signal_id.strip():
            raise PaperTradingError("A stable non-empty signal_id is required.")
        if not isinstance(platform, str) or not platform.strip():
            raise PaperTradingError("Platform is required.")
        if not isinstance(instrument, str) or not instrument.strip():
            raise PaperTradingError("Exact instrument is required.")
        entry = _positive_number(signal.get("entry_price"), "entry_price")
        expiry = signal.get("expiry_seconds")
        if type(expiry) is not int or expiry <= 0:
            raise PaperTradingError("Approved positive integer expiry is required.")
        payout = _positive_number(payout_rate, "payout_rate")
        if payout > 1:
            raise PaperTradingError("payout_rate must be a decimal from 0 to 1.")
        if signal.get("source_evidence_approved") is not True:
            raise PaperTradingError("Signal must carry explicit approved source evidence.")
        if signal.get("strategy_approved") is not True:
            raise PaperTradingError("Signal must carry explicit strategy approval.")

        with self._connect() as db:
            existing = db.execute("SELECT id FROM paper_trades WHERE signal_id=?",
                                  (signal_id,)).fetchone()
            if existing:
                raise PaperTradingError("This signal_id has already been paper-traded.")
            status = self.risk_status(now=now)
            if not status["allowed"]:
                raise PaperTradingError("Paper trading stopped: " + " ".join(status["reasons"]))
            db.execute(
                """INSERT INTO paper_trades
                (signal_id,created_at,platform,instrument,direction,entry_price,
                 expiry_seconds,stake,payout_rate,metadata_json)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (signal_id, now.isoformat(), platform.strip(), instrument.strip(),
                 signal["direction"], entry, expiry, self.fixed_stake, payout,
                 json.dumps({"market_type":"binary_options_live","is_otc":False},
                            sort_keys=True)),
            )
            trade_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        return self.get_trade(trade_id)

    def settle_trade(self, trade_id, settlement_price, *, settled_at=None):
        settlement = _positive_number(settlement_price, "settlement_price")
        settled_at = _now(settled_at)
        with self._connect() as db:
            row = db.execute("SELECT * FROM paper_trades WHERE id=?", (trade_id,)).fetchone()
            if row is None:
                raise PaperTradingError("Paper trade not found.")
            if row["outcome"] is not None:
                raise PaperTradingError("Paper trade is already settled.")
            created = _now(row["created_at"])
            if (settled_at - created).total_seconds() < row["expiry_seconds"]:
                raise PaperTradingError("Cannot settle before the approved expiry.")
            entry = float(row["entry_price"])
            if settlement == entry:
                outcome, profit = "PUSH", 0.0
            elif (row["direction"] == "CALL" and settlement > entry) or (
                    row["direction"] == "PUT" and settlement < entry):
                outcome, profit = "WIN", float(row["stake"]) * float(row["payout_rate"])
            else:
                outcome, profit = "LOSS", -float(row["stake"])
            db.execute(
                "UPDATE paper_trades SET settled_at=?,settlement_price=?,outcome=?,profit=? WHERE id=?",
                (settled_at.isoformat(), settlement, outcome, profit, trade_id),
            )
        return self.get_trade(trade_id)

    def get_trade(self, trade_id):
        with self._connect() as db:
            row = db.execute("SELECT * FROM paper_trades WHERE id=?", (trade_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["metadata"] = json.loads(result.pop("metadata_json"))
        return result

    def performance_summary(self, *, now=None):
        now = _now(now)
        with self._connect() as db:
            rows = self._day_rows(db, now)
            all_rows = db.execute("SELECT * FROM paper_trades ORDER BY id").fetchall()
        settled = [r for r in all_rows if r["outcome"] is not None]
        wins = sum(r["outcome"] == "WIN" for r in settled)
        losses = sum(r["outcome"] == "LOSS" for r in settled)
        pushes = sum(r["outcome"] == "PUSH" for r in settled)
        profit = sum(float(r["profit"] or 0) for r in settled)
        daily_profit = sum(float(r["profit"] or 0) for r in rows if r["outcome"] is not None)
        resolved = wins + losses
        return {
            "total_trades": len(all_rows),
            "settled_trades": len(settled),
            "pending_trades": len(all_rows) - len(settled),
            "wins": wins, "losses": losses, "pushes": pushes,
            "win_rate": round(wins / resolved, 4) if resolved else None,
            "net_paper_profit": round(profit, 8),
            "settled_profit_today": round(daily_profit, 8),
            "is_real_money": False,
        }
