# Multi-platform daily selection

The app currently exposes four selectable Binary Options platform identifiers:
Pocket Option, Binomo, Olymp Trade, and IQ Option. The user selects one
platform for the current session/day. Only that platform's adapter is loaded;
the app does not query other platforms in the background.

**Quotex is not currently supported or selectable.** The repository's compliance
review records platform restrictions on automated software and a Pakistan
regulatory warning. Do not add a Quotex adapter, scrape its pages, reverse
engineer private endpoints, or use an unofficial workaround. Reconsideration
requires current written permission for the exact intended read-only use and
independent clearance of the applicable regulatory position. This restriction
does not change the product category: Trading AI Brain remains a Binary
Options signal system, not a Forex-trading bot.

Configure adapters with the `TRADING_AI_LIVE_PROVIDERS` environment variable
as a JSON object. Each key is the exact supported platform display name and
each value is a Python adapter path in `module:callable` format.

Illustrative configuration (adapter modules are not included or enabled by
default):

```json
{
  "Pocket Option": "my_feeds.pocket_option:fetch_snapshot",
  "Binomo": "my_feeds.binomo:fetch_snapshot",
  "Olymp Trade": "my_feeds.olymp_trade:fetch_snapshot",
  "IQ Option": "my_feeds.iq_option:fetch_snapshot"
}
```

A missing or broken adapter for the selected platform fails closed. Switching
the selection loads only the newly selected platform's adapter. Every returned
snapshot must pass the strict live, non-OTC Binary Options validation in
`market_data.py`, and the underlying instrument must be a normal Forex
currency pair.

This selection layer does not itself provide market data, authenticate to a
broker, or establish that any platform exposes a permitted API. Actual adapters
must be separately implemented and validated against each platform's allowed
data-access method. Until a trusted compatible provider and approved strategy
are available and end-to-end tests pass, the Generate Signal button remains
disabled. The system never places broker orders.
