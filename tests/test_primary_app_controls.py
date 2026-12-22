import unittest
from pathlib import Path


class PrimaryAppControlTests(unittest.TestCase):
    def test_primary_app_uses_one_selected_platform_feed(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("SUPPORTED_PLATFORMS", source)
        self.assertIn('load_selected_platform_provider(selected_platform)', source)
        self.assertIn("get_market_status(provider=live_provider)", source)

    def test_forex_observations_are_labelled_pending_not_excluded(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("Forex source observation — pending review only", source)
        self.assertIn("Live Forex source — pending cross-market review", source)
        self.assertNotIn("Legacy Forex — excluded", source)

    def test_primary_app_exposes_timed_signal_choices_but_keeps_generation_locked(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("options=[5, 10, 15]", source)
        self.assertIn('"Generate Signal"', source)
        self.assertIn("signal_generation_locked", source)
        self.assertIn("disabled=signal_generation_locked", source)
        self.assertIn("No simulated signals are generated", source)


if __name__ == "__main__":
    unittest.main()
