import json
import tempfile
import unittest

from scripts.evaluate_rule_benchmark import (
    evaluate_records, load_benchmark, validate_record
)


class RuleBenchmarkTests(unittest.TestCase):
    def test_precision_recall_exclude_ambiguous_but_report_strong_risks(self):
        records = [
            {
                "source": "teacher-video-1",
                "annotation_type": "verbatim_transcript_sample",
                "verbatim_transcript_reference": True,
                "start": 10.0,
                "end": 12.0,
                "text": "If price reaches support, wait for confirmation.",
                "label": "rule_candidate"
            },
            {
                "source": "teacher-video-1",
                "annotation_type": "verbatim_transcript_sample",
                "verbatim_transcript_reference": True,
                "start": 13.0,
                "end": 15.0,
                "text": "If price reaches support, take a look at the chart.",
                "label": "context_only"
            },
            {
                "source": "teacher-video-1",
                "annotation_type": "verbatim_transcript_sample",
                "verbatim_transcript_reference": True,
                "start": 16.0,
                "end": 18.0,
                "text": "The market is moving sideways today.",
                "label": "not_rule"
            },
            {
                "source": "teacher-video-1",
                "annotation_type": "verbatim_transcript_sample",
                "verbatim_transcript_reference": True,
                "start": 19.0,
                "end": 21.0,
                "text": "If price reaches resistance, wait for confirmation.",
                "label": "ambiguous"
            }
        ]

        report = evaluate_records(records)

        self.assertEqual(report["confusion"], {
            "tp": 1, "fp": 1, "tn": 1, "fn": 0
        })
        self.assertEqual(report["ambiguous_examples_excluded"], 1)
        self.assertEqual(report["strong_on_ambiguous_examples"], 1)
        self.assertEqual(report["strong_on_negative_examples"], 0)
        self.assertEqual(report["precision"], 0.5)
        self.assertEqual(report["recall"], 1.0)

    def test_semantic_summary_cannot_be_scored_as_verbatim_transcript(self):
        record = {
            "source": "teacher-video",
            "label": "rule_candidate",
            "rule_summary": "بڑی وِک پر لیول نشان زد کرنا۔",
            "annotation_type": "semantic_rule_summary",
            "verbatim_transcript_reference": False,
        }
        with self.assertRaisesRegex(ValueError, "must explicitly be"):
            validate_record(record, 1)

    def test_untyped_text_and_unverified_reference_are_rejected(self):
        base = {
            "source": "teacher-video",
            "text": "If price reaches support, wait for confirmation.",
            "label": "rule_candidate",
        }
        with self.assertRaisesRegex(ValueError, "must explicitly be"):
            validate_record(base, 1)

        unverified = {
            **base,
            "annotation_type": "verbatim_transcript_sample",
            "verbatim_transcript_reference": False,
        }
        with self.assertRaisesRegex(ValueError, "must be true"):
            validate_record(unverified, 2)

    def test_benchmark_with_only_summaries_and_diagnostics_fails_clearly(self):
        rows = [
            {
                "source": "teacher-video",
                "label": "rule_candidate",
                "rule_summary": "Teacher's rule summary",
                "annotation_type": "semantic_rule_summary",
                "verbatim_transcript_reference": False,
            },
            {
                "annotation_type": "asr_paired_sample",
                "reference_urdu_script": "اصل بولے گئے الفاظ",
                "wer": 0.4,
            },
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".jsonl"
        ) as benchmark:
            for row in rows:
                benchmark.write(json.dumps(row, ensure_ascii=False) + "\n")
            benchmark.flush()
            with self.assertRaisesRegex(
                ValueError, "contains no verbatim transcript examples"
            ):
                load_benchmark(benchmark.name)

    def test_explicit_verbatim_transcript_sample_is_accepted(self):
        record = {
            "source": "teacher-video",
            "text": "If price reaches support, wait for confirmation.",
            "label": "rule_candidate",
            "annotation_type": "verbatim_transcript_sample",
            "verbatim_transcript_reference": True,
        }
        self.assertEqual(validate_record(record, 1), record)

    def test_invalid_label_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "label must be one of"):
            validate_record(
                {"source": "video", "text": "some text", "label": "maybe",
                 "annotation_type": "verbatim_transcript_sample",
                 "verbatim_transcript_reference": True},
                4
            )

    def test_end_timestamp_cannot_precede_start(self):
        with self.assertRaisesRegex(ValueError, "end must not precede start"):
            validate_record(
                {
                    "source": "video", "text": "some text",
                    "label": "not_rule", "start": 5, "end": 4,
                    "annotation_type": "verbatim_transcript_sample",
                    "verbatim_transcript_reference": True
                },
                2
            )


if __name__ == "__main__":
    unittest.main()
