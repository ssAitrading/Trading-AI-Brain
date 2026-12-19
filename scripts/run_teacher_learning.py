#!/usr/bin/env python3
"""Run the resumable Binary Options teacher-learning pipeline on an existing clip package."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from teacher_learning_pipeline import run_teacher_learning


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_index", help="Existing strategy_clips/clip_index.json")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument(
        "--market-type", required=True,
        choices=("binary_options_live", "forex"),
        help="Explicit source scope; Forex is quarantined from Binary Options learning.",
    )
    parser.add_argument("--analysis-model", default=None)
    parser.add_argument("--translation-model", default=None)
    args = parser.parse_args()

    index_path = Path(args.clip_index).expanduser().resolve()
    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else index_path.parent.parent / "strategy_learning"
    )
    result = run_teacher_learning(
        index_path, output_dir, market_type=args.market_type,
        analysis_model=args.analysis_model,
        translation_model=args.translation_model,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
