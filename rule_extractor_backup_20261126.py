import re

TRADING_KEYWORDS = list(dict.fromkeys([
    # English
    "call", "put", "buy", "sell", "entry", "exit",
    "candle", "support", "resistance", "breakout",
    "trend", "expiry", "signal", "market", "trade",
    "price", "bullish", "bearish", "gap", "filling",
    "support level", "resistance level",

    # Hindi (Devanagari)
    "कॉल", "पुट", "बाय", "सेल", "सेलर", "बायर",
    "रेड कैंडल", "ग्रीन कैंडल", "कैंडल", "विक", "बॉडी",
    "हाई", "लो", "सपोर्ट", "रेजिस्टेंस", "मार्केट",
    "ट्रेंड", "अपट्रेंड", "डाउनट्रेंड", "ब्रेकआउट",
    "क्लोज", "प्राइस", "लेवल", "स्ट्रक्चर", "गैप",
    "रिवर्सल", "एरर कैंडल", "गैप फिलिंग",

    # Common Whisper Hindi spelling variations
    "मारकेट", "किंडल", "केंडल", "ग्रिन", "लाश्ट",
    "क्लोज़", "कंटिन्यू",

    # Urdu
    "کال", "پوٹ", "خرید", "فروخت", "انٹری", "ایگزٹ",
    "کینڈل", "سپورٹ", "ریزسٹنس", "بریک آؤٹ",
    "ٹرینڈ", "ایکسپائری", "سگنل", "مارکیٹ",
    "ٹریڈ", "قیمت", "تیزی", "مندی", "گیپ",
    "گیپ فلنگ", "سپورٹ لیول", "ریزسٹنس لیول",
    "error candle", "reversal", "price rejection",
    "false breakout", "wick rejection", "body rejection",
    "ایرر کینڈل", "ریورسل", "پرائس ریجیکشن",
    "فالس بریک آؤٹ", "وک ریجیکشن"
    # Hindi (Devanagari)
    "कॉल", "पुट", "बाय", "सेल", "सेलर", "बायर",
    "रेड कैंडल", "ग्रीन कैंडल", "कैंडल", "विक", "बॉडी",
    "हाई", "लो", "सपोर्ट", "रेजिस्टेंस", "मार्केट",
    "ट्रेंड", "अपट्रेंड", "डाउनट्रेंड", "ब्रेकआउट",
    "क्लोज", "प्राइस", "लेवल", "स्ट्रक्चर", "गैप",
    "रिवर्सल", "एरर कैंडल", "गैप फिलिंग",
    # Hindi (Devanagari)
    "कॉल", "पुट", "बाय", "सेल", "सेलर", "बायर",
    "रेड कैंडल", "ग्रीन कैंडल", "कैंडल", "विक", "बॉडी",
    "हाई", "लो", "सपोर्ट", "रेजिस्टेंस", "मार्केट",
    "ट्रेंड", "अपट्रेंड", "डाउनट्रेंड", "ब्रेकआउट",
    "क्लोज", "प्राइस", "लेवल", "स्ट्रक्चर", "गैप",
    "रिवर्सल", "एरर कैंडल", "गैप फिलिंग",
]))


def extract_rule_candidates(transcript):
    candidates = []

    for segment in transcript:
        text = segment.get("text", "").strip()

        sentences = re.split(r'(?<=[.!?۔])\s+', text)

        for sentence in sentences:
            sentence = sentence.strip()

            if not sentence:
                continue

            if any(
                keyword.casefold() in sentence.casefold()
                for keyword in TRADING_KEYWORDS
            ):
                candidates.append({
                    "start": segment.get("start"),
                    "end": segment.get("end"),
                    "rule_text": sentence,
                    "verified": False
                })

    return candidates


if __name__ == "__main__":
    print("Trading Rule Extractor Ready")
