import unittest

from evidence_alignment import summarize_evidence_alignment


class EvidenceAlignmentDiagnosticsTests(unittest.TestCase):
    def test_counts_exact_fallback_and_unmatched_segments(self):
        result = summarize_evidence_alignment([
            {"related_frames": [
                {"match_type": "within_segment"},
                {"match_type": "nearest_fallback", "offset_from_segment_midpoint_seconds": -2.5},
            ]},
            {"related_frames": []},
            {"related_frames": [
                {"match_type": "nearest_fallback", "offset_from_segment_midpoint_seconds": 4.0}
            ]},
        ])
        self.assertEqual(result["segments_total"], 3)
        self.assertEqual(result["segments_with_frames"], 2)
        self.assertEqual(result["within_segment"], 1)
        self.assertEqual(result["nearest_fallback"], 2)
        self.assertEqual(result["segments_without_frames"], 1)
        self.assertEqual(result["fallback_max_abs_offset_seconds"], 4.0)
        self.assertEqual(result["fallback_mean_abs_offset_seconds"], 3.25)
        self.assertIn("does not prove", result["interpretation"])

    def test_empty_and_invalid_input_are_safe(self):
        result = summarize_evidence_alignment(None)
        self.assertEqual(result["segments_total"], 0)
        self.assertEqual(result["segments_without_frames"], 0)
        self.assertIsNone(result["fallback_max_abs_offset_seconds"])
        self.assertIsNone(result["fallback_mean_abs_offset_seconds"])


if __name__ == "__main__":
    unittest.main()
