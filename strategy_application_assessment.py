"""Case-level held-out assessment for strategy application.

Expected answers must be prepared independently by a human reviewer. This
module scores model predictions against that answer key; it never creates
labels, claims profitability, or enables signals.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from strategy_understanding_contract import (
    ASSESSMENT_AXES,
    StrategyUnderstandingError,
    evaluate_learning_assessment,
)

_REQUIRED_EXPECTED = {
    "setup_recognition", "entry_timing", "direction",
    "invalidation", "no_trade", "evidence_grounded_reasoning",
}


def _normal(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value).strip().casefold())


def _source_spans(episode: dict[str, Any]) -> list[tuple[str, float, float]]:
    digest = str(episode.get("source_video_sha256", "")).casefold()
    spans = []
    for claim in episode.get("claims", []):
        for item in claim.get("evidence", []):
            try:
                start, end = float(item["source_start_seconds"]), float(item["source_end_seconds"])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if digest and math.isfinite(start) and math.isfinite(end) and 0 <= start < end:
                spans.append((digest, start, end))
    for item in episode.get("source_clip_spans", []):
        try:
            start = float(item["source_start_seconds"])
            end = float(item["source_end_seconds"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        clip_digest = item.get("source_video_sha256")
        if (
            isinstance(clip_digest, str)
            and math.isfinite(start) and math.isfinite(end)
            and 0 <= start < end
        ):
            spans.append((clip_digest.casefold(), start, end))
    return spans


def validate_held_out_cases(episode: dict[str, Any], cases: list[dict[str, Any]]) -> None:
    if episode.get("market_type") != "binary_options_live":
        raise StrategyUnderstandingError("Assessment episode must remain in Live Binary Options scope.")
    if episode.get("approved_for_signal_engine") is not False:
        raise StrategyUnderstandingError("Episode must remain unapproved during assessment.")
    if episode.get("understanding_status") != "episode_synthesis_hypothesis":
        raise StrategyUnderstandingError("Assessment requires a validated episode-level strategy synthesis.")
    episode_hash = episode.get("source_video_sha256")
    if not isinstance(episode_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", episode_hash):
        raise StrategyUnderstandingError("Episode must retain a SHA-256 source fingerprint and timestamped evidence.")

    clip_ids = episode.get("clip_ids")
    clip_spans = episode.get("source_clip_spans")
    if (
        not isinstance(clip_ids, list) or not clip_ids
        or not isinstance(clip_spans, list) or not clip_spans
    ):
        raise StrategyUnderstandingError(
            "Episode must retain complete source clip boundaries before held-out assessment."
        )
    if (
        any(not isinstance(value, str) or not value.strip() for value in clip_ids)
        or len(set(clip_ids)) != len(clip_ids)
    ):
        raise StrategyUnderstandingError("Episode clip IDs must be non-empty and unique.")
    expected_clip_ids = set(clip_ids)
    observed_clip_ids = set()
    for item in clip_spans:
        if not isinstance(item, dict):
            raise StrategyUnderstandingError("Episode source clip boundaries must be objects.")
        clip_id = item.get("clip_id")
        digest = item.get("source_video_sha256")
        raw_start = item.get("source_start_seconds")
        raw_end = item.get("source_end_seconds")
        if isinstance(raw_start, bool) or isinstance(raw_end, bool):
            raise StrategyUnderstandingError("Episode source clip boundaries have invalid timestamps.")
        try:
            start = float(raw_start)
            end = float(raw_end)
        except (TypeError, ValueError, OverflowError):
            raise StrategyUnderstandingError("Episode source clip boundaries have invalid timestamps.")
        if (
            not isinstance(clip_id, str) or not clip_id
            or clip_id in observed_clip_ids
            or not isinstance(digest, str) or digest.casefold() != episode_hash.casefold()
            or not math.isfinite(start) or not math.isfinite(end)
            or start < 0 or end <= start
        ):
            raise StrategyUnderstandingError("Episode source clip boundaries are incomplete or invalid.")
        observed_clip_ids.add(clip_id)
    if observed_clip_ids != expected_clip_ids:
        raise StrategyUnderstandingError(
            "Episode source clip boundaries must cover every episode clip exactly once."
        )

    source_spans = _source_spans(episode)
    if not source_spans:
        raise StrategyUnderstandingError("Episode must retain timestamped source evidence.")
    episode_claim_ids = {
        str(claim.get("claim_id"))
        for claim in episode.get("claims", [])
        if isinstance(claim.get("claim_id"), str) and claim.get("claim_id")
    }
    if not episode_claim_ids:
        raise StrategyUnderstandingError("Episode claims need stable claim IDs for evidence citations.")
    seen = set()
    held_out_spans: list[tuple[str, float, float, str]] = []
    seen_chart_refs = set()
    for case in cases:
        if not isinstance(case, dict):
            raise StrategyUnderstandingError("Every held-out case must be an object.")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise StrategyUnderstandingError("Held-out case IDs must be non-empty and unique.")
        seen.add(case_id)
        if case.get("split") != "held_out":
            raise StrategyUnderstandingError(f"Case {case_id} is not marked held_out.")
        if case.get("answer_key_reviewed") is not True:
            raise StrategyUnderstandingError(f"Case {case_id} answer key has not been marked human-reviewed.")
        if case.get("market_type") != "binary_options_live":
            raise StrategyUnderstandingError(f"Case {case_id} is outside Live Binary Options scope.")
        if not isinstance(case.get("chart_evidence"), list) or not case["chart_evidence"]:
            raise StrategyUnderstandingError(f"Case {case_id} has no chart evidence references.")
        for chart_ref in case["chart_evidence"]:
            if not isinstance(chart_ref, str) or not chart_ref.strip():
                raise StrategyUnderstandingError(f"Case {case_id} has an invalid chart evidence reference.")
            normalized_ref = chart_ref.strip().replace("\\", "/")
            if normalized_ref in seen_chart_refs:
                raise StrategyUnderstandingError(
                    f"Case {case_id} reuses chart evidence already assigned to another held-out case."
                )
            seen_chart_refs.add(normalized_ref)
        expected = case.get("expected")
        if not isinstance(expected, dict) or set(expected) != _REQUIRED_EXPECTED:
            raise StrategyUnderstandingError(f"Case {case_id} must have human labels for all six axes.")
        digest = case.get("source_video_sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise StrategyUnderstandingError(f"Case {case_id} is missing a valid SHA-256 source video fingerprint.")
        raw_start, raw_end = case.get("source_start_seconds"), case.get("source_end_seconds")
        if isinstance(raw_start, bool) or isinstance(raw_end, bool):
            raise StrategyUnderstandingError(f"Case {case_id} has invalid source timestamps.")
        try:
            start, end = float(raw_start), float(raw_end)
        except (TypeError, ValueError, OverflowError):
            raise StrategyUnderstandingError(f"Case {case_id} has invalid source timestamps.")
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
            raise StrategyUnderstandingError(f"Case {case_id} has invalid source timestamps.")
        digest = digest.casefold()
        if any(digest == old_digest.casefold() and start < old_end and end > old_start
               for old_digest, old_start, old_end in source_spans):
            raise StrategyUnderstandingError(
                f"Case {case_id} overlaps a complete teaching clip or claim interval used to build the dossier."
            )
        if any(
            digest == old_digest.casefold() and start < old_end and end > old_start
            for old_digest, old_start, old_end, _ in held_out_spans
        ):
            raise StrategyUnderstandingError(
                f"Case {case_id} overlaps another held-out case from the same source video."
            )
        held_out_spans.append((digest, start, end, case_id))
        allowed = case.get("allowed_evidence_refs")
        if not isinstance(allowed, list) or not allowed or not set(map(str, allowed)).issubset(episode_claim_ids):
            raise StrategyUnderstandingError(f"Case {case_id} cites evidence outside the episode dossier.")
        if not isinstance(expected["evidence_grounded_reasoning"], list) or not expected["evidence_grounded_reasoning"]:
            raise StrategyUnderstandingError(f"Case {case_id} needs human-labelled evidence references.")
        if not set(map(str, expected["evidence_grounded_reasoning"])).issubset(set(map(str, allowed))):
            raise StrategyUnderstandingError(f"Case {case_id} expected evidence refs are not allowed.")
        for axis in _REQUIRED_EXPECTED:
            if expected[axis] is None or expected[axis] == "":
                raise StrategyUnderstandingError(f"Case {case_id} is missing the human answer for {axis}.")


def _score_reasoning(case: dict[str, Any], prediction: dict[str, Any]) -> bool:
    rationale = prediction.get("rationale")
    refs = prediction.get("evidence_refs")
    required = case["expected"]["evidence_grounded_reasoning"]
    allowed = case.get("allowed_evidence_refs", [])
    if not isinstance(rationale, str) or len(rationale.strip()) < 20:
        return False
    # The model rationale can only be reviewed after this prediction exists.
    # Keep the human decision on the prediction record, never on the input case.
    if prediction.get("rationale_reviewed") is not True or prediction.get("rationale_accepted") is not True:
        return False
    if not isinstance(refs, list) or not refs or not isinstance(required, list) or not required:
        return False
    if not isinstance(allowed, list):
        return False
    normalized_refs = {str(x) for x in refs}
    return set(map(str, required)).issubset(normalized_refs) and normalized_refs.issubset(set(map(str, allowed)))


def score_held_out_cases(
    episode: dict[str, Any],
    cases: list[dict[str, Any]],
    predictions: list[dict[str, Any]],
    *,
    minimum_examples_per_axis: int = 3,
    minimum_accuracy: float = 0.8,
    minimum_abstention_accuracy: float = 0.9,
) -> dict[str, Any]:
    """Score human-labelled held-out chart cases against model predictions."""
    if not isinstance(cases, list) or not isinstance(predictions, list):
        raise StrategyUnderstandingError("Cases and predictions must be lists.")
    validate_held_out_cases(episode, cases)
    prediction_map = {}
    for prediction in predictions:
        if not isinstance(prediction, dict):
            raise StrategyUnderstandingError("Every prediction must be an object.")
        case_id = prediction.get("case_id")
        if not isinstance(case_id, str) or case_id in prediction_map:
            raise StrategyUnderstandingError("Prediction case IDs must be unique strings.")
        prediction_map[case_id] = prediction
    case_ids = {case["case_id"] for case in cases}
    if set(prediction_map) != case_ids:
        raise StrategyUnderstandingError("Predictions must match the held-out case IDs exactly.")

    axis_counts = {axis: {"correct": 0, "held_out_examples": 0} for axis in ASSESSMENT_AXES}
    case_results = []
    for case in cases:
        prediction = prediction_map[case["case_id"]]
        expected = case["expected"]
        predicted = prediction.get("answers", {})
        if not isinstance(predicted, dict):
            predicted = {}
        outcomes = {}
        for axis in ASSESSMENT_AXES:
            axis_counts[axis]["held_out_examples"] += 1
            if axis == "evidence_grounded_reasoning":
                correct = _score_reasoning(case, prediction)
            else:
                expected_value = expected[axis]
                predicted_value = predicted.get(axis)
                if isinstance(expected_value, bool):
                    correct = isinstance(predicted_value, bool) and predicted_value is expected_value
                else:
                    correct = isinstance(predicted_value, str) and _normal(predicted_value) == _normal(expected_value)
            outcomes[axis] = bool(correct)
            if correct:
                axis_counts[axis]["correct"] += 1
        case_results.append({"case_id": case["case_id"], "axis_results": outcomes})

    axes = {}
    for axis, counts in axis_counts.items():
        count = counts["held_out_examples"]
        axes[axis] = {
            "held_out_examples": count,
            "accuracy": counts["correct"] / count if count else 0.0,
            "correct": counts["correct"],
        }
    gate = evaluate_learning_assessment({
        "uses_held_out_examples": True,
        "examples_used_for_dossier": False,
        "strategy_coverage": episode.get("coverage"),
        "axes": axes,
    }, minimum_examples_per_axis, minimum_accuracy, minimum_abstention_accuracy)
    payload = {
        "strategy_episode_id": episode.get("strategy_episode_id"),
        "case_count": len(cases),
        "case_results": case_results,
        "axes": axes,
        "learning_gate": gate,
        "human_answer_key_required": True,
        "answer_key_source": "externally_reviewed_case_labels",
        "approved_for_signal_engine": False,
        "profitability_claim": False,
    }
    payload["assessment_sha256"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode_json")
    parser.add_argument("cases_json")
    parser.add_argument("predictions_json")
    parser.add_argument("--output", default="strategy_application_assessment.json")
    args = parser.parse_args()
    def read(path):
        with Path(path).expanduser().open("r", encoding="utf-8") as stream:
            return json.load(stream)
    episode_data = read(args.episode_json)
    if "episodes" in episode_data:
        if len(episode_data["episodes"]) != 1:
            parser.error("Select one episode JSON containing exactly one episode.")
        episode_data = episode_data["episodes"][0]
    result = score_held_out_cases(episode_data, read(args.cases_json), read(args.predictions_json))
    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(output)
    print(json.dumps({
        "status": "success",
        "case_count": result["case_count"],
        "learning_gate_passed": result["learning_gate"]["passed"],
        "learning_status": result["learning_gate"]["learning_status"],
        "approved_for_signal_engine": False,
        "output": str(output.resolve()),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
