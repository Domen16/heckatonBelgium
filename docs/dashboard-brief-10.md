# Dashboard brief 10: outages (REMIT unavailability)

For the agent building `web/`. The same rules as briefs 2-9 apply. The **Outages agent** is plain code with no model ($0). It stores every version of each outage message from the publisher, with the publisher's own MW, dates and planned/forced status. Nothing is guessed.

**State today:** the Elia outage source (registry id 46) is **proposed**. Until Domen approves it, the Outages tab and `GET /outages` are empty, and each shows why. Show that note; never show demo outages.

## Endpoints (new, additive)

**`GET /outages?zone=BE&active=true&unplanned=true&at=2026-12-06T16:00:00Z&limit=100`** (`read`)
```json
{"count": 1,
 "outages": [{"id": 12, "feed": "elia_generation", "message_id": "d4ec4299-...", "version": 1, "versions": 1,
              "state": "active", "publisher": "Elia", "asset_name": "Marcinelle Energie (Carsid)",
              "asset_eic": "22WMARCIN150179H", "asset_type": "generation", "asset_detail": null,
              "company_id": null, "company_name": null, "fuel": "Fossil Gas", "bidding_zone": "BE", "border": null,
              "installed_mw": 413, "unavailable_mw": 58, "available_mw": 355,
              "starts_at": "2026-12-06T15:30:00Z", "ends_at": "2026-12-06T22:45:00Z", "planned": false,
              "reason": "outage", "url": "https://opendata.elia.be/api/explore/v2.1/catalog/datasets/ods202/records?where=mrid%3D%22d4ec...%22",
              "published_at": "2026-12-06T15:25:08Z", "learned_at": "...", "source_id": 900}],
 "feeds": [{"key": "elia_generation", "status": "proposed", "note": "Proposed source; collected once Domen approves it."},
           {"key": "entsoe_unavailability", "status": "waiting_for_token", "note": "Missing credential: ..."},
           {"key": "nordpool_umm", "status": "rejected", "note": "Not proposed: ... terms ..."}],
 "note": "Times are UTC. Empty until an outage source is approved; see feeds for what waits and why."}
```
(The example values are the saved real Elia record used in the dry run; ids are illustrative.)
- `state`: `active` (first version), `updated` (a later version replaced earlier ones; `versions` says how many), `cancelled`.
- `planned: false` means forced / unplanned. `unavailable_mw` is installed minus available, both from Elia's fields. Grid elements (`asset_type: transmission`) have no MW: show the element and `border` (FR, NL, DE, LU, GB for tie-lines).
- `feeds`: show these on a small "Sources" line under the list: what is live, what waits (ENTSO-E needs its token) and what was not used and why.

**`GET /intel/cards?category=outages`**: the same card format as brief 9 (a 6th tab, "Outages", between Infrastructure and Summary).
- Title "Marcinelle Energie (Carsid): forced outage"; headline "58 MW unavailable".
- Text: "BE, Fossil Gas. 06 Dec 15:30 to 06 Dec 2026 22:45 UTC of 413 MW installed. Reason: outage."
- `severity`: forced ≥ 500 MW is `major`, forced ≥ 100 MW is `notable`, and planned or small outages are `info`.
- `kind`: `outage_forced` / `outage_planned`. `ref`: `outage_id`, `message_id`, `version`, `zone`, `active`.
- Order: active now first (forced before planned, largest MW first), then coming, then those that ended in the last 2 days.

`GET /intel/categories` now has 6 tabs; outages has the note "Empty until the Elia outage source is approved ...".

## Where outages also appear

- **Market flags**: a flag's `context` can hold `{"type": "outage", "what": "forced outage X (BE), 450 MW unavailable, ...", "note": "same day; context only, not a cause"}`. Show it with the same "on the same day" wording as news, never as a cause.
- **Company timeline** (`GET /companies/{id}/timeline`): items with `type: "outage"` when a unit is linked to a company. Elia's data does not name owners, so this happens only when a known company name is in the unit name.
- **Alerts / feed**: rules `outage_new` (a new forced outage ≥ 100 MW in BE or a neighbour) and `outage_update` (the end moves later or the MW changes by 50 or more). The watch template is `outages`, and watches can filter by topic key `outages`.
- **Ask**: questions like "Which outages were active in Belgium on 6 December?" go to the new `outages_active` tool. Answers cite `[source:ID]`.

## Design note

Use one row per outage. Put the MW large on the left. Show unit, fuel and zone in the middle, and a thin bar from start to end with a "now" marker on the right. Use a red dot only for forced outages ≥ 100 MW. Planned outages are grey. Cancelled messages are hidden by default, with a "show cancelled" toggle. Add a version badge ("v3") when a message was updated, with a tooltip showing the old end time.
