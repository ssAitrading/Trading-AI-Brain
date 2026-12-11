import unittest
from pathlib import Path


class PrimaryAppControlTests(unittest.TestCase):
    def test_primary_app_uses_one_selected_platform_feed(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("SUPPORTED_PLATFORMS", source)
        self.assertIn('load_selected_platform_provider(selected_platform)', source)
        self.assertIn("get_market_status(provider=live_provider)", source)

    def test_primary_app_wires_timed_signal_session_behind_readiness_gates(self):
        source = Path("main.py").read_text(encoding="utf-8")
        self.assertIn("options=[5, 10, 15]", source)
        self.assertIn("generate_signal_over_window(", source)
        self.assertEqual(source.count('st.header("📡 Generate Signal")'), 1)
        self.assertNotIn("disabled=True", source)
        self.assertIn('market_status.get("market_open") is True', source)
        self.assertIn("callable(live_provider)", source)
        self.assertIn("callable(signal_evaluator)", source)
        self.assertIn("selected_strategy_index is not None", source)
        self.assertIn("disabled=not signal_controls_ready", source)
        self.assertIn("Manual decision only; no order was placed.", source)


if __name__ == "__main__":
    unittest.main()
