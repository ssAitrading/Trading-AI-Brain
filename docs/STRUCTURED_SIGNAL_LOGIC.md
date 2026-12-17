# Structured teacher-rule signal logic

The built-in evaluator is deterministic and does not parse teacher free text.
A strategy can use it only after its structured logic has been added to the
strategy record and explicitly reviewed/approved by a human. The signal approval
record must include `structured_logic_reviewed: true` in addition to the
source excerpt, entry conditions, expiry, and chart-frame review attestations.

Supported schema:

```json
{
  "signal_logic": {
    "version": 1,
    "direction": "CALL",
    "conditions": [
      {
        "left": "latest.close",
        "operator": "gt",
        "right": {"field": "previous.high"}
      },
      {
        "left": "latest.low",
        "operator": "gte",
        "right": 1.2345
      }
    ]
  }
}
```

Allowed candle references are `latest.open/high/low/close` and
`previous.open/high/low/close`. Allowed operators are `gt`, `gte`, `lt`,
`lte`, and `eq`. A right-hand operand is either one allowed candle reference
or a positive finite numeric constant. Signal approval requires 1–5 explicit
conditions; missing, malformed, or unsupported conditions are rejected by the
approval API and the final signal gate. The current approval screen exposes one
field-to-field OHLC comparison at a time. All saved conditions must pass. The
direction must be explicitly CALL or PUT and the strategy expiry must be
approved.

This is an initial narrow evaluator, not a claim that all teacher concepts are
implemented. It does not yet evaluate support/resistance zones, retests,
multi-candle confirmation patterns, wick-size rules, or other unsupported
logic. Such records must remain ineligible for signal generation until their
logic is separately modeled, tested, and reviewed. Unsupported conditions
always return NO TRADE. Free-text condition/action fields are never interpreted.
