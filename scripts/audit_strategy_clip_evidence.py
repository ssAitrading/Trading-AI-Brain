#!/usr/bin/env python3
"""Audit every extracted strategy clip without calling AI services or changing evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def _read_json(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def _resolve(base: Path, value):
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (base / path).resolve()


def audit_clip_index(index_path: str | Path) -> dict:
    """Check identity, media, transcript, translation and chart evidence for all clips."""
    index_path = Path(index_path).expanduser().resolve()
    index = _read_json(index_path)
    if not isinstance(index, dict):
        raise ValueError("Clip index must contain a JSON object.")
    clips = index.get("clips")
    if not isinstance(clips, list):
        raise ValueError("Clip index must contain a clips list.")

    source_hash = index.get("source_video_sha256")
    market_type = index.get("market_type")
    declared_count = index.get("clip_count")
    seen_ids = set()
    results = []
    critical_errors = []
    total_segments = 0
    translated_segments = 0
    uncertain_segments = 0
    total_frames = 0
    clips_with_audio = 0
    clips_with_video = 0
    clips_with_manifest = 0

    for position, package in enumerate(clips, 1):
        if not isinstance(package, dict):
            critical_errors.append(f"clip entry {position} is not an object")
            continue
        clip_id = package.get("clip_id")
        if not isinstance(clip_id, str) or not clip_id.strip():
            critical_errors.append(f"clip entry {position} has no clip_id")
            clip_id = f"<missing-{position}>"
        if clip_id in seen_ids:
            critical_errors.append(f"duplicate clip_id: {clip_id}")
        seen_ids.add(clip_id)

        paths = {
            key: _resolve(index_path.parent, package.get(key))
            for key in ("video", "audio", "manifest")
        }
        file_ok = {key: bool(path and path.is_file()) for key, path in paths.items()}
        clips_with_video += int(file_ok["video"])
        clips_with_audio += int(file_ok["audio"])
        clips_with_manifest += int(file_ok["manifest"])
        for key, ok in file_ok.items():
            if not ok:
                critical_errors.append(f"{clip_id}: missing {key} file")

        manifest = {}
        if file_ok["manifest"]:
            try:
                manifest = _read_json(paths["manifest"])
            except (OSError, ValueError, json.JSONDecodeError) as error:
                critical_errors.append(f"{clip_id}: unreadable manifest ({error})")
        if not isinstance(manifest, dict):
            manifest = {}
            critical_errors.append(f"{clip_id}: manifest is not an object")

        if manifest:
            if manifest.get("clip_id") != clip_id:
                critical_errors.append(f"{clip_id}: manifest clip_id mismatch")
            if manifest.get("market_type") != "binary_options_live":
                critical_errors.append(f"{clip_id}: manifest is not Live Binary Options")
            if manifest.get("otc_allowed") is not False:
                critical_errors.append(f"{clip_id}: OTC flag is not explicitly false")
            if manifest.get("approved_for_signal_engine") is not False:
                critical_errors.append(f"{clip_id}: evidence package must remain unapproved")
            if source_hash and manifest.get("source_video_sha256") != source_hash:
                critical_errors.append(f"{clip_id}: source-video fingerprint mismatch")

        segments = manifest.get("transcript_segments", [])
        frames = manifest.get("chart_frames", [])
        if not isinstance(segments, list):
            critical_errors.append(f"{clip_id}: transcript_segments is not a list")
            segments = []
        if not isinstance(frames, list):
            critical_errors.append(f"{clip_id}: chart_frames is not a list")
            frames = []

        translated = sum(
            isinstance(item, dict)
            and isinstance(item.get("english_translation"), str)
            and bool(item["english_translation"].strip())
            for item in segments
        )
        uncertain = sum(
            isinstance(item, dict) and item.get("translation_status") == "uncertain"
            for item in segments
        )
        total_segments += len(segments)
        translated_segments += translated
        uncertain_segments += uncertain
        total_frames += len(frames)

        missing_frame_files = []
        for frame in frames:
            if not isinstance(frame, dict):
                missing_frame_files.append("<invalid frame entry>")
                continue
            frame_path = _resolve(paths["manifest"].parent, frame.get("path")) if paths["manifest"] else None
            if frame_path is None or not frame_path.is_file():
                missing_frame_files.append(str(frame.get("path", "<missing path>")))

        translation_meta = manifest.get("transcript_translation", {})
        translation_meta_ok = (
            isinstance(translation_meta, dict)
            and translation_meta.get("status") == "complete"
            and translation_meta.get("original_transcript_preserved") is True
            and translation_meta.get("target_language") == "en"
        )
        results.append({
            "clip_id": clip_id,
            "source_start_seconds": manifest.get("source_start_seconds"),
            "source_end_seconds": manifest.get("source_end_seconds"),
            "video_exists": file_ok["video"],
            "audio_exists": file_ok["audio"],
            "manifest_exists": file_ok["manifest"],
            "transcript_segment_count": len(segments),
            "translated_segment_count": translated,
            "uncertain_translation_count": uncertain,
            "translation_metadata_valid": translation_meta_ok,
            "chart_frame_count": len(frames),
            "missing_chart_frame_files": missing_frame_files,
            "approved_for_signal_engine": manifest.get("approved_for_signal_engine", False),
        })
        if missing_frame_files:
            critical_errors.append(f"{clip_id}: {len(missing_frame_files)} referenced chart frame file(s) are missing")

    unique_count = len(seen_ids)
    count_matches = type(declared_count) is int and declared_count == len(clips)
    if not count_matches:
        critical_errors.append("clip_count does not match the clips list")
    if market_type != "binary_options_live":
        critical_errors.append("clip index is not explicitly Live Binary Options")
    if index.get("otc_allowed") is not False:
        critical_errors.append("clip index OTC flag is not explicitly false")
    if not clips:
        critical_errors.append("clip index contains no clips")

    return {
        "index_path": str(index_path),
        "market_type": market_type,
        "otc_allowed": index.get("otc_allowed"),
        "declared_clip_count": declared_count,
        "actual_clip_count": len(clips),
        "unique_clip_id_count": unique_count,
        "all_clips_preserved": count_matches and unique_count == len(clips),
        "clips_with_video": clips_with_video,
        "clips_with_audio": clips_with_audio,
        "clips_with_manifest": clips_with_manifest,
        "total_transcript_segments": total_segments,
        "translated_segments": translated_segments,
        "translation_coverage_percent": round(100 * translated_segments / total_segments, 2) if total_segments else None,
        "uncertain_translation_segments": uncertain_segments,
        "total_chart_frames": total_frames,
        "critical_error_count": len(critical_errors),
        "critical_errors": critical_errors,
        "clips": results,
        "approved_for_signal_engine": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_index", help="Path to strategy_clips/clip_index.json")
    parser.add_argument("--output", help="Optional path to save the JSON audit report")
    args = parser.parse_args()
    report = audit_clip_index(args.clip_index)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        output_path = Path(args.output).expanduser()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = output_path.with_suffix(output_path.suffix + ".tmp")
        temporary.write_text(rendered + "\\n", encoding="utf-8")
        temporary.replace(output_path)
    print(rendered)
    return 0 if report["critical_error_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
