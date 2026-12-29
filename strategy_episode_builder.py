"""Conservative cross-clip linking for evidence-grounded strategy episodes.

This module groups per-clip hypotheses without inventing semantic consensus.
It preserves every claim and records possible contradictions for review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from strategy_understanding_contract import StrategyUnderstandingError

_STOP = {
    "strategy", "trading", "trade", "teacher", "lesson", "clip", "setup",
    "binary", "options", "live", "market", "the", "and", "for", "with",
    "from", "this", "that", "when", "then", "into", "using",
}
_NEGATIONS = {"not", "no", "never", "avoid", "without", "dont", "don't", "cannot"}
_DIRECTION = {"call", "put", "bullish", "bearish", "up", "down", "buy", "sell"}


def _tokens(value: str) -> set[str]:
    words = re.findall(r"[a-z0-9']+", value.lower())
    return {word for word in words if len(word) > 2 and word not in _STOP}


def _similarity(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    return len(a & b) / len(a | b) if a and b else 0.0


def _clip_ids(dossier: dict[str, Any]) -> set[str]:
    found = set()
    for claim in dossier.get("claims", []):
        for evidence in claim.get("evidence", []):
            clip_id = evidence.get("clip_id")
            if isinstance(clip_id, str) and clip_id:
                found.add(clip_id)
    if dossier.get("clip_id"):
        found.add(str(dossier["clip_id"]))
    return found


def _explicit_link(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_ids, right_ids = _clip_ids(left), _clip_ids(right)
    left_hints = {str(x).lower() for x in left.get("continuation_hints", [])}
    right_hints = {str(x).lower() for x in right.get("continuation_hints", [])}
    return bool(
        left_ids & right_hints
        or right_ids & left_hints
        or left.get("strategy_episode_id") and left.get("strategy_episode_id") == right.get("strategy_episode_id")
    )


def _can_link(left: dict[str, Any], right: dict[str, Any]) -> tuple[bool, str]:
    if left.get("market_type") != right.get("market_type"):
        return False, "market_scope_mismatch"
    if left.get("market_type") != "binary_options_live":
        return False, "not_live_binary_options"
    left_lesson, right_lesson = left.get("lesson_id"), right.get("lesson_id")
    if left_lesson and right_lesson and left_lesson != right_lesson:
        return False, "different_source_lessons"
    left_hash, right_hash = left.get("source_video_sha256"), right.get("source_video_sha256")
    if left_hash and right_hash and left_hash != right_hash:
        return False, "different_source_videos"
    if _explicit_link(left, right):
        return True, "teacher_or_manifest_explicit_link"
    left_id, right_id = left.get("strategy_id"), right.get("strategy_id")
    if left_id and left_id == right_id:
        return True, "same_model_strategy_id"
    left_name = str(left.get("strategy_name") or "")
    right_name = str(right.get("strategy_name") or "")
    if left_name and right_name and _similarity(left_name, right_name) >= 0.72:
        return True, "high_strategy_name_overlap_pending_review"
    return False, "insufficient_link_evidence"


def _claims_conflict(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("dimension") != b.get("dimension"):
        return False
    left, right = str(a.get("statement", "")).lower(), str(b.get("statement", "")).lower()
    if not left or not right or _similarity(left, right) < 0.25:
        return False
    left_words, right_words = set(left.split()), set(right.split())
    polarity_flip = bool((left_words & _NEGATIONS) ^ (right_words & _NEGATIONS))
    left_direction, right_direction = left_words & _DIRECTION, right_words & _DIRECTION
    opposite = {("call", "put"), ("bullish", "bearish"), ("up", "down"), ("buy", "sell")}
    direction_flip = any((x, y) in opposite or (y, x) in opposite for x in left_direction for y in right_direction)
    return polarity_flip or direction_flip


def _episode_id(lesson_id: str, clip_ids: list[str]) -> str:
    raw = lesson_id + "|" + "|".join(sorted(clip_ids))
    return "episode_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_strategy_episodes(
    dossiers: list[dict[str, Any]],
    *,
    clip_index: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Group related clip hypotheses conservatively; retain claims and conflicts."""
    if not isinstance(dossiers, list):
        raise StrategyUnderstandingError("Dossiers must be supplied as a list.")
    records = []
    for dossier in dossiers:
        if not isinstance(dossier, dict) or not isinstance(dossier.get("claims"), list):
            raise StrategyUnderstandingError("Each clip dossier must contain claims.")
        if dossier.get("market_type") != "binary_options_live":
            raise StrategyUnderstandingError("Only Live Binary Options teacher dossiers can be linked.")
        records.append(dict(dossier))

    # Manifest-level episode IDs are stronger than model-generated names.
    manifest_episode_by_clip = {}
    if clip_index:
        for item in clip_index.get("clips", []):
            manifest = item.get("manifest_data", {})
            manifest_path = item.get("manifest")
            if not manifest and manifest_path:
                try:
                    with Path(manifest_path).expanduser().open("r", encoding="utf-8") as stream:
                        manifest = json.load(stream)
                except (OSError, json.JSONDecodeError):
                    manifest = {}
            episode_id = manifest.get("strategy_episode_id")
            if episode_id:
                manifest_episode_by_clip[str(item.get("clip_id"))] = str(episode_id)
    for record in records:
        ids = _clip_ids(record)
        explicit_ids = {manifest_episode_by_clip[x] for x in ids if x in manifest_episode_by_clip}
        if record.get("strategy_episode_id"):
            explicit_ids.add(str(record["strategy_episode_id"]))
        if len(explicit_ids) == 1:
            record["_link_episode_id"] = next(iter(explicit_ids))

    groups: list[list[dict[str, Any]]] = []
    for record in records:
        placed = False
        for group in groups:
            decisions = [_can_link(record, existing) for existing in group]
            explicit_match = any(
                record.get("_link_episode_id")
                and record.get("_link_episode_id") == existing.get("_link_episode_id")
                for existing in group
            )
            same_scope = not any(reason in {"different_source_lessons", "different_source_videos", "market_scope_mismatch", "not_live_binary_options"} for _, reason in decisions)
            if (explicit_match and same_scope) or all(ok for ok, _ in decisions):
                group.append(record)
                placed = True
                break
        if not placed:
            groups.append([record])

    episodes = []
    for group in groups:
        clip_ids = sorted(set().union(*(_clip_ids(item) for item in group)))
        lesson_ids = sorted({str(item.get("lesson_id")) for item in group if item.get("lesson_id")})
        lesson_id = lesson_ids[0] if len(lesson_ids) == 1 else "mixed_or_unspecified"
        claims = []
        for dossier in sorted(group, key=lambda item: str(item.get("clip_id") or item.get("strategy_id") or "")):
            for claim in dossier["claims"]:
                claims.append({
                    **claim,
                    "claim_id": f"claim_{len(claims) + 1:04d}",
                    "source_dossier_strategy_id": dossier.get("strategy_id"),
                })
        conflicts = []
        for i, claim in enumerate(claims):
            for other in claims[i + 1:]:
                if _claims_conflict(claim, other):
                    conflicts.append({
                        "dimension": claim.get("dimension"),
                        "claim_a": claim,
                        "claim_b": other,
                        "status": "unresolved_conflict_requires_human_review",
                    })
        present = {claim.get("dimension") for claim in claims}
        expected = {
            "identity_and_purpose", "market_context_and_prerequisites",
            "market_behaviour_and_rationale", "chart_setup", "direction_and_confirmations",
            "entry_trigger_and_timing", "expiry_and_timeframe",
            "invalidation_and_failure_conditions", "no_trade_conditions",
            "exceptions_and_variations", "positive_examples", "negative_examples",
        }
        teacher_supported = {
            claim.get("dimension") for claim in claims
            if claim.get("kind") in {"teacher_stated", "human_verified"}
        }
        teacher_missing = sorted(expected - teacher_supported)
        names = [str(item.get("strategy_name")) for item in group if item.get("strategy_name")]
        source_hashes = sorted({item.get("source_video_sha256") for item in group if item.get("source_video_sha256")})
        source_clip_spans = [
            {
                "clip_id": item.get("clip_id"),
                "source_video_sha256": item.get("source_video_sha256"),
                "source_start_seconds": item.get("source_start_seconds"),
                "source_end_seconds": item.get("source_end_seconds"),
            }
            for item in sorted(group, key=lambda value: str(value.get("clip_id") or ""))
        ]
        episodes.append({
            "strategy_episode_id": _episode_id(lesson_id, clip_ids),
            "lesson_id": lesson_id,
            "source_video_sha256": source_hashes[0] if len(source_hashes) == 1 else None,
            "clip_ids": clip_ids,
            "source_clip_spans": source_clip_spans,
            "strategy_name_candidates": sorted(set(names)),
            "linked_clip_count": len(group),
            "claims": claims,
            "conflicts": conflicts,
            "dimensions_with_evidence": sorted(present),
            "dimensions_missing_evidence": sorted(expected - present),
            "teacher_supported_dimensions": sorted(teacher_supported),
            "dimensions_missing_teacher_support": teacher_missing,
            "analysis_complete": not teacher_missing,
            "link_status": "linked_pending_human_review" if len(group) > 1 else "single_clip_unlinked",
            "understanding_status": "evidence_grounded_hypothesis",
            "needs_human_review": True,
            "human_verified": False,
            "approved_for_signal_engine": False,
        })
    expected_clip_ids = sorted({str(item.get("clip_id")) for item in (clip_index or {}).get("clips", []) if item.get("clip_id")})
    analyzed_clip_ids = sorted(set().union(*(_clip_ids(item) for item in records))) if records else []
    missing_clip_ids = sorted(set(expected_clip_ids) - set(analyzed_clip_ids))
    return {
        "schema_version": 1,
        "episode_count": len(episodes),
        "expected_clip_count": len(expected_clip_ids) if expected_clip_ids else None,
        "analyzed_clip_count": len(analyzed_clip_ids),
        "missing_clip_ids": missing_clip_ids,
        "analysis_coverage_complete": bool(expected_clip_ids) and not missing_clip_ids,
        "episodes": episodes,
        "linking_policy": "conservative; all claims retained; no automatic conflict resolution",
        "approved_for_signal_engine": False,
    }


def load_dossiers(directory: Path, allowed_clip_ids: set[str] | None = None) -> list[dict[str, Any]]:
    values = []
    for path in sorted(directory.glob("*_dossier.json")):
        with path.open("r", encoding="utf-8") as stream:
            dossier = json.load(stream)
        if allowed_clip_ids is not None and str(dossier.get("clip_id")) not in allowed_clip_ids:
            continue
        values.append(dossier)
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dossier_dir", help="Directory containing *_dossier.json files")
    parser.add_argument("--output", help="Output JSON path; defaults to strategy_episodes.json in dossier_dir")
    parser.add_argument("--clip-index", help="Optional clip_index.json to honor teacher-assigned episode IDs")
    args = parser.parse_args()
    directory = Path(args.dossier_dir).expanduser().resolve()
    dossiers = load_dossiers(directory)
    clip_index = None
    if args.clip_index:
        with Path(args.clip_index).expanduser().open("r", encoding="utf-8") as stream:
            clip_index = json.load(stream)
    allowed_clip_ids = {
        str(item.get("clip_id")) for item in (clip_index or {}).get("clips", [])
        if item.get("clip_id")
    } or None
    if allowed_clip_ids is not None:
        dossiers = [item for item in dossiers if str(item.get("clip_id")) in allowed_clip_ids]
    result = build_strategy_episodes(dossiers, clip_index=clip_index)
    output = Path(args.output).expanduser().resolve() if args.output else directory / "strategy_episodes.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(output)
    print(json.dumps({"status": "success", "episode_count": result["episode_count"], "output": str(output), "approved_for_signal_engine": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
