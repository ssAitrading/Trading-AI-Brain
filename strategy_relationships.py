"""Evidence-backed relationship candidates between structured trading rules.

Relationships are created only from explicit supplied evidence. This module
never infers that two rules are related merely because they share keywords.
"""

import math


RELATIONSHIP_TYPES = frozenset({
    "prerequisite",
    "confirmation",
    "continuation",
    "invalidation",
    "alternative",
    "contradicts",
})


def _positive_id(value, field_name):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value


def _finite_nonnegative_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except (OverflowError, TypeError, ValueError):
        return False


def build_relationship_candidate(
    source_strategy_id,
    target_strategy_id,
    relation_type,
    relationship_text,
    source_lesson_id,
    evidence,
    human_verified=False,
):
    """Build a pending relationship; approval must use the database review API."""
    source_strategy_id = _positive_id(source_strategy_id, "source_strategy_id")
    target_strategy_id = _positive_id(target_strategy_id, "target_strategy_id")
    source_lesson_id = _positive_id(source_lesson_id, "source_lesson_id")

    if source_strategy_id == target_strategy_id:
        raise ValueError("a rule cannot have a relationship with itself")
    if not isinstance(relation_type, str):
        raise ValueError("relation_type must be a supported string")
    relation_type = relation_type.strip().casefold()
    if relation_type not in RELATIONSHIP_TYPES:
        raise ValueError("unsupported relationship type")
    if not isinstance(relationship_text, str) or not relationship_text.strip():
        raise ValueError("relationship_text must be non-empty")
    if not isinstance(evidence, dict) or not evidence:
        raise ValueError("evidence must be a non-empty dictionary")
    if "start" not in evidence or "end" not in evidence:
        raise ValueError("evidence must include start and end timestamps")
    if not isinstance(human_verified, bool):
        raise TypeError("human_verified must be a boolean")
    if human_verified:
        raise ValueError(
            "relationships must be approved through approve_strategy_relationship"
        )

    # Reject non-finite numeric timestamps if supplied.
    for key in ("start", "end"):
        if key in evidence:
            value = evidence[key]
            if not _finite_nonnegative_number(value):
                raise ValueError(f"evidence {key} must be a finite non-negative number")
    if evidence["start"] >= evidence["end"]:
        raise ValueError("evidence start cannot be after end")

    return {
        "source_strategy_id": source_strategy_id,
        "target_strategy_id": target_strategy_id,
        "relation_type": relation_type,
        "relationship_text": relationship_text.strip(),
        "source_lesson_id": source_lesson_id,
        "evidence": dict(evidence),
        "status": "pending",
        "human_verified": False,
    }
