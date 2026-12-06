# Dashboard brief 4: charts in answers

For the agent building `web/`. The same rules as briefs 2 and 3 apply: only the API, types from `/openapi.json`, nothing invented, and no secrets in the browser. Domen chose "chart data plus spec, the app draws it". The API sends the points, the chart type and the sources; the app draws an interactive chart. ★ Use **Recharts**: it is React-native and works on the server-rendered pages already in place.

## Where charts come from
- `POST /ask` responses now also hold **`blocks`** (additive; the old fields stay):
  `[{type:"chart", ...}, {type:"text", markdown, sentences, removed}, {type:"table", ...}]`.
  Render the blocks in order. With no chart, there is just one text block.
- `GET /charts/{id}` returns the same chart block (for links, sharing and reload).
- `chart_ids` in the `/ask` response lists the charts made in that run.

## Chart block
```json
{"type": "chart", "id": 9,
 "spec": {"chart_type": "daily_bars", "series": ["imbalance_price"], "labels": {"imbalance_price": "Imbalance price"},
          "start": "2026-11-30", "end": "2026-12-04", "aggregation": "day", "title": "Imbalance price, 30 Nov - 04 Dec 2026",
          "x": {"field": "t", "unit": "UTC"}, "y": [{"series": "imbalance_price", "unit": "EUR/MWh", "axis": "left"}],
          "timezone": "UTC"},
 "data": {"imbalance_price": [{"t": "2026-11-30", "value": 217.47, "n": 96, "min": 161.797, "min_claim_id": 1505,
                               "max": 292.167, "max_claim_id": 1257, "source_ids": [5], "learned_at": "..."}]},
 "markers": [{"kind": "alert", "rule": "price_spike", "severity": "major", "from": "2026-12-03T04:00:00+00:00",
              "to": "2026-12-03T08:30:00+00:00", "label": "Imbalance price spike: peak 700 EUR/MWh at 2026-12-03 07:45 UTC; ...",
              "change_id": 56, "claim_ids": [453, 469, "..."], "source_ids": [3]},
             {"kind": "document", "from": "2026-11-27T10:35:00+00:00", "to": null, "publisher": "ACER",
              "label": "ACER: Getting authorised to report REMIT data: ...", "url": "https://www.acer.europa.eu/news/...",
              "source_ids": [8]}],
 "sources": [{"id": 2, "publisher": "Elia", "url": "https://opendata.elia.be/...", "title": null, "published_at": null,
              "fetched_at": "2026-12-05T10:02:17+00:00"}],
 "summary": {"imbalance_price": {"label": "Imbalance price", "unit": "EUR/MWh", "points": 476,
             "min": -1000.0, "min_at": "2026-12-04T04:45:00+00:00", "min_claim_id": 849,
             "max": 780.8, "max_at": "2026-12-03T14:15:00+00:00", "max_claim_id": 617,
             "avg": 272.92, "source_ids": [2, 3, 4, 5, 6]}}}
```

### Data shape per `chart_type`

| chart_type | `data[series]` | Draw as |
|---|---|---|
| `line`, aggregation `quarter_hour` | `[{t, value, unit, claim_id, source_id, published_at, learned_at}]` | LineChart, x = `t` |
| `line`, aggregation `hour` | `[{t, value (avg), n, min, max, min_claim_id, max_claim_id, source_ids, learned_at}]` | LineChart; optional min-max band |
| `daily_bars` | same as hour, one row per day (`t` = YYYY-MM-DD) | BarChart (avg), with a min-max whisker |
| `distribution` | `[{from, to, count, claim_ids[]}]` | BarChart, x = range `from`-`to` |
| `day_comparison` | `{ "2026-12-02": [{time_of_day "07:45", value, claim_id, ...}], "2026-12-03": [...] }` | one line per day, x = `time_of_day` |

**Two series:** `spec.y[i].axis` is `left` or `right`, for example price in EUR/MWh on the left and imbalance in MW on the right.

## Rules for drawing
- **Hover a point:** show its value, unit, UTC time, and "Elia · published … · learned …". Clicking it opens the source URL (`sources[]` by `source_id`). Every point traces back to a `claim_id`.
- **Markers:**
  - `alert` = a shaded span from `from` to `to`, colour by `severity`, with the label on hover. Click it → `/changes/{change_id}` (brief 2).
  - `document` = a small flag on the x-axis that links to `url`. Markers outside the plotted range: skip them.
- **Times:** all times are UTC. Label the axis "UTC".
- **Title** = `spec.title`. Under the chart, show source chips (publisher + fetched date) for `sources[]`.
- **Caption:** the text block under the chart is the checked caption. Render it with `<VerifiedSentence>`, the same as Ask. Its numbers were checked against the chart's claims, and the verifier read them.
- **Table:** the table block (`columns`, `rows`) goes under the caption, collapsed by default ("Show the numbers"). Rows carry `min_claim_id` / `max_claim_id` for links.
- **Empty states:**
  - The data covers 30 Nov - 4 Dec 2026. If the agent says "no approved data for …", show that text.
  - A 429 means the daily budget is used up.
- **Phone:** the chart full width, the legend under it, markers as a list under the chart.

## Starter chart questions (put them as chips on Ask)
- "Show me a chart of the imbalance price on 3 December."
- "Plot the daily average imbalance price from 30 November to 4 December as bars."
- "Chart the imbalance price together with the system imbalance on 3 December."
- "How were the system imbalance values distributed between 30 November and 4 December?"
- "Compare the imbalance price on 2 and 3 December by time of day."

Later (not now): a PNG version of the same chart for Teams/WhatsApp.
