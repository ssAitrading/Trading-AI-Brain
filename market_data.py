"""Fail-closed live market data boundary for Binary Options.

No provider is enabled by default. Broker/web-page availability is not proof that
an instrument is open or that its quote stream is current. A provider must return
an explicit, timestamped, non-OTC live-market snapshot.
"""
from datetime import datetime, timezone
import math


class LiveMarketUnavailable(RuntimeError):
    """Raised when verified live Binary Options market data is unavailable."""


SUPPORTED_PLATFORMS = {"pocket option", "binomo", "olymp trade", "iq option"}
SUPPORTED_CANDLE_INTERVALS = {60, 300, 900}
CURRENCY_CODES = frozenset("USD EUR GBP JPY CHF CAD AUD NZD CNY HKD SGD INR MXN BRL ZAR TRY SEK NOK DKK PLN CZK HUF ILS KRW THB MYR IDR PHP AED SAR QAR KWD BHD OMR EGP RUB CNH".split())

def is_forex_pair(value):
    if not isinstance(value, str): return False
    compact = value.strip().upper().replace("/", "").replace("-", "").replace("_", "")
    return len(compact) == 6 and compact[:3] in CURRENCY_CODES and compact[3:] in CURRENCY_CODES and compact[:3] != compact[3:]



def _utc_now():
    return datetime.now(timezone.utc)


def _is_finite_number(value):
    """Safely validate finite numeric input, including integers too large for float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _parse_timestamp(value, label):
    """Normalize an aware datetime, ISO-8601 string, or Unix timestamp to UTC."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise LiveMarketUnavailable(f"{label} timestamp is invalid.") from error
    elif _is_finite_number(value):
        try:
            value = datetime.fromtimestamp(float(value), timezone.utc)
        except (OverflowError, OSError, ValueError) as error:
            raise LiveMarketUnavailable(f"{label} timestamp is outside the supported range.") from error
    if not isinstance(value, datetime):
        raise LiveMarketUnavailable(f"A timestamped {label.lower()} is required.")
    if value.tzinfo is None or value.utcoffset() is None:
        raise LiveMarketUnavailable(f"{label} timestamp must include a timezone.")
    return value.astimezone(timezone.utc)


def validate_live_snapshot(snapshot, *, now=None, max_age_seconds=10):
    """Return a normalized snapshot or raise when any live-market gate fails."""
    if not isinstance(snapshot, dict):
        raise LiveMarketUnavailable("No configured live market-data provider.")
    if not _is_finite_number(max_age_seconds) or max_age_seconds <= 0:
        raise LiveMarketUnavailable("Maximum quote age must be a positive finite number.")
    if snapshot.get("market_type") != "binary_options_live":
        raise LiveMarketUnavailable("Only the live Binary Options market is allowed.")
    if snapshot.get("is_otc") is not False:
        raise LiveMarketUnavailable("OTC data is prohibited.")
    if snapshot.get("market_open") is not True:
        raise LiveMarketUnavailable("The live market is closed or its status is unknown.")
    if not isinstance(snapshot.get("provider"), str) or not snapshot["provider"].strip():
        raise LiveMarketUnavailable("A named market-data provider is required.")
    platform = snapshot.get("platform")
    if not isinstance(platform, str) or platform.casefold().strip() not in SUPPORTED_PLATFORMS:
        raise LiveMarketUnavailable("A supported, compliance-cleared Binary Options platform must be identified; Quotex is disabled.")
    if not is_forex_pair(snapshot.get("instrument")):
        raise LiveMarketUnavailable("Only valid six-letter Forex currency pairs are allowed; OTC and non-Forex instruments are prohibited.")
    timestamp = _parse_timestamp(snapshot.get("timestamp"), "Live quote")
    current = _utc_now() if now is None else now
    if not isinstance(current, datetime) or current.tzinfo is None or current.utcoffset() is None:
        raise LiveMarketUnavailable("Current validation time must include a timezone.")
    current = current.astimezone(timezone.utc)
    age = (current - timestamp).total_seconds()
    if not math.isfinite(age) or age < -2 or age > max_age_seconds:
        raise LiveMarketUnavailable("Live quote is stale or has an invalid timestamp.")
    interval = snapshot.get("candle_interval_seconds")
    if type(interval) is not int or interval not in SUPPORTED_CANDLE_INTERVALS:
        raise LiveMarketUnavailable("Candle interval must be an approved 1, 5, or 15 minute timeframe.")
    candles = snapshot.get("candles")
    if not isinstance(candles, list) or not candles:
        raise LiveMarketUnavailable("Live candle data is unavailable.")
    previous_candle_time = None
    latest_candle_time = None
    for candle in candles:
        if not isinstance(candle, dict):
            raise LiveMarketUnavailable("Live candle data is malformed.")
        candle_time = _parse_timestamp(candle.get("timestamp"), "Candle")
        candle_age = (current - candle_time).total_seconds()
        if not math.isfinite(candle_age) or candle_age < -2:
            raise LiveMarketUnavailable("Live candle timestamp is in the future or invalid.")
        if previous_candle_time is not None and candle_time <= previous_candle_time:
            raise LiveMarketUnavailable("Live candle timestamps must be strictly increasing.")
        previous_candle_time = candle_time
        latest_candle_time = candle_time
        values = [candle.get(key) for key in ("open", "high", "low", "close")]
        if any(not _is_finite_number(value) for value in values):
            raise LiveMarketUnavailable("Live candle values are invalid.")
        if any(value <= 0 for value in values):
            raise LiveMarketUnavailable("Live Binary Options candle prices must be positive.")
        opening, high, low, close = values
        if high < max(opening, close, low) or low > min(opening, close, high):
            raise LiveMarketUnavailable("Live candle OHLC values are inconsistent.")
    latest_candle_age = (current - latest_candle_time).total_seconds()
    if latest_candle_age > interval + max_age_seconds:
        raise LiveMarketUnavailable("The latest live candle is stale.")
    return dict(snapshot, timestamp=timestamp.astimezone(timezone.utc))


def get_market_status(provider=None, *, now=None, max_age_seconds=10):
    """Distinguish explicitly closed from unavailable/unverified market status.

    Providers are injected by the application after platform/source validation.
    No provider is configured until a reliable source and supported instrument
    mapping are selected.
    """
    unavailable = {
        "market_open": False,
        "status": "unavailable",
        "market_type": "binary_options_live",
        "is_otc": False,
    }
    if not callable(provider):
        return {
            **unavailable,
            "reason": "No trusted live market-data provider is configured.",
        }
    try:
        raw_snapshot = provider()
    except Exception as error:
        return {**unavailable, "reason": str(error)}
    if not isinstance(raw_snapshot, dict):
        return {**unavailable, "reason": "Provider returned no market status."}
    if (raw_snapshot.get("market_type") != "binary_options_live"
            or raw_snapshot.get("is_otc") is not False):
        return {**unavailable, "reason": "Market is not confirmed as live non-OTC Binary Options."}
    if raw_snapshot.get("market_open") is False:
        platform = raw_snapshot.get("platform")
        instrument = raw_snapshot.get("instrument")
        if (not isinstance(raw_snapshot.get("provider"), str)
                or not raw_snapshot["provider"].strip()
                or not isinstance(platform, str)
                or platform.casefold().strip() not in SUPPORTED_PLATFORMS
                or not isinstance(instrument, str)
                or not instrument.strip()
                or "otc" in instrument.casefold()):
            return {**unavailable, "reason": "Closed-market identity is invalid or OTC."}
        return {
            "market_open": False,
            "status": "closed",
            "market_type": "binary_options_live",
            "is_otc": False,
            "provider": raw_snapshot.get("provider"),
            "platform": platform,
            "instrument": instrument,
            "reason": "The selected live instrument is closed.",
        }
    try:
        snapshot = validate_live_snapshot(raw_snapshot, now=now,
                                          max_age_seconds=max_age_seconds)
    except Exception as error:
        return {**unavailable, "reason": str(error)}
    return {
        "market_open": True,
        "status": "open",
        "market_type": "binary_options_live",
        "is_otc": False,
        "provider": snapshot["provider"],
        "platform": snapshot["platform"],
        "instrument": snapshot["instrument"],
        "timestamp": snapshot["timestamp"].isoformat(),
    }

def get_market_data(provider=None, *, now=None, max_age_seconds=10):
    """Return verified live data only; never silently fall back to Yahoo/OTC."""
    if not callable(provider):
        raise LiveMarketUnavailable("No trusted live Binary Options data provider is configured.")
    return validate_live_snapshot(provider(), now=now,
                                   max_age_seconds=max_age_seconds)


if __name__ == "__main__":
    print(get_market_status())


class MarketOpenWatcher:
    """Detect closed/unavailable -> open transitions and emit a notification event.

    The callback is the delivery adapter (in-app, email, Telegram, etc.). The
    caller owns polling cadence and delivery configuration; no channel is
    silently assumed by this core module.
    """
    def __init__(self):
        self._notification_sent_for_current_open_session = False

    def poll(self, provider=None, on_open=None, *, now=None, max_age_seconds=10):
        status = get_market_status(provider, now=now, max_age_seconds=max_age_seconds)
        is_open = status.get("market_open") is True
        if not is_open:
            self._notification_sent_for_current_open_session = False
        elif (is_open and not self._notification_sent_for_current_open_session
              and callable(on_open)):
            on_open(dict(status))
            self._notification_sent_for_current_open_session = True
        return status
