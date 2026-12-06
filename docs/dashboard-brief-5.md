# Dashboard brief 5: sources, refresh and self-check overview

For the agent building `web/`. The same rules as briefs 2-4 apply. The **Sources agent** (1 of 4: Sources, Topics, Companies, Markets) checks every approved source daily, with no model and at $0. Show its results on the Sources screen. They also answer the challenge brief's "daily run cost / hosting" question.

## Endpoints (new, additive)

**`GET /sources/health`** (`read`):
```json
{"checked_at": "2026-12-06T11:56:33Z", "counts": {"ok": 4, "proposed": 2, "disabled": 1},
 "sources": [{"registry_id": 7, "name": "ACER news (RSS)", "publisher": "ACER", "type": "rss",
   "registry_status": "approved", "schedule": "daily", "start_url": "https://www.acer.europa.eu/rss.xml",
   "status": "ok", "reasons": ["collected 20 h ago (daily); 10 new items in 7 days, 10 stored, newest from 27 Nov 2026"],
   "checked_at": "...", "last_run_at": "...", "last_run_status": "ok", "last_ok_at": "...", "failures_in_row": 0,
   "runs_7d": 2, "new_items_7d": 10, "items_total": 10, "newest_item_at": "2026-11-27T10:35:00Z",
   "probe": {"url": "...", "robots": "allowed", "http": 200, "items": 10}, "robots": "allowed", "terms_changed": null}]}
```
- `status` is one of `ok`, `stale`, `failing`, `blocked`. It is `null` for sources that aren't approved; for those, show their `registry_status`.
- `reasons[0]` is the main reason, in plain words. Show it as the row's subtitle.

**`GET /sources/{id}/health?limit=30`**: that source's check history, newest first, with the same fields plus `terms_links`.

**`GET /costs/daily?days=14`** (`read`):
```json
{"daily_budget_usd": 0.5,
 "days": [{"day": "2026-12-06", "cost_usd": 0.0348,
           "by_job": [{"job": "verifier", "calls": 27, "runs": 27, "cost_usd": 0.0253}, ...],
           "collector": {"ok": 1, "errors": 0, "refused": 0, "new_items": 12}}],
 "note": "Collection, change detection, resolver rules and the Sources agent cost $0 (no model)."}
```

## Screen: Sources → "Health" tab (the default tab for approvers and admins)

1. **Top row of 4 tiles:** OK / Stale / Failing / Blocked counts, plus "last self-check: 12 min ago".
2. **Table, one row per source:**
   - a status badge (ok green, stale amber, failing red, blocked dark red)
   - name, publisher and schedule
   - "collected X ago", "new in 7 days", "stored", "newest item"
   - a live-check icon: HTTP code + items found; robots allowed / exempt
   Click a row → `/sources/{id}` with a **Health** section: a timeline of past checks, coloured by status.
3. **Waiting and off sources** (proposed / rejected / disabled) go in a grey group below, with no health shown.
4. **"Daily run cost" card:**
   - a bar per day over 14 days, stacked by `job`, with a line at `daily_budget_usd`
   - under it, collector runs and new items per day
   - always show the note: collecting and checking are free.
5. **Alerts:** a source that turns stale / failing / blocked becomes a feed alert (rule `source_health`). It goes only to approvers' and admins' "Source health" watch. In the feed, link it to `/sources/{baseline.registry_id}`; from `GET /changes/{id}`, the registry id is in the summary text ("Source 12 …").
