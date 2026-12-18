"""Deterministic, read-only preparation of approved Live Binary Options learner data.

This module does not train models, approve rules, or generate trading signals.
"""
import copy
import math


SCHEMA_VERSION = 1
ALLOWED_RELATIONS = {
    "prerequisite", "confirmation", "continuation",
    "invalidation", "alternative", "contradicts",
}


class LearningContextError(ValueError):
    """Raised when the approved learner context fails closed validation."""


def _positive_id(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _comparison_text_key(value):
    """Normalize whitespace/case for exact wording comparison only."""
    if not isinstance(value, str):
        return None
    normalized = " ".join(value.split()).casefold()
    return normalized or None


def _finite_nonnegative_number(value):
    """Validate numeric evidence without allowing huge integers to crash checks."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except (OverflowError, TypeError, ValueError):
        return False


def _has_valid_source_span(evidence):
    if not isinstance(evidence, dict):
        return False
    start = evidence.get("start")
    end = evidence.get("end")
    return (
        _finite_nonnegative_number(start)
        and _finite_nonnegative_number(end)
        and start < end
    )


def _validate_knowledge(record):
    if not isinstance(record, dict) or record.get("status") != "approved":
        return False
    strategy = record.get("strategy")
    if not isinstance(strategy, dict):
        return False
    if not (
        strategy.get("human_verified") is True
        and strategy.get("needs_human_review") is False
        and strategy.get("market_type") == "binary_options_live"
        and strategy.get("eligible_for_strategy_learning") is True
        and record.get("source_market_type") == "binary_options_live"
        and record.get("source_market_confirmed") is True
        and _positive_id(record.get("id"))
        and _positive_id(strategy.get("source_lesson_id"))
        and strategy.get("source_lesson_id") == record.get("source_lesson_id")
    ):
        return False
    # The database API exposes transcript review status separately from
    # structured manual evidence. Preserve that evidence route explicitly.
    transcript_reviewed = (
        record.get("transcription_review_status") == "reviewed_against_audio"
    )
    evidence = strategy.get("source_evidence")
    manual_reviewed = (
        isinstance(evidence, dict)
        and evidence.get("evidence_type") == "manually_reviewed_lesson_observation"
        and evidence.get("evidence_checked") is True
        and isinstance(evidence.get("source_excerpt"), str)
        and bool(evidence["source_excerpt"].strip())
    )
    # Approval alone is not enough for a traceable learner record: every
    # included pattern must point to a finite, positive-duration source span.
    return _has_valid_source_span(evidence) and (transcript_reviewed or manual_reviewed)


def build_learning_dataset(context):
    """Build a deterministic snapshot from the dedicated approved-context API.

    Invalid records are excluded. Invalid context envelopes raise
    LearningContextError so callers cannot accidentally train on bad input.
    """
    if not isinstance(context, dict):
        raise LearningContextError("context must be a dictionary")
    if (
        type(context.get("schema_version")) is not int
        or context.get("schema_version") != SCHEMA_VERSION
        or context.get("market_type") != "binary_options_live"
        or context.get("learning_enabled") is not False
        or not isinstance(context.get("knowledge"), list)
        or not isinstance(context.get("relationships"), list)
    ):
        raise LearningContextError("unsupported or unsafe learning context")

    included = []
    included_ids = set()
    excluded = []
    for record in context["knowledge"]:
        if not _validate_knowledge(record):
            record_id = record.get("id") if isinstance(record, dict) else None
            strategy = record.get("strategy") if isinstance(record, dict) else None
            evidence = strategy.get("source_evidence") if isinstance(strategy, dict) else None
            reason = (
                "missing_or_invalid_source_span"
                if not _has_valid_source_span(evidence)
                else "failed_approval_or_evidence_validation"
            )
            excluded.append({"record_id": record_id, "reason": reason})
            continue
        strategy = record["strategy"]
        concepts = strategy.get("concepts")
        if not isinstance(concepts, list) or any(
            not isinstance(item, str) or not item.strip() for item in concepts
        ):
            excluded.append({"record_id": record["id"], "reason": "invalid_concepts"})
            continue
        if record["id"] in included_ids:
            excluded.append({"record_id": record["id"], "reason": "duplicate_record_id"})
            continue
        included_ids.add(record["id"])
        # Keep the original text and all explicit/unknown structure unchanged.
        included.append({
            "record_id": record["id"],
            "source_lesson_id": strategy["source_lesson_id"],
            "source_rule_text": strategy.get("source_rule_text"),
            "condition": strategy.get("condition"),
            "action": strategy.get("action"),
            "confirmation": strategy.get("confirmation"),
            "invalidation": strategy.get("invalidation"),
            "parse_status": strategy.get("parse_status"),
            "concepts": sorted(set(concepts)),
            "timeframes": copy.deepcopy(strategy.get("timeframes", [])),
            "source_evidence": copy.deepcopy(strategy.get("source_evidence") or {}),
            "transcription_review_status": record.get("transcription_review_status"),
        })

    included.sort(key=lambda item: item["record_id"])
    concept_groups = {}
    for item in included:
        for concept in item["concepts"]:
            concept_groups.setdefault(concept, []).append(item["record_id"])
    concept_groups = {
        key: sorted(value) for key, value in sorted(concept_groups.items())
    }

    # Exact normalized wording is a review aid, not proof that two rules
    # describe the same market setup. Preserve every source record unchanged.
    wording_matches = {}
    for item in included:
        wording_key = _comparison_text_key(item.get("source_rule_text"))
        if wording_key:
            wording_matches.setdefault(wording_key, []).append(item["record_id"])
    repeated_wording_groups = [
        {"record_ids": sorted(record_ids)}
        for record_ids in wording_matches.values()
        if len(record_ids) > 1
    ]
    repeated_wording_groups.sort(key=lambda group: group["record_ids"])

    relationships = []
    conflicts = []
    relationship_ids = set()
    for relation in context["relationships"]:

        if not isinstance(relation, dict):
            continue
        source_id = relation.get("source_strategy_id")
        target_id = relation.get("target_strategy_id")
        evidence = relation.get("evidence")
        valid_timing = _has_valid_source_span(evidence)
        if not (
            _positive_id(relation.get("id"))
            and relation.get("id") not in relationship_ids
            and _positive_id(source_id) and _positive_id(target_id)
            and source_id != target_id
            and source_id in included_ids and target_id in included_ids
            and relation.get("relation_type") in ALLOWED_RELATIONS
            and isinstance(relation.get("relationship_text"), str)
            and relation["relationship_text"].strip()
            and _positive_id(relation.get("source_lesson_id"))
            and relation.get("source_market_type") == "binary_options_live"
            and relation.get("source_market_confirmed") is True
            and isinstance(evidence, dict)
            and evidence.get("evidence_checked") is True
            and isinstance(evidence.get("transcript_excerpt"), str)
            and evidence["transcript_excerpt"].strip()
            and valid_timing
        ):
            continue
        normalized = {
            "relationship_id": relation.get("id"),
            "source_strategy_id": source_id,
            "target_strategy_id": target_id,
            "relation_type": relation["relation_type"],
            "relationship_text": relation["relationship_text"],
            "source_lesson_id": relation["source_lesson_id"],
            "evidence": dict(evidence),
        }
        relationship_ids.add(relation["id"])
        relationships.append(normalized)
        if normalized["relation_type"] == "contradicts":
            conflicts.append(normalized)

    relationships.sort(key=lambda item: (
        item["source_strategy_id"], item["target_strategy_id"],
        item["relation_type"], item.get("relationship_id") or 0,
    ))
    conflicts.sort(key=lambda item: (
        item["source_strategy_id"], item["target_strategy_id"],
        item.get("relationship_id") or 0,
    ))
    return {
        "schema_version": 1,
        "market_type": "binary_options_live",
        "records": included,
        "concept_groups": concept_groups,
        "repeated_wording_groups": repeated_wording_groups,
        "relationships": relationships,
        "conflicts_for_human_review": conflicts,
        "excluded": sorted(excluded, key=lambda item: (
            str(item.get("record_id")), item["reason"]
        )),
        "training_enabled": False,
        "signals_enabled": False,
    }


def build_approved_learning_dataset():
    """Fetch through the dedicated DB boundary, then build a read-only snapshot."""
    from lesson_database import get_approved_learning_context
    return build_learning_dataset(get_approved_learning_context())
