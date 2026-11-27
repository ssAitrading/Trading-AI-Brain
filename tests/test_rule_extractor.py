import unittest

from rule_extractor import classify_rule_candidate, extract_rule_candidates


class RuleExtractorTests(unittest.TestCase):
    def test_conditional_urdu_english_rule_is_strong(self):
        sentence = "اگر price support پر آئے تو wait کریں۔"
        self.assertEqual(classify_rule_candidate(sentence), "strong")

    def test_action_without_explicit_condition_is_review(self):
        sentence = "Buy the breakout candle now."
        self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_general_lesson_conversation_is_rejected(self):
        sentence = "اب میں آپ کو ایک نئی بات سمجھاتا ہوں۔"
        self.assertEqual(classify_rule_candidate(sentence), "reject")

    def test_candidates_keep_source_timestamps_and_remove_duplicates(self):
        transcript = [
            {
                "start": 12.5,
                "end": 16.0,
                "text": "If price reaches support, wait for confirmation. "
                        "If price reaches support, wait for confirmation."
            }
        ]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["start"], 12.5)
        self.assertEqual(candidates[0]["end"], 16.0)
        self.assertEqual(candidates[0]["confidence_level"], "strong")


if __name__ == "__main__":
    unittest.main()
