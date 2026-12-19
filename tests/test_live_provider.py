import os
import sys
import types
import unittest
from unittest.mock import patch

from live_provider import load_live_provider


class LiveProviderLoaderTests(unittest.TestCase):
    def test_missing_configuration_disables_provider(self):
        with patch.dict(os.environ, {}, clear=True):
            provider, message = load_live_provider()
        self.assertIsNone(provider)
        self.assertIn("No trusted", message)

    def test_invalid_provider_spec_is_rejected(self):
        for spec in ("", "not-a-module", ":factory", "module:", "module:bad-name"):
            with self.subTest(spec=spec):
                provider, _ = load_live_provider(spec)
                self.assertIsNone(provider)

    def test_configured_callable_is_loaded_without_calling_it(self):
        module = types.ModuleType("test_live_provider_adapter")
        calls = []
        def fetch_snapshot():
            calls.append(True)
            return {"market_type": "binary_options_live"}
        module.fetch_snapshot = fetch_snapshot
        with patch.dict(sys.modules, {"test_live_provider_adapter": module}):
            provider, message = load_live_provider(
                "test_live_provider_adapter:fetch_snapshot"
            )
        self.assertIs(provider, fetch_snapshot)
        self.assertIn("requires validation", message)
        self.assertEqual(calls, [])

    def test_missing_callable_fails_closed(self):
        module = types.ModuleType("test_live_provider_without_callable")
        with patch.dict(sys.modules, {"test_live_provider_without_callable": module}):
            provider, message = load_live_provider(
                "test_live_provider_without_callable:fetch_snapshot"
            )
        self.assertIsNone(provider)
        self.assertIn("not callable", message)

    def test_import_error_fails_closed(self):
        provider, message = load_live_provider(
            "module_that_does_not_exist_for_trading_ai:fetch_snapshot"
        )
        self.assertIsNone(provider)
        self.assertIn("could not be loaded", message)


if __name__ == "__main__":
    unittest.main()
