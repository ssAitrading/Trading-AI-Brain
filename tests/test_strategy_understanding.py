import unittest

from strategy_understanding import (
    build_strategy_record,
    detect_explicit_timeframes,
    detect_strategy_concepts,
    extract_explicit_rule_structure,
)


class StrategyUnderstandingTests(unittest.TestCase):
    def test_detects_explicit_strategy_concepts(self):
        text = (
            "After breakout and retest at support, watch wick rejection "
            "and momentum during the uptrend."
        )
        self.assertEqual(
            detect_strategy_concepts(text),
            [
                "breakout_retest",
                "breakout",
                "retest",
                "price_rejection",
                "support_resistance",
                "wick_body_behavior",
                "momentum",
                "trend_context",
            ],
        )

    def test_breakout_and_retest_tag_requires_both_terms(self):
        self.assertNotIn(
            "breakout_retest",
            detect_strategy_concepts("Wait for the breakout candle.")
        )
        self.assertNotIn(
            "breakout_retest",
            detect_strategy_concepts("Wait for a retest at the zone.")
        )
        self.assertIn(
            "breakout_retest",
            detect_strategy_concepts("Wait for breakout, then retest.")
        )
        self.assertNotIn(
            "breakout_retest",
            detect_strategy_concepts("A breakout may happen. Later, wait for a retest.")
        )
        self.assertNotIn(
            "breakout_retest",
            detect_strategy_concepts("Breakout is important; retest is separate.")
        )

    def test_detects_reversal_continuation_and_buyer_seller_pressure(self):
        concepts = detect_strategy_concepts(
            "A reversal may follow when buyers lose momentum and sellers gain strength; "
            "continuation may begin after confirmation."
        )
        self.assertIn("reversal_context", concepts)
        self.assertIn("continuation_context", concepts)
        self.assertIn("buyer_seller_pressure", concepts)
        self.assertIn("momentum", concepts)

    def test_detects_error_candle_and_gap_filling_terms(self):
        concepts = detect_strategy_concepts(
            "An error candle may appear before gap filling."
        )
        self.assertIn("error_candle", concepts)
        self.assertIn("gap_filling", concepts)

    def test_detects_urdu_gap_direction(self):
        self.assertIn(
            "gap_up_down",
            detect_strategy_concepts("گیپ ڈاؤن کے بعد price حرکت کرے۔")
        )

    def test_detects_gap_direction_and_multiple_timeframe_context(self):
        concepts = detect_strategy_concepts(
            "Use 15m analysis and 1m entry after a gap up."
        )
        self.assertIn("gap_up_down", concepts)
        self.assertIn("multi_timeframe_context", concepts)

    def test_detects_urdu_strategy_terms(self):
        concepts = detect_strategy_concepts(
            "اگر price سپورٹ پر آئے اور کینڈل کلوز ہو تو وک دیکھیں۔"
        )
        self.assertIn("support_resistance", concepts)
        self.assertIn("candle_close", concepts)
        self.assertIn("wick_body_behavior", concepts)

    def test_detects_hindi_caption_terms_from_teacher_lesson(self):
        text = "डाउनट्रेंड में सेलर्स आए। गैप अप के बाद ब्रेकआउट और रिटेस्ट हुआ। बड़ी वीक सपोर्ट पर थी और कैंडल क्लोज हुई। गैप फिलिंग भी हुई।"
        concepts = detect_strategy_concepts(text)
        for concept in (
            "trend_context",
            "buyer_seller_pressure",
            "gap_up_down",
            "breakout_retest",
            "breakout",
            "retest",
            "wick_body_behavior",
            "support_resistance",
            "candle_close",
            "gap_filling",
        ):
            with self.subTest(concept=concept):
                self.assertIn(concept, concepts)

    def test_detects_advanced_hindi_lesson_terms(self):
        text = (
            "रिट्रेसमेंट कैंडल आई। बड़ी वीक को लेवल मानो। "
            "कैंडल के अंदर कैंडल क्लोज हुई। मारुबोजू कैंडल के बाद "
            "बायर्स का फ्लो दिखा।"
        )
        concepts = detect_strategy_concepts(text)
        for concept in (
            "retracement_context",
            "large_wick_level",
            "inside_candle",
            "marubozu_candle",
            "market_flow",
        ):
            with self.subTest(concept=concept):
                self.assertIn(concept, concepts)

    def test_level_zone_tag_requires_trading_context(self):
        self.assertNotIn("level_zone", detect_strategy_concepts("The construction zone is closed."))
        self.assertNotIn("level_zone", detect_strategy_concepts("یہ عام زون ہے۔"))
        self.assertIn("level_zone", detect_strategy_concepts("Price reached the support zone."))
        self.assertIn("level_zone", detect_strategy_concepts("قیمت سپورٹ زون تک آئی۔"))
        self.assertIn("level_zone", detect_strategy_concepts("कीमत सपोर्ट ज़ोन तक आई।"))

    def test_detects_teacher_lesson_level_wick_and_opening_point_terms(self):
        text = (
            "یہ لیول میں نے بنایا۔ ریڈ کنڈل کی وک بڑی ہے۔ "
            "گرین کنڈل کا اوپننگ پونٹ لیا۔ دونوں کو کمپریزن کرو۔"
        )
        concepts = detect_strategy_concepts(text)
        for concept in (
            "level_zone",
            "candle_opening_point",
            "wick_comparison",
            "wick_body_behavior",
        ):
            with self.subTest(concept=concept):
                self.assertIn(concept, concepts)

    def test_detects_teacher_lesson_low_and_retracement_terms(self):
        concepts = detect_strategy_concepts(
            "ریٹرسمن کندل نے لو بنایا تھا، پھر مارکیٹ ریورسل پوائنٹ ڈھونڈے گی۔"
        )
        self.assertIn("retracement_context", concepts)
        self.assertIn("low_high_structure", concepts)
        self.assertIn("reversal_context", concepts)

    def test_avoids_common_urdu_false_positive_for_low(self):
        self.assertNotIn("low_high_structure", detect_strategy_concepts("یہ چیز آپ کو لو دے رہا ہوں۔"))
        self.assertIn("low_high_structure", detect_strategy_concepts("مارکیٹ نے نیا لو بنایا۔"))
        self.assertNotIn("low_high_structure", detect_strategy_concepts("Take it low and move on."))
        self.assertIn("low_high_structure", detect_strategy_concepts("Price made a new low."))

    def test_avoids_urdu_substring_false_positive_for_wick(self):
        self.assertNotIn("wick_body_behavior", detect_strategy_concepts("وکالت کا لفظ یہاں آیا۔"))
        self.assertIn("wick_body_behavior", detect_strategy_concepts("ریڈ کینڈل کی وک بڑی ہے۔"))

    def test_requires_candle_context_for_bare_opening_word(self):
        self.assertNotIn("candle_opening_point", detect_strategy_concepts("اوپننگ ہوئی تو مارکیٹ اوپر گئی۔"))
        self.assertIn("candle_opening_point", detect_strategy_concepts("ریڈ کندل کی اوپننگ اوپر سے ہوئی۔"))

    def test_does_not_infer_entry_or_exit_from_visual_concepts(self):
        concepts = detect_strategy_concepts(
            "ریڈ کنڈل کی وک بڑی ہے اور گرین کنڈل کا اوپننگ پونٹ لیا۔"
        )
        structure = extract_explicit_rule_structure(
            "ریڈ کنڈل کی وک بڑی ہے اور گرین کنڈل کا اوپننگ پونٹ لیا۔"
        )
        self.assertIn("wick_comparison", concepts)
        self.assertIn("candle_opening_point", concepts)
        self.assertIsNone(structure["condition"])
        self.assertIsNone(structure["action"])
        self.assertEqual(structure["parse_status"], "unparsed")

    def test_detects_urdu_candle_closing_inside_previous_wick_range(self):
        concepts = detect_strategy_concepts(
            "ریڈ کینڈل کی وِک بننے کے بعد اگلی کینڈل کا واپس اس کی رینج کے اندر بند ہونا۔"
        )
        self.assertIn("wick_body_behavior", concepts)
        self.assertIn("candle_close", concepts)

    def test_detects_urdu_candle_high_low_body_comparison(self):
        concepts = detect_strategy_concepts(
            "دو کینڈلز کا موازنہ کرتے وقت ان کی ہائی، لو اور باڈی کا الگ الگ جائزہ لینا۔"
        )
        self.assertIn("wick_body_behavior", concepts)
        self.assertIn("wick_comparison", concepts)

    def test_unknown_or_empty_text_has_no_concepts(self):
        self.assertEqual(detect_strategy_concepts(""), [])
        self.assertEqual(detect_strategy_concepts(None), [])

    def test_extracts_only_explicit_timeframes(self):
        result = detect_explicit_timeframes(
            "Analyze on 15m, then use a 1-minute entry and 5 منٹ confirmation."
        )
        self.assertEqual([item["value"] for item in result], [15, 1, 5])
        self.assertTrue(all(item["unit"] == "minute" for item in result))
        self.assertEqual(
            [item["role"] for item in result],
            ["analysis", "entry", "confirmation"]
        )

    def test_does_not_invent_timeframes(self):
        self.assertEqual(detect_explicit_timeframes("Use the higher timeframe."), [])

    def test_extracts_roles_from_mixed_urdu_english_timeframe_instruction(self):
        result = detect_explicit_timeframes(
            "15 منٹ پر analysis کریں اور 1 منٹ پر entry لیں۔"
        )
        self.assertEqual([item["value"] for item in result], [15, 1])
        self.assertEqual([item["role"] for item in result], ["analysis", "entry"])

    def test_does_not_guess_timeframe_roles_without_role_words(self):
        result = detect_explicit_timeframes("Use 15m and then 1m.")
        self.assertEqual([item["role"] for item in result], ["unspecified", "unspecified"])

    def test_timeframe_roles_do_not_cross_sentence_boundaries(self):
        result = detect_explicit_timeframes(
            "The chart shows 15m. Analysis follows later; use 1m entry."
        )
        self.assertEqual(
            [item["role"] for item in result],
            ["unspecified", "entry"],
        )

    def test_timeframe_roles_respect_urdu_full_stop(self):
        result = detect_explicit_timeframes("چارٹ 15 منٹ ہے۔ Analysis بعد میں ہے۔")
        self.assertEqual(result[0]["role"], "unspecified")

    def test_forex_source_record_stays_pending_and_not_binary_options_eligible(self):
        candidate = {
            "rule_text": "If price reaches support, wait for a candle close.",
            "confidence_level": "review",
            "source_lesson_id": 7,
            "start": 2.0,
            "end": 5.0,
        }
        record = build_strategy_record(candidate, market_type="forex")
        self.assertEqual(record["market_type"], "forex")
        self.assertIsNone(record["eligible_for_strategy_learning"])
        self.assertTrue(record["needs_human_review"])
        self.assertFalse(record["human_verified"])

    def test_forex_source_record_stays_pending_and_not_binary_options_eligible(self):
        candidate = {
            "rule_text": "If price reaches support, wait for a candle close.",
            "confidence_level": "review",
            "source_lesson_id": 7,
            "start": 2.0,
            "end": 5.0,
        }
        record = build_strategy_record(candidate, market_type="forex")
        self.assertEqual(record["market_type"], "forex")
        self.assertIsNone(record["eligible_for_strategy_learning"])
        self.assertTrue(record["needs_human_review"])
        self.assertFalse(record["human_verified"])

    def test_builds_record_without_guessing_missing_rule_parts(self):
        candidate = {
            "rule_text": "If price breaks out above support, wait for retest.",
            "confidence_level": "strong",
            "source_lesson_id": 12,
            "start": 4.0,
            "end": 8.0,
            "related_frames": [{"path": "frames/chart.jpg", "timestamp": 6.0}],
        }
        record = build_strategy_record(candidate, market_type="binary_options_live")

        self.assertEqual(record["source_rule_text"], candidate["rule_text"])
        self.assertEqual(record["source_lesson_id"], 12)
        self.assertEqual(record["extractor_classification"], "strong")
        self.assertEqual(
            record["concepts"],
            ["breakout_retest", "breakout", "retest", "support_resistance"]
        )
        self.assertEqual(record["condition"], "price breaks out above support")
        self.assertEqual(record["action"], "wait for retest")
        self.assertEqual(record["confirmation"], "wait for retest")
        self.assertIsNone(record["invalidation"])
        self.assertEqual(record["relationships"], [])
        self.assertEqual(record["source_evidence"]["related_frames"], candidate["related_frames"])
        self.assertTrue(record["eligible_for_strategy_learning"])
        self.assertTrue(record["needs_human_review"])

    def test_extracts_urdu_on_observation_rule_without_to(self):
        result = extract_explicit_rule_structure(
            "بڑی وِک نظر آنے پر چارٹ پر اس کے مطابق ایک لیول نشان زد کرنا۔"
        )
        self.assertEqual(result["condition"], "بڑی وِک نظر آنے")
        self.assertEqual(
            result["action"],
            "چارٹ پر اس کے مطابق ایک لیول نشان زد کرنا",
        )
        self.assertEqual(result["parse_status"], "explicit_conditional")

    def test_extracts_explicit_english_condition_and_action(self):
        result = extract_explicit_rule_structure(
            "If price reaches support, wait for confirmation."
        )
        self.assertEqual(result["condition"], "price reaches support")
        self.assertEqual(result["action"], "wait for confirmation")
        self.assertEqual(result["confirmation"], "wait for confirmation")
        self.assertEqual(result["parse_status"], "explicit_conditional")

    def test_negated_confirmation_action_is_not_tagged_as_confirmation(self):
        for text in (
            "If price reaches support, do not wait for confirmation.",
            "اگر price سپورٹ پر آئے تو confirmation نہ لیں۔",
            "اگر price سپورٹ پر آئے تو confirmation نہیں لینی۔",
            "If price reaches support, confirmation is not required.",
            "If price reaches support, confirmation isn't needed.",
            "If price reaches support, do not require confirmation.",
            "اگر price سپورٹ پر آئے تو confirmation ضروری نہیں۔",
        ):
            with self.subTest(text=text):
                result = extract_explicit_rule_structure(text)
                self.assertIsNotNone(result["action"])
                self.assertIsNone(result["confirmation"])

        positive = extract_explicit_rule_structure(
            "If price reaches support, wait for confirmation."
        )
        self.assertEqual(positive["confirmation"], "wait for confirmation")

        safety_rule = extract_explicit_rule_structure(
            "If price reaches support, do not enter before confirmation."
        )
        self.assertEqual(
            safety_rule["confirmation"],
            "do not enter before confirmation",
        )

    def test_extracts_explicit_urdu_condition_and_action(self):
        result = extract_explicit_rule_structure(
            "اگر price سپورٹ پر آئے تو wait کریں۔"
        )
        self.assertEqual(result["condition"], "price سپورٹ پر آئے")
        self.assertEqual(result["action"], "wait کریں")
        self.assertEqual(result["parse_status"], "explicit_conditional")

    def test_extracts_urdu_whenever_condition(self):
        result = extract_explicit_rule_structure(
            "جب بھی price support پر آئے تو wait کریں۔"
        )
        self.assertEqual(result["condition"], "price support پر آئے")
        self.assertEqual(result["action"], "wait کریں")

    def test_extracts_urdu_until_condition_without_misreading_verb(self):
        result = extract_explicit_rule_structure(
            "جب تک price support نہ توڑے، انتظار کریں۔"
        )
        self.assertEqual(result["condition"], "price support نہ توڑے")
        self.assertEqual(result["action"], "انتظار کریں")
        self.assertEqual(result["invalidation"], "price support نہ توڑے")

    def test_extracts_urdu_until_then_strong_candle_trade_filter(self):
        text = "جب تک آپ کو شٹرون کندل نہ ملے تب تک آپ کو ٹریڈ لینا ہی نہیں ہے"
        result = extract_explicit_rule_structure(text)
        self.assertEqual(result["condition"], "آپ کو شٹرون کندل نہ ملے")
        self.assertEqual(result["action"], "آپ کو ٹریڈ لینا ہی نہیں ہے")
        self.assertIsNone(result["invalidation"])
        self.assertEqual(result["parse_status"], "explicit_until_then")
        self.assertIn("strong_candle", detect_strategy_concepts(text))

    def test_handles_asr_variant_sub_tak_in_urdu_trade_filter(self):
        text = "جب تک آپ کو شٹرون کندل نہ ملے سب تک آپ کو ٹریڈ لینا ہی نہیں ہے"
        result = extract_explicit_rule_structure(text)
        self.assertEqual(result["condition"], "آپ کو شٹرون کندل نہ ملے")
        self.assertEqual(result["action"], "آپ کو ٹریڈ لینا ہی نہیں ہے")
        self.assertIsNone(result["invalidation"])
        self.assertEqual(result["parse_status"], "explicit_until_then")
        concepts = detect_strategy_concepts(text)
        self.assertIn("strong_candle", concepts)
        self.assertIn("no_trade_without_strong_candle", concepts)

    def test_detects_explicit_multiple_confirmation_requirement(self):
        for text in (
            "Take the trade only after two to three confirmations.",
            "Take the trade after 2-3 confirmations.",
            "آپ کو دو سے تین کنفرمیشن لینی پڑتی ہیں۔",
            "آپ کو دو سے تین کنفرمیسن لینی پڑتیو۔",
            "آپ کو 2 سے 3 کنفرمیشن لینی پڑتی ہیں۔",
        ):
            with self.subTest(text=text):
                self.assertIn("multiple_confirmations", detect_strategy_concepts(text))

        self.assertNotIn(
            "multiple_confirmations",
            detect_strategy_concepts("Wait for confirmation.")
        )

    def test_detects_strong_candle_in_common_urdu_and_hindi_spellings(self):
        for text in (
            "Wait for a strong candle.",
            "سٹرانگ کینڈل آنے دیں۔",
            "स्ट्रांग कैंडल आने दें।",
        ):
            with self.subTest(text=text):
                self.assertIn("strong_candle", detect_strategy_concepts(text))

    def test_tags_only_explicit_no_trade_until_strong_candle_rules(self):
        examples = (
            "Do not trade until a strong candle appears.",
            "جب تک آپ کو شٹرون کندل نہ ملے تب تک آپ کو ٹریڈ لینا ہی نہیں ہے",
        )
        for text in examples:
            with self.subTest(text=text):
                concepts = detect_strategy_concepts(text)
                self.assertIn("strong_candle", concepts)
                self.assertIn("no_trade_without_strong_candle", concepts)

        self.assertNotIn(
            "no_trade_without_strong_candle",
            detect_strategy_concepts("Wait for a strong candle.")
        )
        self.assertNotIn(
            "no_trade_without_strong_candle",
            detect_strategy_concepts("Do not trade after a strong candle.")
        )

    def test_extracts_urdu_as_soon_as_clause_with_comma(self):
        result = extract_explicit_rule_structure(
            "جیسے ہی price resistance توڑے، buy کریں۔"
        )
        self.assertEqual(result["condition"], "price resistance توڑے")
        self.assertEqual(result["action"], "buy کریں")

    def test_marks_only_explicit_unless_clause_as_invalidation(self):
        result = extract_explicit_rule_structure(
            "Unless price breaks support, avoid entry."
        )
        self.assertEqual(result["invalidation"], "price breaks support")
        self.assertEqual(result["action"], "avoid entry")

    def test_does_not_merge_multiple_sentences_into_one_rule(self):
        for text in (
            "If price reaches support, wait for confirmation. This is important.",
            "اگر price سپورٹ پر آئے تو wait کریں۔ پھر اگلی candle دیکھیں۔",
        ):
            with self.subTest(text=text):
                result = extract_explicit_rule_structure(text)
                self.assertIsNone(result["condition"])
                self.assertIsNone(result["action"])
                self.assertEqual(result["parse_status"], "unparsed")

    def test_unconditional_observation_is_not_split_into_guessed_parts(self):
        result = extract_explicit_rule_structure(
            "A large wick can indicate rejection near resistance."
        )
        self.assertIsNone(result["condition"])
        self.assertIsNone(result["action"])
        self.assertEqual(result["parse_status"], "unparsed")

    def test_otc_is_explicitly_excluded(self):
        record = build_strategy_record(
            {"rule_text": "Gap filling after breakout."},
            market_type="otc",
        )
        self.assertFalse(record["eligible_for_strategy_learning"])
        self.assertEqual(record["market_type"], "otc")

    def test_unknown_market_is_not_assumed_to_be_binary_options_live(self):
        record = build_strategy_record({"rule_text": "Wait for support."})
        self.assertIsNone(record["eligible_for_strategy_learning"])
        self.assertEqual(record["market_type"], "unknown")

    def test_human_verification_must_be_explicit(self):
        record = build_strategy_record(
            {"rule_text": "Wait for support."},
            market_type="binary_options_live",
            human_verified=True,
        )
        self.assertTrue(record["human_verified"])
        self.assertFalse(record["needs_human_review"])

    def test_human_verification_does_not_guess_unknown_market_scope(self):
        record = build_strategy_record(
            {"rule_text": "Wait for support."},
            human_verified=True,
        )
        self.assertTrue(record["human_verified"])
        self.assertIsNone(record["eligible_for_strategy_learning"])
        self.assertTrue(record["needs_human_review"])

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(TypeError):
            build_strategy_record("not a candidate")
        with self.assertRaises(ValueError):
            build_strategy_record({"rule_text": " "})
        with self.assertRaises(ValueError):
            build_strategy_record({"rule_text": "Wait for support."}, market_type="crypto")
        for invalid_market in (1, True, [], {}):
            with self.subTest(invalid_market=invalid_market):
                with self.assertRaises(TypeError):
                    build_strategy_record(
                        {"rule_text": "Wait for support."},
                        market_type=invalid_market,
                    )
        with self.assertRaises(TypeError):
            build_strategy_record({"rule_text": "Wait for support."}, human_verified="yes")


if __name__ == "__main__":
    unittest.main()
