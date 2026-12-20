#!/usr/bin/env python3
"""Render independent OHLC candidate windows for human chart review."""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle


def read_bars(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.DictReader(f)
        out = []
        for row in rows:
            stamp = int(float(row["timestamp"]))
            if stamp > 10_000_000_000:
                stamp //= 1000
            out.append({
                "ts": stamp,
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
            })
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("csv")
    p.add_argument("report")
    p.add_argument("--output-dir", required=True)
    p.add_argument("--max-charts", type=int, default=100)
    args = p.parse_args()

    bars = read_bars(args.csv)
    by_ts = {b["ts"]: i for i, b in enumerate(bars)}
    report = json.loads(Path(args.report).read_text())
    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    rendered = []

    for number, candidate in enumerate(report["candidates"][:args.max_charts], 1):
        confirm_ts = int(datetime.fromisoformat(candidate["confirmation_time_utc"]).timestamp())
        if confirm_ts not in by_ts:
            continue
        center = by_ts[confirm_ts]
        start, end = max(0, center - 24), min(len(bars), center + 7)
        window = bars[start:end]
        fig, ax = plt.subplots(figsize=(13, 6))
        for x, bar in enumerate(window):
            ax.vlines(x, bar["low"], bar["high"], linewidth=1)
            bottom = min(bar["open"], bar["close"])
            height = max(abs(bar["close"] - bar["open"]), 1e-8)
            ax.add_patch(Rectangle((x - 0.32, bottom), 0.64, height, facecolor=("black" if bar["close"] < bar["open"] else "white"), edgecolor="black", linewidth=1.2))
        support = float(candidate["support"])
        tol = float(candidate["zone_tolerance"])
        ax.axhspan(support - tol, support + tol, alpha=0.15)
        ax.axhline(support, linestyle="--", linewidth=1)
        # Relative indices: breakdown, reclaim, confirmation and entry.
        for key, label in (
            ("breakdown_time_utc", "Breakdown"),
            ("reclaim_time_utc", "Reclaim"),
            ("confirmation_time_utc", "Confirmation"),
            ("entry_time_utc", "Entry proxy"),
        ):
            stamp = int(datetime.fromisoformat(candidate[key]).timestamp())
            if stamp in by_ts:
                x = by_ts[stamp] - start
                if 0 <= x < len(window):
                    ax.axvline(x, linestyle=":", linewidth=1, label=label)
        ax.set_title(
            f'{report["symbol"]} | candidate {number} | {candidate["signal_time_utc"]}\n'
            f'Forex OHLC proxy only: {candidate["outcome_proxy"]}; not Quotex settlement'
        )
        ax.set_ylabel("Price")
        ax.set_xlabel("Consecutive one-minute candles; UTC")
        ax.set_xticks(range(0, len(window), 3))
        ax.set_xticklabels([
            datetime.fromtimestamp(window[x]["ts"], timezone.utc).strftime("%m-%d %H:%M")
            for x in range(0, len(window), 3)
        ], rotation=35, ha="right")
        ax.legend(loc="best")
        fig.tight_layout()
        name = f'{report["symbol"].lower()}_{number:04d}_{confirm_ts}.png'
        fig.savefig(outdir / name, dpi=120)
        plt.close(fig)
        rendered.append(name)

    (outdir / "INDEX.json").write_text(json.dumps({
        "symbol": report["symbol"],
        "candidate_count": report["candidate_count"],
        "charts_rendered": len(rendered),
        "chart_files": rendered,
        "warning": "These are underlying-Forex OHLC candidate charts, not Quotex platform charts."
    }, indent=2))
    print(f'{report["symbol"]}: rendered {len(rendered)} of {report["candidate_count"]} candidates')


if __name__ == "__main__":
    main()
