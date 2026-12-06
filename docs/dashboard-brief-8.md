# Dashboard brief 8: markets, daily statistics and flags

For the agent building `web/`. The same rules as briefs 2-7 apply. The **Markets agent** (4 of 4: Sources, Topics, Companies, Markets) is plain code with no model, so it costs $0. It:
- keeps a registry of market series;
- computes daily statistics per series;
- flags unusual, volatile or calm days by comparing each day with the series' own recent days.

Same-day topic events and documents are attached as **context**. Always show them as "on the same day", never as a cause.

## Endpoints (new, additive, all `read`)

**`GET /markets`**: the series registry.
```json
[{"key": "imbalance_price", "name": "Imbalance price", "provider": "elia", "dataset": "ods134", "unit": "EUR/MWh",
  "status": "active", "status_note": null, "products": ["imbalance"], "topic_key": "balancing",
  "latest": {"day": "2026-12-05", "points": 92, "min": 178.87, "max": 432, "mean": 302.68, "p50": 308.15, "complete": false},
  "flags_30d": 4},
 {"key": "afrr_activated_volume", "status": "needs_source", "status_note": "Not in an approved dataset yet ...", "latest": null},
 {"key": "entsoe_be_day_ahead_price", "provider": "entsoe", "status": "waiting_for_token", "status_note": "Slot ready: ..."}]
```
`status` is one of:
- `active` (live);
- `needs_source` (an Elia dataset must be onboarded and approved first);
- `waiting_for_token` (ENTSO-E: needs the API token in the key vault).

**`GET /markets/{series}/stats?from=2026-12-01&to=2026-12-05&days=14`**: one row per UTC day, newest first.
```json
{"key": "imbalance_price", "name": "Imbalance price", "unit": "EUR/MWh", "status": "active",
 "days": [{"day": "2026-12-04", "points": 96, "complete": true, "min": -1000, "max": 500, "mean": 316.67, "stddev": 155.12,
           "p05": 212.47, "p25": 266.17, "p50": 311.1, "p75": 400.77, "p95": 447.52,
           "min_claim_id": 849, "min_at": "2026-12-04T04:45:00Z", "max_claim_id": 877, "max_at": "2026-12-04T06:30:00Z",
           "source_ids": [4, 70],
           "flags": [{"id": 3, "flag": "low_anomaly", "severity": "major", "value": -1000,
                      "reason": "lowest value -1000 at 04:45 UTC is 22.4 robust deviations from the median 224.591 of the 4 days before, and beyond their minimum 50",
                      "baseline": {"median": 224.59, "robust_spread": 54.61, "window_days": 4, "deviations": 22.4},
                      "claim_ids": [849], "source_ids": [4],
                      "context": [{"type": "topic_event", "what": "...", "publisher": "ACER", "url": "...", "ref": "doc:134",
                                   "note": "same day; context only, not a cause"}]}]}],
 "note": "Days are UTC. Context items happened on the same day; that does not mean they caused anything."}
```
- A series that isn't active returns `days: []` and the `note`.
- An unknown series gives 404; a bad date gives 422.
- `flag` is one of:
  - `high_anomaly` / `low_anomaly`: the day's peak (or low) is far outside the recent days and beyond their extreme. Notable, or major when very far.
  - `volatile` / `calm`: the spread is at least 2x / at most 0.5x the usual. Info.
  - `long` / `short`: system imbalance only. Info.

**Alerts:** rules `market_anomaly` and `market_regime`. They appear in the feed and in `GET /changes`. The summary already includes any context, labelled as context.

## Screens

1. **Markets screen (new nav item):**
   - One card per series. Show the latest day's median with a min–max bar, a flag badge if the last 30 days have flags, and the status.
   - Grey cards for `needs_source` / `waiting_for_token`, with `status_note`, e.g. "ENTSO-E: waiting for the API token".
2. **Series page:**
   - **Daily range chart:** one candle per day. The thin line runs min → max, the box p25 → p75, and a tick marks p50; draw a dot for the mean. Draw p05 / p95 as small whiskers if there is room.
   - **Flags on the chart:** red triangles for anomalies (on the min or max), an amber background band for volatile days, a light-blue band for calm days.
   - **Click a day:** a side panel with the statistics table, each flag's `reason` in plain words, and links:
     - min / max → the claim (it shows the quarter-hour);
     - the fetch → `source_ids`.
   - **Context box:** title it "Same day (context, not a cause)" and list `context` items with links. If it is empty, say "No news on file for this day".
3. **Feed:** `market_anomaly` cards get the series name and a small sparkline of that day (use `GET /markets/{series}/stats` plus the chart endpoint if you want quarter-hours).
4. **Watches:** the rules list gains `market_anomaly` and `market_regime`. Products (`imbalance`, `aFRR`, `mFRR`) and topics (`balancing`) filter them as usual.

Days are UTC everywhere here. Write "UTC" next to dates and times.
