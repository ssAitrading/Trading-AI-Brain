import unittest

from lesson_job_runner import _normalize_market_type


class MarketTypeGuardTests(unittest.TestCase):
    def test_live_binary_options_is_case_and_whitespace_tolerant(self):
        self.assertEqual(_normalize_market_type(" Binary_Options_Live "), "binary_options_live")

    def test_unspecified_market_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Live Forex or Live Binary Options"):
            _normalize_market_type(None)

    def test_otc_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "OTC is disabled"):
            _normalize_market_type("otc")

    def test_forex_is_supported_as_explicit_teacher_source(self):
        self.assertEqual(_normalize_market_type(" Forex "), "forex")

    def test_upload_processing_api_requires_explicit_market_type(self):
        import ast
        with open("upload_server.py", encoding="utf-8") as source_file:
            tree = ast.parse(source_file.read(), filename="upload_server.py")
        endpoint = next(node for node in tree.body
                        if isinstance(node, ast.AsyncFunctionDef) and node.name == "process_video")
        argument_names = [argument.arg for argument in endpoint.args.args]
        market_index = argument_names.index("market_type")
        first_default_index = len(argument_names) - len(endpoint.args.defaults)
        self.assertLess(market_index, first_default_index)

    def test_other_markets_are_rejected(self):
        for value in ("crypto", "stocks", "otc", "", 123, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    _normalize_market_type(value)


if __name__ == "__main__":
    unittest.main()
