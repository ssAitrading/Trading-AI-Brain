# Multi-platform daily selection

The app presents five supported choices: Quotex, Pocket Option, Binomo,
Olymp Trade, and IQ Option. The user selects one platform for the current
session/day. Only that platform's adapter is loaded; the app does not query
other platforms in the background.

Configure adapters with the `TRADING_AI_LIVE_PROVIDERS` environment variable
as a JSON object. Each key is the exact platform display name and each value is
a Python adapter path in `module:callable` format.

Example (illustrative adapter paths, not included or enabled by default):

```json
{
  "Quotex": "my_feeds.quotex:fetch_snapshot",
  "Pocket Option": "my_feeds.pocket_option:fetch_snapshot",
  "Binomo": "my_feeds.binomo:fetch_snapshot",
  "Olymp Trade": "my_feeds.olymp_trade:fetch_snapshot",
  "IQ Option": "my_feeds.iq_option:fetch_snapshot"
}
```

A missing or broken adapter for the selected platform fails closed. Switching
the selection loads only the newly selected platform's adapter. Every returned
snapshot must pass the strict live non-OTC Binary Options validation in
`market_data.py`.

This selection layer does not itself provide market data, authenticate to a
broker, or establish that any platform exposes a supported API. Actual adapters
must be separately implemented and validated against each platform's permitted
data access method. Until then, the Generate Signal button remains disabled.
