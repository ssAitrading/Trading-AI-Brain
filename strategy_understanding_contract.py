"""Evidence-grounded strategy dossier and learning-acceptance contracts.

This module validates provenance and assessment gates. It does not perform model
inference and deliberately cannot turn extracted notes into an approved strategy.
"""
from __future__ import annotations

import math
from typing import Any

DOSSIER_DIMENSIONS = {
    "identity_and_purpose",
    "market_context_and_prerequisites",
    "market_behaviour_and_rationale",
    "chart_setup",
    "direction_and_confirmations",
    "entry_trigger_and_timing",
    "expiry_and_timeframe",
    "invalidation_and_failure_conditions",
    "no_trade_conditions",
    "exceptions_and_variations",
    "positive_examples",
    "negative_examples",
    "unresolved_questions",
}
CLAIM_KINDS = {"teacher_stated", "visual_observation", "model_hypothesis", "human_verified"}
ASSESSMENT_AXES = {
    "setup_recognition",
    "entry_timing",
    "direction",
    "invalidation",
    "no_trade",
    "evidence_grounded_reasoning",
}

LEARNING_COVERAGE_DIMENSIONS = {
    "identity_and_purpose",
    "market_context_and_prerequisites",
    "market_behaviour_and_rationale",
    "chart_setup",
    "direction_and_confirmations",
    "entry_trigger_and_timing",
    "expiry_and_timeframe",
    "invalidation_and_failure_conditions",
    "no_trade_conditions",
    "exceptions_and_variations",
    "positive_examples",
    "negative_examples",
}


class StrategyUnderstandingError(ValueError):
    """Raised when strategy evidence or learning acceptance is unsafe."""


def validate_strategy_dossier(dossier: dict[str, Any]) -> dict[str, Any]:
    """Validate claim provenance; return a non-approval validation summary."""
    if not isinstance(dossier, dict):
        raise StrategyUnderstandingError("Strategy dossier must be an object.")
    strategy_id = dossier.get("strategy_id")
    if not isinstance(strategy_id, str) or not strategy_id.strip():
        raise StrategyUnderstandingError("strategy_id is required.")
    if dossier.get("market_type") not in {"binary_options_live", "forex"}:
        raise StrategyUnderstandingError("Source market must be Live Binary Options or Live Forex; OTC is disabled.")
    if dossier.get("market_type") == "forex" and dossier.get("signal_scope") == "binary_options_live":
        raise StrategyUnderstandingError("A Forex teacher lesson cannot be silently relabelled as Binary Options evidence.")

    claims = dossier.get("claims")
    if not isinstance(claims, list) or not claims:
        raise StrategyUnderstandingError("At least one evidence-backed claim is required.")
    validated = 0
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            raise StrategyUnderstandingError(f"Claim {index} must be an object.")
        if claim.get("dimension") not in DOSSIER_DIMENSIONS:
            raise StrategyUnderstandingError(f"Claim {index} has an unsupported strategy dimension.")
        if claim.get("kind") not in CLAIM_KINDS:
            raise StrategyUnderstandingError(f"Claim {index} must identify its provenance kind.")
        statement = claim.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise StrategyUnderstandingError(f"Claim {index} has no statement.")
        evidence = claim.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            raise StrategyUnderstandingError(f"Claim {index} has no clip evidence.")
        for item in evidence:
            if not isinstance(item, dict):
                raise StrategyUnderstandingError(f"Claim {index} evidence must be an object.")
            clip_id = item.get("clip_id")
            start = item.get("source_start_seconds")
            end = item.get("source_end_seconds")
            if not isinstance(clip_id, str) or not clip_id.strip():
                raise StrategyUnderstandingError(f"Claim {index} evidence is missing clip_id.")
            if isinstance(start, bool) or isinstance(end, bool):
                raise StrategyUnderstandingError(f"Claim {index} evidence timestamps are invalid.")
            try:
                start, end = float(start), float(end)
            except (TypeError, ValueError, OverflowError):
                raise StrategyUnderstandingError(f"Claim {index} evidence timestamps are invalid.")
            if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
                raise StrategyUnderstandingError(f"Claim {index} evidence timestamps are invalid.")
        validated += 1

    # Schema/provenance validity is deliberately distinct from strategy completeness.
    # Only teacher-stated or human-verified claims can establish a taught rule;
    # visual observations and model hypotheses remain supporting evidence only.
    teacher_supported = {
        claim["dimension"] for claim in claims
        if claim.get("kind") in {"teacher_stated", "human_verified"}
    }
    missing_teacher_dimensions = sorted(LEARNING_COVERAGE_DIMENSIONS - teacher_supported)
    return {
        "valid": True,
        "strategy_id": strategy_id,
        "validated_claim_count": validated,
        "teacher_supported_dimensions": sorted(teacher_supported),
        "missing_teacher_supported_dimensions": missing_teacher_dimensions,
        "analysis_complete": not missing_teacher_dimensions,
        "understanding_status": "evidence_grounded_hypothesis",
        "approved_for_signal_engine": False,
    }


def evaluate_learning_assessment(
    results: dict[str, Any],
    minimum_examples_per_axis: int = 3,
    minimum_accuracy: float = 0.8,
    minimum_abstention_accuracy: float = 0.9,
) -> dict[str, Any]:
    """Apply a held-out test gate; does not evaluate profitability."""
    if not isinstance(results, dict):
        raise StrategyUnderstandingError("Assessment results must be an object.")
    axes = results.get("axes")
    if not isinstance(axes, dict):
        raise StrategyUnderstandingError("Assessment must report all scored axes.")
    failures = []
    summary = {}
    for axis in sorted(ASSESSMENT_AXES):
        record = axes.get(axis)
        if not isinstance(record, dict):
            failures.append(f"missing:{axis}")
            continue
        count = record.get("held_out_examples")
        accuracy = record.get("accuracy")
        if isinstance(count, bool) or not isinstance(count, int) or count < minimum_examples_per_axis:
            failures.append(f"insufficient_examples:{axis}")
            continue
        if isinstance(accuracy, bool):
            failures.append(f"invalid_accuracy:{axis}")
            continue
        try:
            accuracy = float(accuracy)
        except (TypeError, ValueError, OverflowError):
            failures.append(f"invalid_accuracy:{axis}")
            continue
        if not math.isfinite(accuracy) or not 0 <= accuracy <= 1:
            failures.append(f"invalid_accuracy:{axis}")
            continue
        threshold = minimum_abstention_accuracy if axis == "no_trade" else minimum_accuracy
        summary[axis] = {"held_out_examples": count, "accuracy": accuracy, "required": threshold}
        if accuracy < threshold:
            failures.append(f"below_threshold:{axis}")

    has_unseen = results.get("uses_held_out_examples") is True
    if not has_unseen:
        failures.append("not_held_out")
    if results.get("examples_used_for_dossier") is True:
        failures.append("assessment_examples_leaked_into_dossier")

    coverage = results.get("strategy_coverage")
    if not isinstance(coverage, dict) or set(coverage) != LEARNING_COVERAGE_DIMENSIONS:
        failures.append("incomplete_strategy_coverage_report")
    else:
        for dimension in sorted(LEARNING_COVERAGE_DIMENSIONS):
            record = coverage.get(dimension)
            status = record.get("status") if isinstance(record, dict) else None
            if status != "supported":
                failures.append(f"incomplete_strategy_coverage:{dimension}:{status or 'missing'}")
                continue
            claim_ids = record.get("claim_ids") if isinstance(record, dict) else None
            if (
                not isinstance(claim_ids, list) or not claim_ids
                or any(not isinstance(claim_id, str) or not claim_id.strip() for claim_id in claim_ids)
                or len(set(claim_ids)) != len(claim_ids)
            ):
                failures.append(f"incomplete_strategy_coverage:{dimension}:unsupported_evidence")

    passed = not failures and len(summary) == len(ASSESSMENT_AXES)
    return {
        "passed": passed,
        "failures": failures,
        "axis_results": summary,
        "learning_status": "application_assessed" if passed else "not_yet_learned",
        "approved_for_signal_engine": False,
        "profitability_claim": False,
    }
