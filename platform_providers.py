"""Per-platform live provider selection for the multi-platform Binary Options app.

Each supported platform has an independent adapter setting. The UI selects one
platform per session; only that platform's provider is loaded and queried.
"""
import json
import os

from live_provider import load_live_provider

SUPPORTED_PLATFORMS = (
    "Pocket Option",
    "Binomo",
    "Olymp Trade",
    "IQ Option",
)


def load_selected_platform_provider(platform, config=None):
    """Load only the adapter mapped to the selected supported platform.

    Configuration is JSON mapping platform display names to
    'python.module:callable'. Example:
    {"Pocket Option":"feeds.pocket_option:fetch","Binomo":"feeds.binomo:fetch"}
    """
    if isinstance(platform, str) and platform.casefold().strip() == "quotex":
        return None, ("Quotex integration is disabled: platform terms prohibit automated trading software "
                      "and Pakistan regulatory concerns remain unresolved. No workaround or unofficial adapter is permitted.")
    if platform not in SUPPORTED_PLATFORMS:
        return None, "Unsupported platform selection."
    if config is None:
        raw = os.environ.get("TRADING_AI_LIVE_PROVIDERS", "")
        if not raw.strip():
            return None, "No platform-specific live feed adapters are configured."
        try:
            config = json.loads(raw)
        except (TypeError, ValueError):
            return None, "Platform provider settings must be valid JSON."
    if not isinstance(config, dict):
        return None, "Platform provider settings must be a JSON object."
    unknown = set(config) - set(SUPPORTED_PLATFORMS)
    if unknown:
        return None, "Provider settings contain unsupported platform names."
    spec = config.get(platform)
    if not isinstance(spec, str) or not spec.strip():
        return None, f"No live feed adapter is configured for {platform}."
    provider, message = load_live_provider(spec)
    if provider is None:
        return None, f"{platform}: {message}"

    def selected_platform_provider():
        snapshot = provider()
        if not isinstance(snapshot, dict):
            return snapshot
        reported_platform = snapshot.get("platform")
        if (not isinstance(reported_platform, str)
                or reported_platform.casefold().strip() != platform.casefold()):
            raise ValueError(
                f"Selected platform is {platform}, but the feed reported "
                f"{reported_platform!r}."
            )
        return snapshot

    return selected_platform_provider, f"{platform}: {message}"
