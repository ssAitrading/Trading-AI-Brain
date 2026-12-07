"""Evaluate the keyword rule classifier against a human-labeled JSONL benchmark.

Expected labels: rule_candidate, context_only, ambiguous, not_rule.
Ambiguous rows are excluded from binary precision/recall, but Strong matches
are counted separately so uncertain examples cannot silently disappear.
"""
import argparse
import json
import math
from pathlib import Path

from rule_extractor import classify_rule_candidate


LABELS = {"rule_candidate", "context_only", "ambiguous", "not_rule"}
NEGATIVE_LABELS = {"context_only", "not_rule"}


def validate_record(record, line_number):
    if not isinstance(record, dict):
        raise ValueError(f"Line {line_number}: each JSONL row must be an object.")

    annotation_type = record.get("annotation_type")
    if annotation_type is not None and annotation_type != "verbatim_transcript_sample":
        raise ValueError(
            f"Line {line_number}: annotation_type '{annotation_type}' is not "
            "verbatim transcript text and cannot be scored by the text classifier."
        )
    if record.get("verbatim_transcript_reference") is False:
        raise ValueError(
            f"Line {line_number}: semantic summaries are not valid classifier "
            "inputs; provide the verbatim transcript excerpt instead."
        )

    for field in ("source", "text", "label"):
        if not isinstance(record.get(field), str) or not record[field].strip():
            raise ValueError(f"Line {line_number}: '{field}' must be a non-empty string.")

    if record["label"] not in LABELS:
        raise ValueError(
            f"Line {line_number}: label must be one of {sorted(LABELS)}."
        )

    for field in ("start", "end"):
        value = record.get(field)
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError(f"Line {line_number}: '{field}' must be a non-negative number.")

    if record.get("start") is not None and record.get("end") is not None:
        if record["end"] < record["start"]:
            raise ValueError(f"Line {line_number}: end must not precede start.")

    return record


def load_benchmark(path):
    records = []
    skipped_non_text_rows = 0
    with Path(path).open("r", encoding="utf-8") as benchmark_file:
        for line_number, raw_line in enumerate(benchmark_file, start=1):
            if not raw_line.strip():
                continue
            try:
                record = json.loads(raw_line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Line {line_number}: invalid JSON: {error.msg}") from error

            if isinstance(record, dict) and (
                record.get("annotation_type") in {
                    "semantic_rule_summary", "asr_paired_sample"
                }
                or record.get("verbatim_transcript_reference") is False
            ):
                skipped_non_text_rows += 1
                continue

            records.append(validate_record(record, line_number))

    if not records:
        detail = (
            f" Found {skipped_non_text_rows} non-verbatim annotation/diagnostic rows."
            if skipped_non_text_rows else ""
        )
        raise ValueError(
            "Benchmark contains no verbatim transcript examples. "
            "Add reviewed rows with source, text (exact spoken excerpt), and label; "
            "semantic summaries and ASR diagnostic metadata cannot measure the "
            "keyword classifier." + detail
        )
    return records


def evaluate_records(records):
    counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    excluded_ambiguous = 0
    strong_on_ambiguous = 0
    strong_on_negative = 0
    predictions = []

    for index, raw_record in enumerate(records, start=1):
        record = validate_record(raw_record, index)
        prediction = classify_rule_candidate(record["text"])
        predicted_candidate = prediction != "reject"
        label = record["label"]

        if label == "ambiguous":
            excluded_ambiguous += 1
            if prediction == "strong":
                strong_on_ambiguous += 1
        elif label == "rule_candidate":
            counts["tp" if predicted_candidate else "fn"] += 1
        else:
            counts["fp" if predicted_candidate else "tn"] += 1
            if prediction == "strong":
                strong_on_negative += 1

        predictions.append({
            "source": record["source"],
            "start": record.get("start"),
            "end": record.get("end"),
            "text": record["text"],
            "human_label": label,
            "prediction": prediction
        })

    precision_denominator = counts["tp"] + counts["fp"]
    recall_denominator = counts["tp"] + counts["fn"]
    precision = counts["tp"] / precision_denominator if precision_denominator else None
    recall = counts["tp"] / recall_denominator if recall_denominator else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else None
    )

    return {
        "examples": len(predictions),
        "scored_examples": sum(counts.values()),
        "ambiguous_examples_excluded": excluded_ambiguous,
        "confusion": counts,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "strong_on_negative_examples": strong_on_negative,
        "strong_on_ambiguous_examples": strong_on_ambiguous,
        "predictions": predictions
    }


def main():
    parser = argparse.ArgumentParser(
        description="Measure rule-extractor precision/recall on reviewed teacher excerpts."
    )
    parser.add_argument(
        "benchmark",
        nargs="?",
        default="data/teacher_rule_benchmark.jsonl",
        help="Path to the human-labeled JSONL benchmark."
    )
    args = parser.parse_args()

    try:
        report = evaluate_records(load_benchmark(args.benchmark))
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
