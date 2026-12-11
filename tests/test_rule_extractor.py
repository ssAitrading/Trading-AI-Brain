import unittest

from rule_extractor import classify_rule_candidate, extract_rule_candidates


class RuleExtractorTests(unittest.TestCase):
    def test_malformed_transcript_segments_are_skipped_without_shifting_indexes(self):
        transcript = [
            None,
            {"start": 1.0, "end": 2.0, "text": 123},
            {"start": 3.0, "end": 4.0,
             "text": "If price reaches support, wait for confirmation.",
             "related_frames": [None, "bad-frame", {"path": "frame.jpg"}]},
            "not-a-segment"
        ]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["source_segment_index"], 2)
        self.assertEqual(candidates[0]["related_frames"], [{"path": "frame.jpg"}])

    def test_classifier_rejects_non_string_input(self):
        for value in (None, 123, [], {}):
            with self.subTest(value=value):
                self.assertEqual(classify_rule_candidate(value), "reject")

    def test_conditional_urdu_english_rule_is_strong(self):
        sentence = "اگر price support پر آئے تو wait کریں۔"
        self.assertEqual(classify_rule_candidate(sentence), "strong")

    def test_action_without_explicit_condition_is_review(self):
        sentence = "Buy the breakout candle now."
        self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_conditional_price_action_observation_without_entry_action_goes_to_review(self):
        examples = [
            "If the next candle closes inside the previous wick, watch for rejection.",
            "جب سرخ کینڈل پچھلی ہائی نہ بنائے تو سیلر مضبوط ہو سکتے ہیں۔"
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_conditional_observation_is_not_auto_classified_as_strong(self):
        sentence = (
            "If the next candle closes inside the previous wick, "
            "watch for rejection."
        )
        self.assertNotEqual(classify_rule_candidate(sentence), "strong")


    def test_observation_verbs_are_not_mistaken_for_trading_actions(self):
        self.assertEqual(
            classify_rule_candidate("اگر price support پر آئے تو دیکھیں۔"),
            "reject"
        )

        review_examples = [
            "اگر price resistance توڑے تو جا سکتے ہیں۔",
            "If price reaches support, watch for rejection."
        ]

        for sentence in review_examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "review")


    def test_generic_take_a_look_is_not_a_strong_trading_instruction(self):
        sentence = "If price reaches support, take a look at the chart."
        self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_generic_urdu_chart_look_phrases_are_not_actions(self):
        examples = [
            "یہ دیکھو ریڈ کندل ہے اس کا ویک دیکھو۔",
            "یہ دیکھو کندل کیسے چھوٹی ہو رہی ہے۔",
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "reject")

    def test_urdu_candle_description_without_instruction_is_rejected(self):
        examples = [
            "اس نے ایک ہائی بنا دیا جیسے آپ کو میں نے یہاں پر سمجھا دا بھی صحیح",
            "لاشٹ کندل جو گرین تھی اس نے لو بنایا تھا ہائی بھی بنایا تھا تو بڑی سے ایک ویک ہے",
            "پھر یہ دیکھو کہ ہائی بنا دیا تو بھرے دیکھو سیلر دیرے دیرے کھتم ہو رہے تھے",
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "reject")

    def test_urdu_wick_level_instruction_remains_review(self):
        sentence = "جب بڑی ویک دکھتا تو وہاں پہلے لیول رکھنائی ہے۔"
        self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_general_lesson_conversation_is_rejected(self):
        sentence = "اب میں آپ کو ایک نئی بات سمجھاتا ہوں۔"
        self.assertEqual(classify_rule_candidate(sentence), "reject")

    def test_candidate_keeps_source_segment_and_linked_chart_frames(self):
        transcript = [{
            "start": 12.5,
            "end": 16.0,
            "text": "If price reaches support, wait for confirmation.",
            "related_frames": [{
                "path": "frames/frame_400.jpg",
                "timestamp": 13.333,
                "match_type": "within_segment",
                "offset_from_segment_midpoint_seconds": -0.917
            }]
        }]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["source_segment_index"], 0)
        self.assertEqual(candidates[0]["sentence_index"], 0)
        self.assertEqual(candidates[0]["timestamp_precision"], "source_segment")
        self.assertEqual(
            candidates[0]["occurrences"][0]["timestamp_precision"],
            "source_segment"
        )
        self.assertEqual(
            candidates[0]["related_frames"],
            transcript[0]["related_frames"]
        )
        self.assertEqual(candidates[0]["rule_text"], transcript[0]["text"])
        self.assertEqual(
            candidates[0]["occurrences"][0]["transcript_context"],
            transcript[0]["text"],
        )

    def test_duplicate_rule_preserves_each_occurrence_and_its_chart_frames(self):
        transcript = [
            {
                "start": 12.0,
                "end": 15.0,
                "text": "If price reaches support, wait for confirmation.",
                "related_frames": [{"path": "frames/first.jpg", "timestamp": 13.0}]
            },
            {
                "start": 42.0,
                "end": 46.0,
                "text": "IF price reaches support, wait for confirmation.",
                "related_frames": [{"path": "frames/second.jpg", "timestamp": 44.0}]
            }
        ]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(len(candidates[0]["occurrences"]), 2)
        self.assertEqual(
            [item["start"] for item in candidates[0]["occurrences"]],
            [12.0, 42.0]
        )
        self.assertEqual(
            [item["related_frames"][0]["path"]
             for item in candidates[0]["occurrences"]],
            ["frames/first.jpg", "frames/second.jpg"]
        )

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


    def test_splits_multiple_rules_in_one_transcript_segment(self):
        transcript = [{
            "start": 10.0,
            "end": 20.0,
            "text": "If price reaches support, wait for confirmation. "
                    "Buy the breakout candle now."
        }]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 2)
        self.assertEqual(
            [item["rule_text"] for item in candidates],
            [
                "If price reaches support, wait for confirmation.",
                "Buy the breakout candle now."
            ]
        )
        self.assertEqual(
            [item["confidence_level"] for item in candidates],
            ["strong", "review"]
        )

    def test_splits_rules_on_urdu_question_mark(self):
        transcript = [{
            "start": 5.0,
            "end": 12.0,
            "text": "اگر قیمت سپورٹ پر آئے تو انتظار کریں؟ "
                    "Buy the breakout candle now."
        }]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 2)
        self.assertEqual(
            [item["confidence_level"] for item in candidates],
            ["strong", "review"]
        )

    def test_splits_rules_on_transcript_line_breaks(self):
        transcript = [{
            "start": 5.0,
            "end": 12.0,
            "text": "If price reaches support, wait for confirmation.\n"
                    "Buy the breakout candle now."
        }]

        candidates = extract_rule_candidates(transcript)

        self.assertEqual(len(candidates), 2)
        self.assertEqual(
            [item["rule_text"] for item in candidates],
            [
                "If price reaches support, wait for confirmation.",
                "Buy the breakout candle now."
            ]
        )

    def test_additional_urdu_and_hindi_condition_phrases_are_recognized(self):
        examples = [
            "جب تک price support نہ توڑے، انتظار کریں۔",
            "جیسے ہی price resistance توڑے، buy کریں۔",
            "जब तक price support न तोड़े, इंतजार करें।",
            "जैसे ही price resistance तोड़े, buy करें।"
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "strong")

    def test_negated_trading_instructions_are_never_auto_strong(self):
        examples = [
            "If price breaks support, do not buy.",
            "اگر قیمت سپورٹ توڑے تو خریدیں مت۔",
            "अगर price support तोड़े तो buy मत करें।"
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "review")


    def test_urdu_whisper_wick_level_phrases_are_review_candidates(self):
        examples = [
            "تو جب بھی آپ کو بڑی سے ویک دیکھا ہے نا ایسی آپ کو لےول بھاپے رکھے دینے",
            "جب بڑی ویک دکھتا تو وہاں پہلے لیول رکھنائی ہے۔",
            "جب بڑی ویک دکھتا تو وہاں پہلے لیول رکھنا ہی ہے۔"
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_unconditional_candle_close_description_is_rejected(self):
        examples = [
            "کندل کے اندر کندل کلوز ہو گئی",
            "کندل دیل دیل دیل چھوٹی ہو رہے اور لاشت میں کیا ہوا کہ کندل کلوز ہو گئی",
            "یہ ریڈ کندل ہے اس کا لوور ویک اس کے اندر کلوز ہو گیا سمجھ رو",
        ]
        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "reject")

    def test_urdu_candle_comparison_and_close_observations_are_review_candidates(self):
        examples = [
            "اس کی بوڑی کو کمپریسن کرو۔",
            "یہ دیکھو ریڈ کندل آئی جس کا ویک تھا اس کے بعد اندر کندل کلوز ہو گئے۔"
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertEqual(classify_rule_candidate(sentence), "review")

    def test_new_urdu_whisper_variants_never_auto_promote_to_strong(self):
        examples = [
            "جب بڑی ویک دکھتا تو وہاں پہلے لیول رکھنائی ہے۔",
            "اس کی بوڑی کو کمپریسن کرو۔"
        ]

        for sentence in examples:
            with self.subTest(sentence=sentence):
                self.assertNotEqual(classify_rule_candidate(sentence), "strong")


if __name__ == "__main__":
    unittest.main()
