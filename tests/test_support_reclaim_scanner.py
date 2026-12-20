import unittest

from scripts.scan_support_reclaim_candidates import Bar, scan_candidates


class SupportReclaimScannerTests(unittest.TestCase):
    def make_bars(self):
        bars = []
        for i in range(18):
            bars.append(Bar(1_800_000_000 + i * 60, 1.015, 1.020, 1.010, 1.015))
        # Confirmed swing low at index 7.
        bars[7] = Bar(bars[7].ts, 1.012, 1.014, 1.000, 1.011)
        # Breakdown, reclaim, confirmation seller candle, then entry candle.
        bars[12] = Bar(bars[12].ts, 1.012, 1.013, 0.998, 0.999)
        bars[13] = Bar(bars[13].ts, 0.999, 1.003, 0.998, 1.002)
        bars[14] = Bar(bars[14].ts, 1.002, 1.003, 1.000, 1.0001)
        bars[15] = Bar(bars[15].ts, 1.0001, 1.002, 1.000, 1.001)
        return bars

    def test_detects_three_candle_sequence_and_marks_proxy_only(self):
        found = scan_candidates(self.make_bars(), "EURUSD", lookback=8)
        self.assertEqual(len(found), 1)
        item = found[0]
        self.assertEqual(item.outcome_proxy, "WIN_PROXY")
        self.assertTrue(item.chart_review_required)
        self.assertFalse(item.quotex_price_verified)
        self.assertFalse(item.payout_known)

    def test_gap_in_sequence_is_excluded(self):
        bars = self.make_bars()
        bars[14] = Bar(bars[14].ts + 60, bars[14].open, bars[14].high,
                       bars[14].low, bars[14].close)
        self.assertEqual(scan_candidates(bars, "EURUSD", lookback=8), [])

    def test_wrong_confirmation_candle_is_excluded(self):
        bars = self.make_bars()
        b = bars[14]
        bars[14] = Bar(b.ts, 1.0001, 1.003, 0.999, 1.002)
        self.assertEqual(scan_candidates(bars, "EURUSD", lookback=8), [])


if __name__ == "__main__":
    unittest.main()
