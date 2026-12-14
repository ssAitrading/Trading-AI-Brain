"""Conservative, evidence-preserving strategy structure for lesson-derived rules.

This module labels explicit concepts and timeframes only. It deliberately does
not infer missing conditions, actions, market context, or rule relationships.
"""
import re


CONCEPT_PATTERNS = {
    "breakout": (
        r"(?<!\w)breaks?\s*out(?!\w)",
        r"(?<!\w)breakout(?!\w)",
        r"بریک\s*آؤٹ",
        r"ब्रेक\s*आउट",
        r"ब्रेकआउट",
    ),
    "retest": (
        r"(?<!\w)retest(?!\w)",
        r"ری\s*ٹیسٹ",
        r"री\s*टेस्ट",
        r"रिटेस्ट",
    ),
    "reversal_context": (
        r"(?<!\w)reversal(?!\w)",
        r"ریورسل",
        r"रिवर्सल",
    ),
    "continuation_context": (
        r"(?<!\w)continuation(?!\w)",
        r"کنٹینیویشن",
        r"कंटिन्यूएशन",
    ),
    "price_rejection": (
        r"(?<!\w)price\s+rejection(?!\w)",
        r"(?<!\w)wick\s+rejection(?!\w)",
        r"(?<!\w)body\s+rejection(?!\w)",
        r"پرائس\s*ریجیکشن",
        r"ریجیکشن",
    ),
    "buyer_seller_pressure": (
        r"(?<!\w)buyers?(?!\w)",
        r"(?<!\w)sellers?(?!\w)",
        r"بائر",
        r"سیلر",
        r"خریدار",
        r"فروخت\s*کنندہ",
        r"बायर्स?",
        r"सेलर्स?",
        r"बायर",
        r"सेलर",
    ),
    "error_candle": (
        r"(?<!\w)error\s+candle(?!\w)",
        r"ایرر\s+کینڈل",
    ),
    "gap_up_down": (
        r"(?<!\w)gap\s+(?:up|down)(?!\w)",
        r"(?<!\w)gap\s*/\s*(?:up|down)(?!\w)",
        r"گیپ\s*(?:اپ|ڈاؤن)",
        r"गैप\s*(?:अप|डाउन)",
    ),
    "gap_filling": (
        r"(?<!\w)gap\s*(?:fill|filling)(?!\w)",
        r"گیپ\s*فلنگ",
        r"گیپ\s*فل",
        r"गैप\s*(?:फिल|फिलिंग)",
    ),
    "support_resistance": (
        r"(?<!\w)support(?!\w)",
        r"(?<!\w)resistance(?!\w)",
        r"سپورٹ",
        r"ریزسٹنس",
        r"सपोर्ट",
        r"रेजिस्टेंस",
    ),
    "wick_body_behavior": (
        r"(?<!\w)wick(?!\w)",
        r"(?<!\w)wicks(?!\w)",
        r"(?<!\w)body(?!\w)",
        r"(?<!\w)وک(?!\w)",
        r"(?<!\w)وِک(?!\w)",
        r"(?<!\w)ویک(?!\w)",
        r"باڈی",
        r"वीक",
        r"विक",
        r"बॉडी",
    ),
    "momentum": (
        r"(?<!\w)momentum(?!\w)",
        r"مومنٹم",
        r"मोमेंटम",
    ),
    "trend_context": (
        r"(?<!\w)trend(?!\w)",
        r"(?<!\w)uptrend(?!\w)",
        r"(?<!\w)downtrend(?!\w)",
        r"اپ\s*ٹرینڈ",
        r"ڈاؤن\s*ٹرینڈ",
        r"ٹرینڈ",
        r"अप\s*ट्रेंड",
        r"डाउन\s*ट्रेंड",
        r"ट्रेंड",
    ),
    "candle_close": (
        r"(?<!\w)candle\s+close(?!\w)",
        r"(?<!\w)close\s+inside(?!\w)",
        r"کینڈل\s*کلوز",
        r"کندل\s*کلوز",
        r"رینج\s*کے\s*اندر\s*بند",
        r"कैंडल\s*क्लोज",
        r"क्लोज\s*हुई",
    ),
    "retracement_context": (
        r"(?<!\w)retracement(?!\w)",
        r"ریٹریسمنٹ",
        r"ریٹرسمنٹ",
        r"ریٹرسمن",
        r"रिट्रेसमेंट",
        r"रिट्रेसमेंट\s*कैंडल",
    ),
    "inside_candle": (
        r"(?<!\w)inside\s+candle(?!\w)",
        r"(?<!\w)candle\s+inside\s+candle(?!\w)",
        r"کینڈل\s*کے\s*اندر\s*کینڈل",
        r"کندل\s*کے\s*اندر\s*کندل",
        r"कैंडल\s*के\s*अंदर\s*कैंडल",
    ),
    "marubozu_candle": (
        r"(?<!\w)marubozu(?!\w)",
        r"ماروبوزو",
        r"ماروبزو",
        r"मारुबोजू",
        r"मारुबोज़ू",
    ),
    "large_wick_level": (
        r"(?<!\w)(?:large|long|prominent)\s+wick(?!\w)",
        r"بڑی\s*(?:وِک|وک|ویک)",
        r"بڑا\s*(?:وِک|وک|ویک)",
        r"बड़ी\s*वीक",
        r"बड़ा\s*विक",
    ),
    "market_flow": (
        r"(?<!\w)market\s+flow(?!\w)",
        r"(?<!\w)flow\s+of\s+(?:buyers|sellers)(?!\w)",
        r"مارکیٹ\s*فلو",
        r"مارکیٹ\s*کا\s*فلو",
        r"مارکیٹ\s*میں\s*فلو",
        r"मार्केट\s*(?:का\s*)?फ्लो",
        r"बायर्स?\s*का\s*फ्लो",
        r"सेलर्स?\s*का\s*फ्लो",
    ),
    "level_zone": (
        r"(?<!\w)(?:price\s+)?levels?(?!\w)",
        r"(?<!\w)support\s+zone(?!\w)",
        r"(?<!\w)resistance\s+zone(?!\w)",
        r"لیول",
        r"سطح",
        r"سپورٹ.{0,15}زون|ریزسٹنس.{0,15}زون|زون.{0,15}(?:سپورٹ|ریزسٹنس)",
        r"लेवल",
        r"सपोर्ट.{0,15}ज़ोन|रेजिस्टेंस.{0,15}ज़ोन|ज़ोन.{0,15}(?:सपोर्ट|रेजिस्टेंस)",
    ),
    "candle_opening_point": (
        r"(?<!\w)candle\s+opening(?!\w)",
        r"(?<!\w)opening\s+point(?!\w)",
        r"(?<!\w)open\s+point(?!\w)",
        r"اوپننگ\s*پوائنٹ",
        r"اوپننگ\s*پونٹ",
        r"(?<!\w)(?:کینڈل|کندل).{0,25}اوپننگ(?!\w)",
        r"اوپننگ.{0,25}(?:کینڈل|کندل)",
        r"(?<!\w)ओपन\s*पॉइंट(?!\w)",
        r"(?<!\w)कैंडल.{0,25}ओपनिंग(?!\w)",
        r"(?<!\w)ओपनिंग.{0,25}कैंडल(?!\w)",
    ),
    "wick_comparison": (
        r"(?<!\w)compare\s+(?:the\s+)?wicks?(?!\w)",
        r"(?<!\w)wick\s+comparison(?!\w)",
        r"(?<!\w)which\s+(?:wick|one)\s+is\s+(?:larger|bigger)(?!\w)",
        r"وِک\s*(?:کا\s*)?موازنہ",
        r"وک\s*(?:کا\s*)?موازنہ",
        r"ویک\s*(?:کا\s*)?موازنہ",
        r"وک\s*بڑی",
        r"ویک\s*بڑی",
        r"وِک\s*بڑی",
        r"کمپیری?زن",
        r"کمپریزن",
        r"کمپیر",
        r"کینڈلز?\s*کا\s*موازنہ",
        r"میزر",
        r"तुलना",
        r"कौन\s*सी\s*विक\s*बड़ी",
    ),
    "low_high_structure": (
        r"(?<!\w)(?:higher|lower)\s+(?:high|low)(?!\w)",
        r"(?<!\w)new\s+(?:high|low)(?!\w)",
        r"(?<!\w)(?:نیا\s*)?لو\s*(?:بنایا|بنائے|بنا)(?!\w)",
        r"(?<!\w)ہائی\s*(?:بنایا|بنائے|بنا)(?!\w)",
        r"(?<!\w)new\s+low(?!\w)",
        r"(?<!\w)low\s+(?:formed|made|created)(?!\w)",
        r"(?<!\w)new\s+high(?!\w)",
        r"(?<!\w)high\s+(?:formed|made|created)(?!\w)",
        r"नया\s*लो",
        r"लो\s*(?:बनाया|बना)",
        r"हाई\s*(?:बनाया|बना)",
    ),
    "multiple_confirmations": (
        r"(?<!\w)(?:two|2)\s*(?:to|-|or)\s*(?:three|3)\s+confirmations?(?!\w)",
        r"(?<!\w)(?:two|2|three|3)\s+confirmations?(?!\w)",
        r"دو\s*سے\s*تین\s*کنفرم(?:یشن|یشنز|ی?شن|ی?سن|ی?یسن)",
        r"2\s*سے\s*3\s*کنفرم(?:یشن|یشنز|ی?شن|ی?سن|ی?یسن)",
        r"دو\s*یا\s*تین\s*کنفرم(?:یشن|یشنز|ی?شن|ی?سن|ی?یسن)",
    ),
    "strong_candle": (
        r"(?<!\w)strong\s+candle(?!\w)",
        r"سٹرونگ\s*(?:کینڈل|کندل)",
        r"سٹرانگ\s*(?:کینڈل|کندل)",
        r"اسٹرونگ\s*(?:کینڈل|کندل)",
        r"شٹرون\s*(?:کینڈل|کندل)",
        r"स्ट्रांग\s+कैंडल",
    ),
}
BREAKOUT_PATTERNS = (
    r"(?<!\w)breaks?\s*out(?!\w)",
    r"(?<!\w)breakout(?!\w)",
    r"بریک\s*آؤٹ",
    r"ब्रेक\s*आउट",
    r"ब्रेकआउट",
)
RETEST_PATTERNS = (
    r"(?<!\w)retest(?!\w)",
    r"ری\s*ٹیسٹ",
    r"री\s*टेस्ट",
    r"रिटेस्ट",
)

TIMEFRAME_PATTERN = re.compile(
    r"(?<![\w])(?P<value>\d{1,3})\s*[- ]?\s*"
    r"(?P<unit>m|min|mins|minute|minutes|منٹ|منٹس)(?![\w])",
    re.IGNORECASE,
)
COMPACT_TIMEFRAME_PATTERN = re.compile(
    r"(?<![\w])(?P<value>\d{1,3})m(?![\w])",
    re.IGNORECASE,
)


def _text(value):
    return value if isinstance(value, str) else ""


def _matches_any(text, patterns):
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


NO_TRADE_WITHOUT_STRONG_CANDLE_PATTERNS = (
    r"(?is)\b(?:no\s+trade|do\s+not\s+trade|don't\s+trade)\b.{0,80}\buntil\b.{0,80}\bstrong\s+candle\b",
    r"(?is)\bstrong\s+candle\b.{0,80}\b(?:avoid\s+trading|no\s+trade)\b",
    r"جب\s*تک.{0,100}(?:سٹرونگ|سٹرانگ|اسٹرونگ|شٹرون)\s*(?:کینڈل|کندل).{0,100}(?:تب|سب)\s*تک.{0,80}ٹریڈ.{0,30}نہیں",
)


def detect_strategy_concepts(rule_text):
    """Return known concept tags found explicitly in the supplied text."""
    text = _text(rule_text).casefold()
    if not text:
        return []

    concepts = []
    if _matches_any(text, NO_TRADE_WITHOUT_STRONG_CANDLE_PATTERNS):
        concepts.append("no_trade_without_strong_candle")
    # A combined setup tag requires both terms in the same sentence/clause.
    # Do not combine unrelated mentions from separate lesson statements.
    setup_clauses = [
        part
        for sentence in re.split(r"[.!?؟؛۔;]+", text)
        for part in sentence.splitlines()
    ]
    if any(
        _matches_any(clause, BREAKOUT_PATTERNS)
        and _matches_any(clause, RETEST_PATTERNS)
        for clause in setup_clauses
    ):
        concepts.append("breakout_retest")
    if (
        len(detect_explicit_timeframes(rule_text)) >= 2
        or _matches_any(text, (
            r"(?<!\w)higher\s+timeframe(?!\w)",
            r"(?<!\w)lower\s+timeframe(?!\w)",
            r"(?<!\w)multi[- ]timeframe(?!\w)",
            r"ہائی\s*ٹائم\s*فریم",
            r"لوئر\s*ٹائم\s*فریم",
        ))
    ):
        concepts.append("multi_timeframe_context")
    concepts.extend(
        concept
        for concept, patterns in CONCEPT_PATTERNS.items()
        if _matches_any(text, patterns)
    )
    return concepts


def _timeframe_role(text, start, end):
    role_patterns = {
        "analysis": r"(?<![A-Za-z])(?:analysis|analyze|analysing|analyzing)(?![A-Za-z])|تجزیہ",
        "entry": r"(?<![A-Za-z])(?:entry|enter)(?![A-Za-z])|انٹری",
        "confirmation": r"(?<![A-Za-z])(?:confirmation|confirm)(?![A-Za-z])|تصدیق",
    }
    candidates = []
    for role, pattern in role_patterns.items():
        for match in re.finditer(pattern, text, re.IGNORECASE):
            distance = max(0, match.start() - end, start - match.end())
            if distance > 32:
                continue
            between = text[min(end, match.end()):max(start, match.start())]
            # Do not borrow a role from a different sentence.
            if any(char in between for char in ".!?؟؛۔:") or chr(10) in between:
                continue
            candidates.append((distance, role))
    if not candidates:
        return "unspecified"
    return min(candidates, key=lambda item: item[0])[1]

def detect_explicit_timeframes(rule_text):
    """Extract only explicitly stated minute timeframes; do not infer defaults."""
    text = _text(rule_text)
    if not text:
        return []

    found = []
    seen = set()
    for pattern in (TIMEFRAME_PATTERN, COMPACT_TIMEFRAME_PATTERN):
        for match in pattern.finditer(text):
            value = int(match.group("value"))
            if value <= 0 or value in seen:
                continue
            seen.add(value)
            role = _timeframe_role(text, match.start(), match.end())
            found.append({
                "value": value,
                "unit": "minute",
                "source_text": match.group(0),
                "role": role,
            })
    return sorted(found, key=lambda item: text.casefold().find(item["source_text"].casefold()))




ENGLISH_CONDITIONAL_PATTERNS = (
    re.compile(
        r"^\s*(?:whenever|as soon as|if|when|once)\s+"
        r"(?P<condition>.+?)\s*(?:,|;|\bthen\b)\s*"
        r"(?P<action>.+?)\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:after|before|until|unless)\s+"
        r"(?P<condition>.+?)\s*(?:,|;|\bthen\b)\s*"
        r"(?P<action>.+?)\s*$",
        re.IGNORECASE,
    ),
)
URDU_CONDITIONAL_PATTERN = re.compile(
    r"^\s*(?:جب بھی|جیسے ہی|جب تک|اگر|جب)\s+"
    r"(?P<condition>.+?)\s*(?:،|,)?\s*تو(?=\s)\s*"
    r"(?P<action>.+?)\s*$"
)
URDU_OBSERVATION_CONDITIONAL_PATTERN = re.compile(
    r"^\s*(?P<condition>.+?\s+نظر\s+آنے)\s+پر\s+"
    r"(?P<action>.+?)\s*$"
)
URDU_UNTIL_THEN_PATTERN = re.compile(
    r"^\s*جب تک\s+(?P<condition>.+?)\s+(?:تب|سب) تک\s+"
    r"(?P<action>.+?)\s*$"
)
URDU_COMMA_CONDITIONAL_PATTERN = re.compile(
    r"^\s*(?:جب بھی|جیسے ہی|جب تک|اگر|جب)\s+"
    r"(?P<condition>.+?)\s*(?:،|,)\s*"
    r"(?P<action>.+?)\s*$"
)
CONFIRMATION_PATTERNS = (
    r"(?<!\w)confirmation(?!\w)",
    r"(?<!\w)confirm(?!\w)",
    r"(?<!\w)retest(?!\w)",
    r"(?<!\w)candle\s+close(?!\w)",
    r"تصدیق",
    r"کنفرم",
    r"ری\s*ٹیسٹ",
    r"کینڈل\s*کلوز",
)


def _clean_rule_fragment(value):
    return value.strip().strip(" .,،;:۔!?؟")


def extract_explicit_rule_structure(rule_text):
    """Split only clearly marked English/Urdu condition-action sentences."""
    text = _text(rule_text)
    if not text.strip():
        return {
            "condition": None,
            "action": None,
            "confirmation": None,
            "invalidation": None,
            "parse_status": "unparsed",
        }

    match = None
    for pattern in ENGLISH_CONDITIONAL_PATTERNS:
        match = pattern.match(text)
        if match:
            break
    parse_status = "explicit_conditional"
    if match is None:
        match = URDU_OBSERVATION_CONDITIONAL_PATTERN.match(text)
    if match is None:
        match = URDU_UNTIL_THEN_PATTERN.match(text)
        if match:
            parse_status = "explicit_until_then"
    if match is None:
        match = URDU_CONDITIONAL_PATTERN.match(text)
    if match is None:
        match = URDU_COMMA_CONDITIONAL_PATTERN.match(text)

    if match is None:
        return {
            "condition": None,
            "action": None,
            "confirmation": None,
            "invalidation": None,
            "parse_status": "unparsed",
        }

    condition = _clean_rule_fragment(match.group("condition"))
    action = _clean_rule_fragment(match.group("action"))
    # A candidate spanning multiple sentences is not a single rule clause.
    # Keep it pending rather than absorbing a later sentence into the action.
    sentence_boundary = re.compile(r"[.!?؟؛۔]\s+\S")
    if (
        sentence_boundary.search(condition)
        or sentence_boundary.search(action)
        or not condition
        or not action
    ):
        return {
            "condition": None,
            "action": None,
            "confirmation": None,
            "invalidation": None,
            "parse_status": "unparsed",
        }

    confirmation_term = (
        r"(?:confirmation|confirm|retest|candle\s+close|تصدیق|کنفرم|"
        r"ری\s*ٹیسٹ|کینڈل\s*کلوز)"
    )
    english_confirmation_term = r"(?:confirmation|confirm|retest|candle\s+close)"
    action_has_negated_confirmation = bool(
        re.search(
            r"(?i)\b(?:do\s+not|don't|never)\s+"
            r"(?:wait\s+for|seek|take|get|look\s+for|use|need|require)\b"
            r".{0,35}\b" + confirmation_term + r"\b",
            action,
        )
        or re.search(
            r"(?i)\b(?:avoid|without)\b.{0,25}\b"
            + confirmation_term + r"\b",
            action,
        )
        or re.search(
            confirmation_term + r".{0,20}(?:نہیں|نہ|مت)",
            action,
        )
        or re.search(
            r"(?i)\b(?:confirmation|confirm|retest|candle\s+close)\b.{0,20}\b"
            r"(?:is\s+not|isn't|not\s+required|not\s+needed|not\s+necessary|not\s+mandatory)\b",
            action,
        )
        or re.search(
            confirmation_term + r".{0,20}(?:ضروری\s*نہیں|لازمی\s*نہیں)",
            action,
        )
    )
    confirmation = (
        action
        if (
            _matches_any(action.casefold(), CONFIRMATION_PATTERNS)
            and not action_has_negated_confirmation
        )
        else None
    )
    invalidation = (
        condition
        if (
            re.match(r"^\s*unless\b", text, re.IGNORECASE)
            or (
                text.lstrip().startswith("جب تک")
                and parse_status != "explicit_until_then"
            )
        )
        else None
    )
    return {
        "condition": condition,
        "action": action,
        "confirmation": confirmation,
        "invalidation": invalidation,
        "parse_status": parse_status,
    }


def build_strategy_record(candidate, market_type=None, human_verified=False):
    """Build a conservative structured record while retaining source evidence.

    market_type must come from explicit lesson/user metadata. It is never
    guessed from rule wording. human_verified must be an explicit boolean.
    """
    if not isinstance(candidate, dict):
        raise TypeError("candidate must be a dictionary")

    rule_text = candidate.get("rule_text")
    if not isinstance(rule_text, str) or not rule_text.strip():
        rule_text = candidate.get("rule_description")
    if not isinstance(rule_text, str) or not rule_text.strip():
        raise ValueError("candidate must contain non-empty rule_text or rule_description")
    if not isinstance(human_verified, bool):
        raise TypeError("human_verified must be a boolean")

    if market_type is not None and not isinstance(market_type, str):
        raise TypeError("market_type must be a string or None")
    normalized_market = market_type.casefold().strip() if market_type is not None else None
    if normalized_market not in (None, "binary_options_live", "forex", "otc"):
        raise ValueError("market_type must be 'binary_options_live', 'forex', 'otc', or None")

    evidence_keys = (
        "start",
        "end",
        "source_excerpt",
        "source_segment_index",
        "sentence_index",
        "related_frames",
        "occurrences",
        "evidence",
    )
    evidence = {
        key: candidate[key]
        for key in evidence_keys
        if key in candidate
    }

    rule_structure = extract_explicit_rule_structure(rule_text)

    return {
        "schema_version": 1,
        "source_rule_text": rule_text.strip(),
        "source_rule_id": candidate.get("source_rule_id"),
        "source_lesson_id": candidate.get("source_lesson_id"),
        "extractor_classification": candidate.get("confidence_level", "unknown"),
        "concepts": detect_strategy_concepts(rule_text),
        "timeframes": detect_explicit_timeframes(rule_text),
        "market_type": normalized_market or "unknown",
        "eligible_for_strategy_learning": (
            False if normalized_market == "otc"
            else True if normalized_market == "binary_options_live"
            else None
        ),
        "condition": rule_structure["condition"],
        "action": rule_structure["action"],
        "confirmation": rule_structure["confirmation"],
        "invalidation": rule_structure["invalidation"],
        "parse_status": rule_structure["parse_status"],
        "relationships": [],
        "source_evidence": evidence,
        "human_verified": human_verified,
        "needs_human_review": (
            (not human_verified) or normalized_market in (None, "forex")
        ),
    }
