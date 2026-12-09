import json
import unittest
from unittest.mock import patch

from platform_providers import SUPPORTED_PLATFORMS, load_selected_platform_provider


class PlatformProviderSelectionTests(unittest.TestCase):
    def test_supported_platforms_are_available(self):
        self.assertEqual(len(SUPPORTED_PLATFORMS), 5)
        self.assertIn("Quotex", SUPPORTED_PLATFORMS)
        self.assertIn("Pocket Option", SUPPORTED_PLATFORMS)

    def test_only_selected_platform_adapter_is_loaded(self):
        config = {
            "Quotex": "test_quotex_adapter:fetch",
            "Binomo": "test_binomo_adapter:fetch",
        }
        with patch("platform_providers.load_live_provider") as loader:
            loader.return_value = (lambda: {}, "loaded")
            provider, message = load_selected_platform_provider("Quotex", config)
        self.assertTrue(callable(provider))
        loader.assert_called_once_with("test_quotex_adapter:fetch")
        self.assertIn("Quotex", message)

    def test_selected_provider_rejects_snapshot_from_another_platform(self):
        config = {"Quotex": "test_quotex_adapter:fetch"}
        wrong_platform_snapshot = {
            "platform": "Pocket Option",
            "market_type": "binary_options_live",
            "is_otc": False,
        }
        with patch("platform_providers.load_live_provider") as loader:
            loader.return_value = (lambda: wrong_platform_snapshot, "loaded")
            provider, _ = load_selected_platform_provider("Quotex", config)
        with self.assertRaisesRegex(ValueError, "Selected platform is Quotex"):
            provider()

    def test_missing_selected_platform_adapter_fails_closed(self):
        provider, message = load_selected_platform_provider("IQ Option", {
            "Quotex": "feeds.quotex:fetch"
        })
        self.assertIsNone(provider)
        self.assertIn("IQ Option", message)

    def test_unsupported_platform_is_rejected(self):
        provider, message = load_selected_platform_provider("Any Broker", {})
        self.assertIsNone(provider)
        self.assertIn("Unsupported", message)

    def test_invalid_json_configuration_fails_closed(self):
        with patch.dict("os.environ", {"TRADING_AI_LIVE_PROVIDERS": "not-json"}):
            provider, message = load_selected_platform_provider("Quotex")
        self.assertIsNone(provider)
        self.assertIn("valid JSON", message)

    def test_unknown_platform_keys_rejected(self):
        provider, message = load_selected_platform_provider("Quotex", {
            "Quotex": "feeds.quotex:fetch",
            "Other": "feeds.other:fetch",
        })
        self.assertIsNone(provider)
        self.assertIn("unsupported platform", message)


if __name__ == "__main__":
    unittest.main()
