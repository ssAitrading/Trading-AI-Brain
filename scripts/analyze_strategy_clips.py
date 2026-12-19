#!/usr/bin/env python3
"""Analyze timestamped clips and assemble cross-clip strategy episode hypotheses."""
import argparse
import json
from pathlib import Path

from gemini_strategy_teacher import analyze_clip_index
from strategy_episode_builder import build_strategy_episodes, load_dossiers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_index")
    parser.add_argument("--output-dir")
    parser.add_argument("--model", default=None)
    args = parser.parse_args()
    index_path = Path(args.clip_index).expanduser().resolve()
    output = Path(args.output_dir).expanduser().resolve() if args.output_dir else index_path.parent / "strategy_dossiers"
    summary = analyze_clip_index(index_path, output, model=args.model)
    with index_path.open("r", encoding="utf-8") as stream:
        clip_index = json.load(stream)
    allowed_clip_ids = {
        str(item.get("clip_id")) for item in clip_index.get("clips", [])
        if item.get("clip_id")
    }
    episodes = build_strategy_episodes(
        load_dossiers(output, allowed_clip_ids), clip_index=clip_index,
    )
    episode_path = output / "strategy_episodes.json"
    temp = episode_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(episodes, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(episode_path)
    summary["episode_build"] = {
        "episode_count": episodes["episode_count"],
        "analyzed_clip_count": episodes["analyzed_clip_count"],
        "expected_clip_count": episodes["expected_clip_count"],
        "missing_clip_ids": episodes["missing_clip_ids"],
        "analysis_coverage_complete": episodes["analysis_coverage_complete"],
        "output": str(episode_path),
        "approved_for_signal_engine": False,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
