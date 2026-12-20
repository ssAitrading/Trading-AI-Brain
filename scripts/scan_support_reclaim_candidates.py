#!/usr/bin/env python3
"""Discover independent failed-support-breakdown/reclaim CALL candidates.

Input: one-minute Forex OHLC CSV (Dukascopy-node compatible).
This is a research candidate scanner, NOT an automatic strategy approval tool.
Every candidate needs chart review because support zones are approximated from
prior confirmed swing lows. Results are underlying-FX proxies, not Quotex quotes.
"""
from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class Bar:
    ts: int
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Candidate:
    symbol: str
    signal_time_utc: str
    support: float
    zone_tolerance: float
    breakdown_time_utc: str
    reclaim_time_utc: str
    confirmation_time_utc: str
    entry_time_utc: str | None
    entry_proxy: float | None
    expiry_time_utc: str | None
    expiry_close_proxy: float | None
    outcome_proxy: str
    chart_review_required: bool = True
    quotex_price_verified: bool = False
    payout_known: bool = False


def _timestamp(value: str) -> int:
    value = value.strip()
    try:
        number = float(value)
        # Dukascopy-node timestamps are Unix milliseconds.
        return int(number / 1000) if number > 10_000_000_000 else int(number)
    except ValueError:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())


def load_bars(path: str | Path) -> list[Bar]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("CSV has no header")
        fields = {name.lower().strip(): name for name in reader.fieldnames}
        required = {"timestamp", "open", "high", "low", "close"}
        missing = required - fields.keys()
        if missing:
            raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
        bars = []
        for row in reader:
            bar = Bar(
                _timestamp(row[fields["timestamp"]]),
                float(row[fields["open"]]),
                float(row[fields["high"]]),
                float(row[fields["low"]]),
                float(row[fields["close"]]),
            )
            if not all(v == v and abs(v) != float("inf") for v in
                       (bar.open, bar.high, bar.low, bar.close)):
                raise ValueError("Non-finite OHLC value")
            if bar.low > min(bar.open, bar.close) or bar.high < max(bar.open, bar.close) or bar.low > bar.high:
                raise ValueError(f"Invalid OHLC candle at timestamp {bar.ts}")
            bars.append(bar)
    bars.sort(key=lambda b: b.ts)
    if len({b.ts for b in bars}) != len(bars):
        raise ValueError("Duplicate timestamps in CSV")
    return bars


def _is_pivot_low(bars: list[Bar], index: int, left: int, right: int) -> bool:
    low = bars[index].low
    return all(low <= bars[j].low for j in range(index-left, index)) and all(
        low < bars[j].low for j in range(index+1, index+right+1)
    )


def scan_candidates(
    bars: list[Bar], symbol: str, lookback: int = 60,
    left: int = 2, right: int = 2, zone_bps: float = 2.0,
) -> list[Candidate]:
    """Find 3-candle breakdown -> reclaim -> seller-close-inside sequences.

    The support pivot must be fully confirmed before the breakdown candle.
    Entry proxy is next minute's open; one-minute expiry proxy is the following
    minute's close. Gaps/non-consecutive bars are excluded, never filled.
    """
    if lookback < left + right + 4 or zone_bps <= 0:
        raise ValueError("Invalid lookback or zone tolerance")
    found: list[Candidate] = []
    for i in range(max(lookback, left + right + 1), len(bars) - 3):
        # Require four consecutive one-minute bars from breakdown through expiry.
        seq = bars[i:i+4]
        if any(seq[k+1].ts - seq[k].ts != 60 for k in range(3)):
            continue
        start = max(left, i - lookback)
        pivots = [p for p in range(start + left, i - right - 1)
                  if _is_pivot_low(bars, p, left, right)]
        if not pivots:
            continue
        pivot = pivots[-1]
        support = bars[pivot].low
        tol = abs(support) * zone_bps / 10_000.0
        breakdown, reclaim, confirm, entry = seq
        # Sellers break support; buyer candle reclaims through same zone;
        # following seller candle closes back inside the marked support zone.
        if not (breakdown.close < support - tol and breakdown.open > breakdown.close):
            continue
        if not (reclaim.close > support + tol and reclaim.close > reclaim.open):
            continue
        if not (confirm.close < confirm.open and support - tol <= confirm.close <= support + tol):
            continue
        # Entry at next candle open; 1-minute expiry at next candle close.
        outcome = "UNKNOWN"
        expiry_close = None
        if len(bars) > i + 3:
            expiry_close = entry.close
            outcome = "WIN_PROXY" if expiry_close > entry.open else (
                "LOSS_PROXY" if expiry_close < entry.open else "TIE_PROXY"
            )
        found.append(Candidate(
            symbol=symbol.upper(),
            signal_time_utc=datetime.fromtimestamp(confirm.ts, timezone.utc).isoformat(),
            support=support,
            zone_tolerance=tol,
            breakdown_time_utc=datetime.fromtimestamp(breakdown.ts, timezone.utc).isoformat(),
            reclaim_time_utc=datetime.fromtimestamp(reclaim.ts, timezone.utc).isoformat(),
            confirmation_time_utc=datetime.fromtimestamp(confirm.ts, timezone.utc).isoformat(),
            entry_time_utc=datetime.fromtimestamp(entry.ts, timezone.utc).isoformat(),
            entry_proxy=entry.open,
            expiry_time_utc=datetime.fromtimestamp(entry.ts + 60, timezone.utc).isoformat(),
            expiry_close_proxy=expiry_close,
            outcome_proxy=outcome,
        ))
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", help="One-minute OHLC CSV file")
    parser.add_argument("--symbol", required=True, help="Forex pair, e.g. EURUSD")
    parser.add_argument("--output", default="support_reclaim_candidates.json")
    parser.add_argument("--lookback", type=int, default=60)
    parser.add_argument("--zone-bps", type=float, default=2.0,
                        help="Support-zone half-width in basis points (research parameter)")
    args = parser.parse_args()
    bars = load_bars(args.csv)
    candidates = scan_candidates(bars, args.symbol, args.lookback, zone_bps=args.zone_bps)
    report = {
        "source_file": str(Path(args.csv).name),
        "source": "independent_forex_ohlc_proxy_not_quotex",
        "symbol": args.symbol.upper(),
        "timeframe": "1m",
        "otc_included": False,
        "bars_loaded": len(bars),
        "candidate_count": len(candidates),
        "candidates": [asdict(c) for c in candidates],
        "limitations": [
            "Support is approximated using a confirmed historical swing low; teacher-drawn zones may differ.",
            "Every candidate requires independent chart review before it counts as a held-out example.",
            "Entry/expiry outcomes use minute OHLC proxies, not Quotex ticks or settlement prices.",
            "No payout data is included; win rate is not profitability or expectancy.",
            "This scan cannot approve the strategy or enable live signals.",
        ],
    }
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Bars: {len(bars)} | candidates: {len(candidates)} | output: {args.output}")
    print("Research-only: chart review required; Quotex verification and payout data absent.")


if __name__ == "__main__":
    main()
