"""Integrity checks for the small human-labelled teacher reference set.

These tests validate annotation structure only; they do not measure ASR accuracy
or certify that the examples form a balanced benchmark.
"""
import json
import math
import unittest
from pathlib import Path


BENCHMARK_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "teacher_rule_benchmark.jsonl"
)
SOURCE_AUDIO_DURATION_SECONDS = 303.5
ALLOWED_LABELS = {"rule_candidate", "non_rule", "unclear"}
ASR_REQUIRED_FIELDS = {"annotation_type", "source_audio_sha256", "clip_sha256", "source_start_seconds", "source_end_seconds", "reference_raw_roman", "reference_urdu_script", "hypothesis_raw", "asr_model", "faster_whisper_version", "language", "beam_size", "wer", "cer"}


class TeacherRuleBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with BENCHMARK_PATH.open("r", encoding="utf-8") as handle:
            cls.lines = [
                (line_number, line.strip())
                for line_number, line in enumerate(handle, start=1)
                if line.strip()
            ]
        cls.records = [
            (line_number, json.loads(line))
            for line_number, line in cls.lines
        ]

    def test_reference_file_contains_examples(self):
        self.assertGreaterEqual(len(self.records), 1)

    def test_each_line_is_a_valid_json_object(self):
        for line_number, record in self.records:
            with self.subTest(line=line_number):
                self.assertIsInstance(record, dict)

    def test_each_annotation_has_required_fields_and_valid_label(self):
        required = {
            "source", "start", "end", "rule_summary", "label",
            "annotation_type", "verbatim_transcript_reference",
            "topic", "reason", "visual_review_required",
        }
        for line_number, record in self.records:
            if record.get("annotation_type") == "asr_paired_sample":
                continue
            with self.subTest(line=line_number):
                self.assertTrue(required.issubset(record))
                for field in ("source", "rule_summary", "topic", "reason", "annotation_type"):
                    self.assertIsInstance(record[field], str)
                    self.assertTrue(record[field].strip())
                self.assertIn(record["label"], ALLOWED_LABELS)
                self.assertIs(record["visual_review_required"], True)
                self.assertEqual(record["annotation_type"], "semantic_rule_summary")
                self.assertIs(record["verbatim_transcript_reference"], False)

    def test_timestamps_are_finite_positive_spans_within_source_audio(self):
        for line_number, record in self.records:
            if record.get("annotation_type") == "asr_paired_sample":
                continue
            start, end = record.get("start"), record.get("end")
            with self.subTest(line=line_number):
                self.assertIsInstance(start, (int, float))
                self.assertNotIsInstance(start, bool)
                self.assertIsInstance(end, (int, float))
                self.assertNotIsInstance(end, bool)
                self.assertTrue(math.isfinite(start))
                self.assertTrue(math.isfinite(end))
                self.assertGreaterEqual(start, 0)
                self.assertGreater(end, start)
                self.assertLessEqual(end, SOURCE_AUDIO_DURATION_SECONDS)

    def test_asr_pairs_have_required_metadata_and_valid_scores(self):
        pairs = [record for _, record in self.records if record.get("annotation_type") == "asr_paired_sample"]
        self.assertGreaterEqual(len(pairs), 1)
        for record in pairs:
            with self.subTest(clip=record.get("clip_file")):
                self.assertTrue(ASR_REQUIRED_FIELDS.issubset(record))
                self.assertLess(record["source_start_seconds"], record["source_end_seconds"])
                self.assertAlmostEqual(record["source_end_seconds"] - record["source_start_seconds"], record["clip_duration_seconds"], places=2)
                self.assertEqual(record["language"], "ur")
                self.assertGreaterEqual(record["wer"], 0.0)
                self.assertGreaterEqual(record["cer"], 0.0)
                self.assertTrue(record["reference_raw_roman"].strip())
                self.assertTrue(record["hypothesis_raw"].strip())

    def test_reference_examples_have_distinct_source_spans(self):
        spans = [
            (record["source"], record["start"], record["end"])
            for _, record in self.records
            if record.get("annotation_type") == "semantic_rule_summary"
        ]
        self.assertEqual(len(spans), len(set(spans)))


if __name__ == "__main__":
    unittest.main()
