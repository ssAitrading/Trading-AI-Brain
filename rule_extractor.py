import re

TRADING_KEYWORDS = list(dict.fromkeys([
    # English
    "call", "put", "buy", "sell", "entry", "exit",
    "candle", "support", "resistance", "breakout",
    "trend", "expiry", "signal", "market", "trade",
    "price", "bullish", "bearish", "gap", "filling", "news",
    "wick", "body", "high", "low",

    # Hindi
    "कॉल", "पुट", "बाय", "सेल", "सेलर", "बायर",
    "रेड कैंडल", "ग्रीन कैंडल", "कैंडल", "केंडल",
    "किंडल", "विक", "बॉडी", "हाई", "लो",
    "सपोर्ट", "रेजिस्टेंस", "मार्केट", "मारकेट",
    "ट्रेंड", "अपट्रेंड", "डाउनट्रेंड", "ब्रेकआउट",
    "क्लोज", "प्राइस", "लेवल", "स्ट्रक्चर",
    "गैप", "रिवर्सल", "ग्रिन", "लाश्ट",

    # Urdu
    "کال", "پوٹ", "خرید", "فروخت", "انٹری", "ایگزٹ",
    "کینڈل", "کندل", "سپورٹ", "ریزسٹنس", "بریک آؤٹ",
    "ٹرینڈ", "ایکسپائری", "سگنل", "مارکیٹ",
    "ٹریڈ", "قیمت", "تیزی", "مندی", "گیپ",
    "وک", "ویک", "باڈی", "باڈی کو", "بوڑی", "ہائی", "لو", "لیول", "لےول",
    "کندل", "کینڈل", "کلوز", "کلوزری", "گیپ",
    "ریورسل", "پرائس ریجیکشن",

    # Common English strategy terms
    "error candle", "reversal", "price rejection",
    "false breakout", "wick rejection", "body rejection",
    "gap filling"
]))

# Words indicating an actual trading action
ACTION_KEYWORDS = [
    "buy", "sell", "enter", "exit",
    "wait", "take", "avoid", "place", "hold", "reject",
    "خریدیں", "بیچیں", "بند کریں",
    "لیں گے", "لینا ہے", "لینا",
    "انٹر ہو جائیں",
    "رکھ دینا", "رکھی دینا",
    "بنانی ہے",
    "لیں", "انتظار",
    "رکھنا ہے", "رکھنا", "رکھیں", "رکھو",
    "انتظار کرنا", "ٹریڈ لو",
    "انٹر ہوں گے", "جا سکتے ہیں", "ہو سکتے ہیں",
    "کر سکتے ہو", "کنسیڈر کرنا ہے", "watch",
    # Common Urdu Whisper spellings/phonetic variants. These are review-only
    # observations; they are intentionally not added to STRONG_ACTION_KEYWORDS.
    "رکھا", "رکھے", "رکھے دینے",
    "رکھنائی ہے", "رکھنا ہی ہے", "رکھنا ہے", "رکھنے ہیں",
    "کمپریزن کرو", "کمپریسن کرو", "کمپریزن", "کمپریسن",
    "ब्रेक", "इंतजार", "लें"
]

# Clear trading instructions that may qualify for automatic Strong classification.
# Broader observation verbs below can create Review candidates, but not Strong rules.
STRONG_ACTION_KEYWORDS = [
    "buy", "sell", "enter", "exit", "wait", "avoid", "place", "hold", "reject",
    "take profit", "take the trade", "take a trade",
    "خریدیں", "بیچیں", "بند کریں", "لیں گے", "لینا ہے", "لینا",
    "انٹر ہو جائیں", "رکھ دینا", "رکھی دینا", "لیں", "انتظار",
    "انتظار کرنا", "ٹریڈ لو", "انٹر ہوں گے",
    "लें", "इंतजार"
]

# Words indicating a condition
CONDITION_KEYWORDS = [
    "if", "when", "whenever", "once",
    "after", "before", "until", "unless",
    "जब", "जब भी", "अगर", "यदि",
    "جب", "جب بھی", "اگر", "جب تک", "جیسے ہی", "ورنہ",
    "کے بعد", "اس کے بعد", "جب بھی",
    "جبکہ", "بصورت دیگر",
    "जब तक", "जैसे ही", "वरना", "अन्यथा"
]


# Negated instructions must never be auto-saved as Strong rules.
NEGATION_KEYWORDS = [
    "not", "don't", "dont", "do not", "never", "no longer",
    "نہیں", "مت", "ہرگز نہیں",
    "नहीं", "मत", "कभी नहीं"
]

# General conversation that should not become trading rules
IGNORE_PHRASES = [
    "तो चलो", "अब में आपको", "अब मैं आपको",
    "थोड़ा एडवान्स", "सिखाता हूं",
    "आपको वीडियो", "यूटूब पर",
    "समझ रहे हैं", "बेसिक रूल है"
]


def contains_keyword(text, keywords):
    text = text.casefold()
    for word in keywords:
        word = word.casefold()
        if re.fullmatch(r'[^\w]+', word):
            continue
        pattern = r'(?<!\w)' + re.escape(word) + r'(?!\w)'
        if re.search(pattern, text):
            return True
    return False


def classify_rule_candidate(sentence):
    if not isinstance(sentence, str):
        return "reject"
    sentence = sentence.strip()

    if len(sentence) < 15:
        return "reject"

    if contains_keyword(sentence, IGNORE_PHRASES):
        return "reject"

    if not contains_keyword(sentence, TRADING_KEYWORDS):
        return "reject"

    has_action = contains_keyword(sentence, ACTION_KEYWORDS)
    has_strong_action = contains_keyword(sentence, STRONG_ACTION_KEYWORDS)
    has_condition = contains_keyword(sentence, CONDITION_KEYWORDS)
    # A candle closing inside another candle/wick is an observation, not an
    # action by itself. Keep it for review only when linked to a condition.
    has_conditional_close_observation = (
        has_condition and contains_keyword(sentence, [
            "کلوز ہو گیا", "کلوز ہو گئی", "کلوز ہو گئے", "کلوز ہو جاتی"
        ])
    )
    has_negation = contains_keyword(sentence, NEGATION_KEYWORDS)

    # Negated or prohibitive language needs human review to avoid reversing
    # the teacher's intended instruction during automatic rule extraction.
    if has_negation:
        return "review" if has_action or has_condition else "reject"

    if has_condition and has_strong_action:
        return "strong"

    if has_condition and (has_action or has_conditional_close_observation):
        # Conditional chart observations may be useful rules even when the
        # teacher describes market behavior rather than giving an entry action.
        # Keep these in manual Review; do not auto-save them as Strong.
        return "review"

    if not has_action:
        return "reject"

    return "review"


def is_rule_candidate(sentence):
    return classify_rule_candidate(sentence) != "reject"


def extract_rule_candidates(transcript):
    candidates = []
    candidate_indexes = {}

    for segment_index, segment in enumerate(transcript):
        # Preserve original indexes used by transcript evidence references.
        if not isinstance(segment, dict):
            continue
        raw_text = segment.get("text", "")
        text = raw_text.strip() if isinstance(raw_text, str) else ""
        sentences = re.split(r'(?<=[.!?۔؟])\s+|\n+', text)

        for sentence_index, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue

            confidence_level = classify_rule_candidate(sentence)
            if confidence_level == "reject":
                continue

            key = " ".join(sentence.casefold().split())
            raw_frames = segment.get("related_frames", [])
            related_frames = [dict(frame) for frame in raw_frames if isinstance(frame, dict)] if isinstance(raw_frames, list) else []
            occurrence = {
                "start": segment.get("start"),
                "end": segment.get("end"),
                "source_segment_index": segment_index,
                "sentence_index": sentence_index,
                "timestamp_precision": "source_segment",
                "transcript_context": text,
                "related_frames": related_frames
            }

            if key in candidate_indexes:
                # Repeated explanations may have different chart evidence.
                candidates[candidate_indexes[key]]["occurrences"].append(occurrence)
                continue

            candidate_indexes[key] = len(candidates)
            candidates.append({
                "start": segment.get("start"),
                "end": segment.get("end"),
                "rule_text": sentence,
                "confidence_level": confidence_level,
                "verified": False,
                "source_segment_index": segment_index,
                "sentence_index": sentence_index,
                "timestamp_precision": "source_segment",
                "related_frames": occurrence["related_frames"],
                "occurrences": [occurrence]
            })

    return candidates

if __name__ == "__main__":
    print("Trading Rule Extractor Ready")
