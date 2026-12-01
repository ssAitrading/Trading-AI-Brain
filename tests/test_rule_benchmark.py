import unittest

from scripts.evaluate_rule_benchmark import evaluate_records, validate_record


class RuleBenchmarkTests(unittest.TestCase):
    def test_precision_recall_exclude_ambiguous_but_report_strong_risks(self):
        records = [
            {
                "source": "teacher-video-1",
                "start": 10.0,
                "end": 12.0,
                "text": "If price reaches support, wait for confirmation.",
                "label": "rule_candidate"
            },
            {
                "source": "teacher-video-1",
                "start": 13.0,
                "end": 15.0,
                "text": "If price reaches support, take a look at the chart.",
                "label": "context_only"
            },
            {
                "source": "teacher-video-1",
                "start": 16.0,
                "end": 18.0,
                "text": "The market is moving sideways today.",
                "label": "not_rule"
            },
            {
                "source": "teacher-video-1",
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

    def test_invalid_label_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "label must be one of"):
            validate_record(
                {"source": "video", "text": "some text", "label": "maybe"},
                4
            )

    def test_end_timestamp_cannot_precede_start(self):
        with self.assertRaisesRegex(ValueError, "end must not precede start"):
            validate_record(
                {
                    "source": "video", "text": "some text",
                    "label": "not_rule", "start": 5, "end": 4
                },
                2
            )


if __name__ == "__main__":
    unittest.main()
