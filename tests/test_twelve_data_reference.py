import json
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

from twelve_data_reference import (
    ReferenceFeedUnavailable,
    fetch_reference_candles,
)


class _Response:
    status = 200

    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class TwelveDataReferenceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        self.payload = {
            "meta": {"symbol": "EUR/USD", "interval": "1min"},
            "values": [
                {"datetime": "2026-12-10 11:59:00", "open": "1.1", "high": "1.2", "low": "1.0", "close": "1.15"},
                {"datetime": "2026-12-10 11:58:00", "open": "1.0", "high": "1.2", "low": "0.9", "close": "1.1"},
            ],
        }

    def fetch(self, **kwargs):
        with patch("twelve_data_reference.urlopen", return_value=_Response(self.payload)) as mocked:
            result = fetch_reference_candles(
                "test-secret", now=self.now, **kwargs
            )
        return result, mocked

    def test_returns_independent_reference_not_quotex_or_binary_feed(self):
        result, mocked = self.fetch()
        self.assertEqual(result["source_type"], "independent_forex_reference")
        self.assertFalse(result["is_binary_options_feed"])
        self.assertFalse(result["is_quotex_feed"])
        self.assertFalse(result["can_confirm_platform_open"])
        self.assertFalse(result["can_confirm_binary_otc_status"])
        self.assertEqual(result["candles"][0]["timestamp"].minute, 58)
        self.assertIn("apikey=test-secret", mocked.call_args.args[0].full_url)

    def test_missing_api_key_fails_closed(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ReferenceFeedUnavailable, "not configured"):
                fetch_reference_candles(now=self.now)

    def test_otc_symbol_rejected_before_network_call(self):
        with patch("twelve_data_reference.urlopen") as mocked:
            with self.assertRaises(ReferenceFeedUnavailable):
                fetch_reference_candles("test-secret", symbol="EUR/USD-OTC", now=self.now)
            mocked.assert_not_called()

    def test_non_forex_and_malformed_pairs_rejected(self):
        for symbol in ("BTC/USD", "EUR", "EUR/EUR", "EUR/USD-OTC", "EUR/USDX"):
            with self.subTest(symbol=symbol):
                with self.assertRaises(ReferenceFeedUnavailable):
                    fetch_reference_candles("test-secret", symbol=symbol, now=self.now)

    def test_unsupported_interval_and_bad_output_size_rejected(self):
        with self.assertRaises(ReferenceFeedUnavailable):
            fetch_reference_candles("test-secret", interval="30sec", now=self.now)
        with self.assertRaises(ReferenceFeedUnavailable):
            fetch_reference_candles("test-secret", outputsize=1, now=self.now)

    def test_stale_candle_fails_closed(self):
        payload = {"meta": {"symbol": "EUR/USD"}, "values": [
            {"datetime": "2026-12-10 11:50:00", "open": "1", "high": "1.2", "low": "0.9", "close": "1.1"},
            {"datetime": "2026-12-10 11:49:00", "open": "1", "high": "1.2", "low": "0.9", "close": "1.1"},
        ]}
        with patch("twelve_data_reference.urlopen", return_value=_Response(payload)):
            with self.assertRaisesRegex(ReferenceFeedUnavailable, "stale"):
                fetch_reference_candles("test-secret", now=self.now)

    def test_wrong_symbol_and_malformed_ohlc_rejected(self):
        self.payload["meta"]["symbol"] = "GBP/USD"
        with self.assertRaises(ReferenceFeedUnavailable):
            self.fetch()
        self.setUp()
        self.payload["values"][0]["high"] = "0.5"
        with self.assertRaises(ReferenceFeedUnavailable):
            self.fetch()

    def test_provider_error_does_not_expose_api_key(self):
        payload = {"status": "error", "message": "invalid API key"}
        with patch("twelve_data_reference.urlopen", return_value=_Response(payload)):
            with self.assertRaisesRegex(ReferenceFeedUnavailable, "did not return") as caught:
                fetch_reference_candles("super-secret-key", now=self.now)
        self.assertNotIn("super-secret-key", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
