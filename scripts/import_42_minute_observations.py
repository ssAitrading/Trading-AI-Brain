"""Stage the 42-minute lesson observations as pending records after market confirmation.

This importer never verifies rules. It refuses unknown/Forex/OTC lessons and
stores every imported observation with evidence_checked=False.
"""
import argparse
import json
from pathlib import Path

import lesson_database


DEFAULT_DATA = Path(__file__).resolve().parents[1] / "data" / "42_minute_candidate_observations.jsonl"


def import_observations(lesson_id, data_path=DEFAULT_DATA):
    lesson = lesson_database.get_lesson_evidence(lesson_id)
    if lesson is None:
        raise ValueError(f"Source lesson {lesson_id} does not exist.")
    info = lesson.get("video_info") or {}
    if not (
        info.get("market_type") == "binary_options_live"
        and info.get("market_type_explicitly_confirmed") is True
    ):
        raise ValueError(
            "Import blocked: source lesson must be explicitly confirmed as live Binary Options."
        )

    imported = 0
    duplicates = 0
    for line_number, raw in enumerate(Path(data_path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        item = json.loads(raw)
        if item.get("schema_version") != 1 or item.get("review_status") != "pending":
            raise ValueError(f"Unsupported observation record on line {line_number}.")
        if item.get("verified") is not False or item.get("executable") is not False:
            raise ValueError(f"Unsafe approval flags on line {line_number}.")
        excerpt = (
            f"ASR working summary (not verbatim; audio review required): "
            f"{item['observation']}"
        )
        result = lesson_database.save_manual_strategy_observation(
            lesson_id=lesson_id,
            observation_text=(
                f"42-minute lesson candidate {item['candidate_id']}: "
                f"{item['observation']}"
            ),
            source_excerpt=excerpt,
            start=item["start"],
            end=item["end"],
            evidence_checked=False,
        )
        if result["status"] != "pending":
            raise RuntimeError(
                f"Candidate {item['candidate_id']} was not stored as pending "
                f"(status={result['status']!r}); stopping."
            )
        if result["saved"]:
            imported += 1
        else:
            duplicates += 1
    return {"imported": imported, "duplicates": duplicates, "status": "pending_only"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lesson-id", type=int, required=True)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    args = parser.parse_args()
    result = import_observations(args.lesson_id, args.data)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
