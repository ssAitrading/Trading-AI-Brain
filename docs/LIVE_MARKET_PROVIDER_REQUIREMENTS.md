# Live Binary Options Market Provider Requirements

## Non-negotiable scope

- Signal scope: live Binary Options on normal Forex currency pairs only.
- Teacher-source ingestion may be explicitly labelled `forex` or `binary_options_live`; Forex-source observations remain pending and are not executable Binary Options rules.
- OTC is prohibited, including symbols whose names contain an OTC marker, at ingestion and signal boundaries.
- No signal when the selected platform/instrument is closed, stale, or unavailable.
- No broker login, private session token, or order execution in the current project.

## Provider acceptance checklist

A market-data provider cannot be accepted merely because it returns OHLC values. Before enabling it, verify:

1. It is an authorised, documented source for the selected platform or explicitly identifies its independent quote source.
2. It can identify the platform and exact instrument.
3. It distinguishes live instruments from OTC instruments and provides an explicit market-open status.
4. It provides fresh timestamped quotes/candles with a documented timezone and candle boundary convention.
5. Its prices are compared against the selected platform's displayed live quotes over a representative observation window; differences and latency are measured.
6. It does not require sharing broker passwords, session cookies, SSIDs, or private authentication tokens.
7. Its terms permit the intended personal use and storage.
8. A provider outage, stale quote, unknown market status, missing symbol, or OTC flag causes the bot to return NO_SIGNAL.

## Supported platform identifiers

- `pocket option`
- `binomo`
- `olymp trade`
- `iq option`

The current code validates these platform labels but does not claim that a working quote adapter exists for any of them. Quotex is intentionally excluded because its published platform restrictions prohibit automated trading software and Pakistan regulatory concerns remain unresolved; no direct or unofficial connector may be used.

## Current implementation

`market_data.py` accepts an injected provider callable and validates the returned snapshot, including timezone-aware, strictly ordered candle timestamps, a fresh latest candle, and an approved 1-, 5-, or 15-minute candle interval. No provider is configured by default. The maximum accepted quote age is currently 10 seconds. The signal engine additionally requires a human-approved live Binary Options strategy with an explicitly parsed non-empty condition and action, checked source excerpt and timestamps, and a positive human-approved expiry in seconds. The evaluator must return the exact same approved expiry, a CALL/PUT direction, and a positive finite entry price; missing or mismatched strategy details return NO_SIGNAL.

`MarketOpenWatcher` emits a transition callback when verified status changes to open. It does not schedule polling or deliver a message by itself. A polling service and an owner-approved notification channel must be connected before automatic notifications can be claimed.

## Activation gate

Do not enable live signals or market-open notifications until the provider, platform/instrument mapping, OTC exclusion, quote comparison, polling cadence, and notification delivery have all passed documented tests.

## Preliminary provider research — December 9, 2026 (superseded; no provider approved)

### Superseded third-party provider research

Earlier OTCharts and generic Forex-feed notes in this document are historical research only. They do not authorize use, connection, comparison, or signal integration with Quotex or any third-party Quotex-labelled feed. No Quotex-related provider is approved. Do not configure OTCharts, scrape a broker page, or use an unofficial adapter as a workaround.

Twelve Data may be used only as an independent Forex reference feed under its own terms and plan limits. It is not a Binary Options quote source, does not establish platform open/OTC status, and must remain disconnected from signal and paper-trade intake unless a separate, reviewed design explicitly authorizes a permitted use.

## Quotex exclusion and current integration decision — December 10, 2026

Quotex is not a selected or supported project platform. It is explicitly excluded from research integration, data access, and signal generation.

The official Quotex platform guide currently lists “using automated trading software or bots” among prohibited actions and warns that violations may lead to restrictions or account suspension. Accordingly, the project must not use reverse-engineered WebSockets, browser automation, scraping, broker credentials, session cookies, or SSIDs to obtain Quotex data. A read-only label does not override the platform's published restriction.

Separately, Pakistan's SECP April 9, 2025 press release explicitly identifies Qxbroker (Quotex) as not authorized to operate in Pakistan and advises the public not to open accounts, deposit funds, or share personal/financial information with it. This warning is a material legal/regulatory risk for the owner and must not be hidden by technical implementation.

Official references:
- Quotex platform guide, Security and Account Restrictions: https://blog.quotex.com/qx-academy/quotex-platform-guide/
- SECP press release, April 9, 2025: https://www.secp.gov.pk/wp-content/uploads/2025/04/Press-Release-SECP-Cautions-Public-Against-Illegal-Offshore-Trading-and-Investment-Platforms-002.pdf

**Decision:** Do not implement or enable a Quotex connector. Keep the live market provider unset and return NO_SIGNAL until a source is demonstrably permitted for the intended use and the applicable regulatory concerns have been independently resolved. Never label generic FX data as a verified Quotex quote feed. The previously described OTCharts option remains unapproved and must not be used as a shortcut around these gates.


## Independent Forex reference source (December 10, 2026)

Twelve Data documents real-time Forex market data and a REST time-series endpoint. Its Basic individual tier advertises real-time Forex data with an 8-credit/minute API quota and 800 API credits/day. Individual plans are for personal/internal use; Basic is not licensed for commercial use. Full WebSocket streaming requires Pro individual or higher; this implementation intentionally uses the REST endpoint and does not require a paid WebSocket plan.

The adapter is an independent reference feed only. It must never be represented as a Quotex quote, a Binary Options market-open status, or evidence that a platform instrument is non-OTC. It is not connected to `market_data`, the signal engine, or paper-trade intake. Manual price comparison and platform/legal clearance remain mandatory.

References:
- https://twelvedata.com/pricing
- https://twelvedata.com/docs/websocket/websocket-getting-started
- https://twelvedata.com/docs/
- https://support.twelvedata.com/en/articles/5332349-commercial-and-personal-usage

Set `TWELVE_DATA_API_KEY` only as a private environment variable or Codespaces secret. Never commit it, put it in screenshots, or paste it into chat. No paid subscription is required or authorized by this code change; check current plan quotas and permissions before upgrading.
