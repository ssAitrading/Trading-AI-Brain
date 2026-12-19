"""Independent Twelve Data Forex reference feed.

This adapter is deliberately NOT a Quotex connector and does not produce the
Binary Options snapshot consumed by market_data/signal_engine. It provides
reference OHLC candles only; it cannot establish Quotex prices, binary-option
instrument availability, platform open status, or OTC status.
"""
from datetime import datetime, timezone
import json
import math
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class ReferenceFeedUnavailable(RuntimeError):
    """Raised when independent reference Forex data cannot be verified."""


SUPPORTED_INTERVALS = {"1min": 60, "5min": 300, "15min": 900}
CURRENCY_CODES = frozenset("USD EUR GBP JPY CHF CAD AUD NZD CNY HKD SGD INR MXN BRL ZAR TRY SEK NOK DKK PLN CZK HUF ILS KRW THB MYR IDR PHP AED SAR QAR KWD BHD OMR EGP RUB CNH".split())

def normalize_forex_pair(value):
    if not isinstance(value, str): return None
    compact = value.strip().upper().replace("/", "").replace("-", "").replace("_", "")
    if len(compact) != 6 or compact[:3] not in CURRENCY_CODES or compact[3:] not in CURRENCY_CODES or compact[:3] == compact[3:]: return None
    return compact[:3] + "/" + compact[3:]

def is_forex_pair(value):
    return normalize_forex_pair(value) is not None

API_URL = "https://api.twelvedata.com/time_series"


def _utc_now():
    return datetime.now(timezone.utc)


def _finite_positive(value):
    if isinstance(value, bool):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(number) and number > 0


def _parse_utc_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        raise ReferenceFeedUnavailable("Reference candle timestamp is missing.")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise ReferenceFeedUnavailable("Reference candle timestamp is invalid.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        # The request explicitly asks Twelve Data for UTC timestamps.
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def fetch_reference_candles(
    api_key=None,
    *,
    symbol="EUR/USD",
    interval="1min",
    outputsize=20,
    now=None,
    max_latest_age_seconds=180,
    timeout_seconds=8,
):
    """Fetch and validate independent Forex reference candles from Twelve Data.

    This function never returns a Binary Options live-market snapshot. It
    intentionally has no platform, binary market-open, or Quotex status fields.
    """
    key = api_key if api_key is not None else os.environ.get("TWELVE_DATA_API_KEY")
    if not isinstance(key, str) or not key.strip():
        raise ReferenceFeedUnavailable("Twelve Data API key is not configured.")
    if not is_forex_pair(symbol):
        raise ReferenceFeedUnavailable("Only valid Forex currency pairs are allowed; OTC and non-Forex symbols are prohibited.")
    if interval not in SUPPORTED_INTERVALS:
        raise ReferenceFeedUnavailable("Only 1min, 5min, and 15min reference intervals are supported.")
    if type(outputsize) is not int or not 2 <= outputsize <= 5000:
        raise ReferenceFeedUnavailable("Reference output size must be an integer from 2 to 5000.")
    if not _finite_positive(max_latest_age_seconds):
        raise ReferenceFeedUnavailable("Maximum reference candle age must be positive.")
    if not _finite_positive(timeout_seconds):
        raise ReferenceFeedUnavailable("Reference request timeout must be positive.")

    params = urlencode({
        "symbol": normalize_forex_pair(symbol),
        "interval": interval,
        "outputsize": outputsize,
        "timezone": "UTC",
        "format": "JSON",
        "apikey": key.strip(),
    })
    request = Request(
        API_URL + "?" + params,
        headers={"Accept": "application/json", "User-Agent": "Trading-AI-Brain/1.0"},
        method="GET",
    )
    try:
        with urlopen(request, timeout=float(timeout_seconds)) as response:
            if getattr(response, "status", 200) != 200:
                raise ReferenceFeedUnavailable("Twelve Data reference request was not successful.")
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise ReferenceFeedUnavailable(
            "Twelve Data reference request failed (HTTP {}).".format(error.code)
        ) from None
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ReferenceFeedUnavailable("Twelve Data reference feed is unavailable or returned invalid data.") from None

    if not isinstance(payload, dict) or payload.get("status") == "error":
        raise ReferenceFeedUnavailable("Twelve Data did not return reference candles.")
    meta = payload.get("meta")
    values = payload.get("values")
    if not isinstance(meta, dict) or not isinstance(values, list) or len(values) < 2:
        raise ReferenceFeedUnavailable("Twelve Data returned incomplete reference candle data.")
    returned_symbol = meta.get("symbol")
    if not isinstance(returned_symbol, str) or normalize_forex_pair(returned_symbol) != normalize_forex_pair(symbol):
        raise ReferenceFeedUnavailable("Twelve Data returned a different Forex symbol.")

    candles = []
    for item in values:
        if not isinstance(item, dict):
            raise ReferenceFeedUnavailable("Reference candle data is malformed.")
        prices = {name: item.get(name) for name in ("open", "high", "low", "close")}
        if any(not _finite_positive(value) for value in prices.values()):
            raise ReferenceFeedUnavailable("Reference candle OHLC values are invalid.")
        opening, high, low, close = (float(prices[name]) for name in ("open", "high", "low", "close"))
        if high < max(opening, close, low) or low > min(opening, close, high):
            raise ReferenceFeedUnavailable("Reference candle OHLC values are inconsistent.")
        candles.append({
            "timestamp": _parse_utc_timestamp(item.get("datetime")),
            "open": opening,
            "high": high,
            "low": low,
            "close": close,
        })

    candles.sort(key=lambda candle: candle["timestamp"])
    if any(right["timestamp"] <= left["timestamp"] for left, right in zip(candles, candles[1:])):
        raise ReferenceFeedUnavailable("Reference candle timestamps must be strictly increasing.")
    current = _utc_now() if now is None else now
    if not isinstance(current, datetime) or current.tzinfo is None or current.utcoffset() is None:
        raise ReferenceFeedUnavailable("Reference validation clock must include a timezone.")
    age = (current.astimezone(timezone.utc) - candles[-1]["timestamp"]).total_seconds()
    if not math.isfinite(age) or age < -2 or age > float(max_latest_age_seconds):
        raise ReferenceFeedUnavailable("Latest Forex reference candle is stale or future-dated.")

    return {
        "source": "Twelve Data",
        "source_type": "independent_forex_reference",
        "symbol": returned_symbol,
        "interval": interval,
        "interval_seconds": SUPPORTED_INTERVALS[interval],
        "latest_timestamp": candles[-1]["timestamp"],
        "latest_close": candles[-1]["close"],
        "candles": candles,
        "is_binary_options_feed": False,
        "is_quotex_feed": False,
        "can_confirm_platform_open": False,
        "can_confirm_binary_otc_status": False,
    }


def load_reference_candles_from_environment(**kwargs):
    """Load a reference sample only when a key is configured in the environment."""
    return fetch_reference_candles(api_key=None, **kwargs)
