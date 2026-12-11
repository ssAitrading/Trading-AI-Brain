"""Optional live quote-provider adapter loader.

The core app ships with no broker/feed integration enabled. An adapter must be
installed and explicitly configured; missing or broken adapters fail closed.
The adapter callable must return one complete snapshot accepted by market_data.
"""
import importlib
import os


def load_live_provider(spec=None):
    """Load an explicitly configured 'python.module:callable' provider.

    Returns (callable_or_none, status_message). This only loads the adapter;
    market_data validates every returned quote before the app can use it.
    """
    configured = spec if spec is not None else os.environ.get("TRADING_AI_LIVE_PROVIDER", "")
    if not isinstance(configured, str) or not configured.strip():
        return None, "No trusted live quote provider is configured."
    configured = configured.strip()
    if configured.count(":") != 1:
        return None, "Provider setting must use python.module:callable format."
    module_name, callable_name = (part.strip() for part in configured.split(":", 1))
    if not module_name or not callable_name or not all(
        part.isidentifier() for part in module_name.split(".")
    ) or not callable_name.isidentifier():
        return None, "Provider setting contains an invalid module or callable name."
    try:
        module = importlib.import_module(module_name)
        provider = getattr(module, callable_name, None)
    except Exception as error:
        return None, "Configured live quote provider could not be loaded: " + str(error)
    if not callable(provider):
        return None, "Configured live quote provider is not callable."
    return provider, "Live quote provider adapter loaded; live data still requires validation."
