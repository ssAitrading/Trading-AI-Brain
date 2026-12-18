import unittest
from unittest.mock import patch
from platform_providers import SUPPORTED_PLATFORMS,load_selected_platform_provider

class PlatformProviderSelectionTests(unittest.TestCase):
 def test_supported_platforms_are_available(self):
  self.assertEqual(len(SUPPORTED_PLATFORMS),4); self.assertNotIn("Quotex",SUPPORTED_PLATFORMS); self.assertIn("Pocket Option",SUPPORTED_PLATFORMS)
 def test_quotex_provider_is_blocked_even_if_configured(self):
  with patch("platform_providers.load_live_provider") as loader:
   provider,message=load_selected_platform_provider("Quotex",{"Quotex":"feeds.quotex:fetch"})
  self.assertIsNone(provider); self.assertIn("disabled",message); loader.assert_not_called()
 def test_other_selected_platform_adapter_is_loaded(self):
  with patch("platform_providers.load_live_provider") as loader:
   loader.return_value=(lambda:{}, "loaded"); provider,message=load_selected_platform_provider("Binomo",{"Binomo":"test_binomo_adapter:fetch"})
  self.assertTrue(callable(provider)); loader.assert_called_once_with("test_binomo_adapter:fetch")
 def test_selected_provider_rejects_other_platform(self):
  with patch("platform_providers.load_live_provider") as loader:
   loader.return_value=(lambda:{"platform":"Pocket Option"}, "loaded"); provider,_=load_selected_platform_provider("Binomo",{"Binomo":"adapter:fetch"})
  with self.assertRaisesRegex(ValueError,"Selected platform is Binomo"): provider()
 def test_missing_and_invalid_provider_config_fails_closed(self):
  provider,_=load_selected_platform_provider("IQ Option",{}); self.assertIsNone(provider)
  with patch.dict("os.environ",{"TRADING_AI_LIVE_PROVIDERS":"not-json"}):
   provider,message=load_selected_platform_provider("Binomo")
  self.assertIsNone(provider); self.assertIn("valid JSON",message)
 def test_unknown_platform_keys_rejected(self):
  provider,message=load_selected_platform_provider("Binomo",{"Binomo":"a:b","Other":"c:d"})
  self.assertIsNone(provider); self.assertIn("unsupported platform",message)

if __name__=="__main__": unittest.main()
