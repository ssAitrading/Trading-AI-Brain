import unittest

from lesson_job_runner import _normalize_market_type


class MarketTypeGuardTests(unittest.TestCase):
    def test_unspecified_market_remains_allowed(self):
        self.assertIsNone(_normalize_market_type(None))

    def test_normal_forex_is_case_and_whitespace_tolerant(self):
        self.assertEqual(_normalize_market_type(" Forex "), "forex")

    def test_otc_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "OTC is disabled"):
            _normalize_market_type("otc")

    def test_other_markets_are_rejected(self):
        for value in ("crypto", "stocks", "", 123, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    _normalize_market_type(value)


if __name__ == "__main__":
    unittest.main()
