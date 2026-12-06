"""Self-check for the Outages agent. No network, no writes, $0. Uses six real Elia records saved on 6 Dec 2026.
Run: docker compose run --rm --entrypoint python collector -m collector.selftest_outages
"""
import datetime as dt
import json
import os
from pathlib import Path

import psycopg

from . import detect, markets, outages

results = []


def check(name: str, ok: bool, got=None):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


UTC = dt.timezone.utc
raw = json.loads(Path(__file__).with_name("fixtures").joinpath("elia_outages_sample.json").read_text(encoding="utf-8"))
g = outages.parse_generation(raw["ods202"][1], {"Marcinelle Energie (Carsid)": "Fossil Gas"})
check("generation: MW unavailable = installed - available, copied from Elia's fields (413 - 355 = 58)",
      g["installed_mw"] == 413 and g["available_mw"] == 355 and g["unavailable_mw"] == 58, g)
check("generation: forced, active, BE, start/end from the outage times, version, fuel from the unit list",
      not g["planned"] and g["status"] == "active" and g["bidding_zone"] == "BE" and g["version"] == 1
      and g["starts_at"] == dt.datetime(2026, 12, 6, 15, 30, tzinfo=UTC)
      and g["ends_at"] == dt.datetime(2026, 12, 6, 22, 45, tzinfo=UTC) and g["fuel"] == "Fossil Gas", g)
check("generation: the reason is kept as written ('outage'); a link to the exact message",
      g["reason"] == "outage" and g["message_id"] in g["url"], (g["reason"], g["url"]))
check("a reason of '.' is not a reason", outages.parse_generation({**raw["ods202"][0], "outagereason": "."})["reason"] is None)
check("Dismissed -> cancelled", outages.parse_generation({**raw["ods202"][0], "outagestatus": "Dismissed"})["status"]
      == "cancelled")
t = outages.parse_grid(raw["ods203"][1])
check("grid: tie-line to France, cancelled, version 2, no MW invented",
      t["border"] == "FR" and t["status"] == "cancelled" and t["version"] == 2 and t["unavailable_mw"] is None
      and t["asset_type"] == "transmission" and t["asset_detail"] == "Tieline 380 kV", t)
check("grid: an internal line has no border", outages.parse_grid(raw["ods203"][0])["border"] is None)

rows, _ = outages.from_file(str(Path(__file__).with_name("fixtures").joinpath("elia_outages_sample.json")))
s = outages.summary(rows, dt.datetime(2026, 12, 6, 16, 0, tzinfo=UTC))
check("summary at 6 Dec 16:00 UTC: 6 messages, 2 forced, 1 cancelled, 1 active (Marcinelle forced, 58 MW)",
      s["messages"] == 6 and s["forced"] == 2 and s["cancelled"] == 1 and len(s["active_now"]) == 1
      and s["active_now"][0]["unavailable_mw"] == 58, {k: v for k, v in s.items() if k != "active_now"})

C = [(5, "Elia"), (156, "Fluxys Belgium"), (115, "Eustream")]
check("company link only on a whole company name in the unit name",
      outages.link_company("Fluxys Belgium Zeebrugge CHP", C) == (156, "Fluxys Belgium")
      and outages.link_company("Marcinelle Energie (Carsid)", C) is None
      and outages.link_company("Seraing GT3", C) is None, outages.link_company("Fluxys Belgium Zeebrugge CHP", C))

# alerts (pure)
now = dt.datetime(2026, 12, 6, 16, 0, tzinfo=UTC)
base = {"feed": "elia_generation", "message_id": "m1", "version": 1, "asset_name": "Unit A", "company_id": None,
        "fuel": "Nuclear", "zone": "BE", "unavailable_mw": 1000, "installed_mw": 1000,
        "starts_at": now - dt.timedelta(hours=2), "ends_at": now + dt.timedelta(days=3), "planned": False,
        "status": "active", "reason": None, "publisher": "Elia", "url": "u", "source_id": 1,
        "learned_at": now - dt.timedelta(hours=1), "id": 1}
P = {"min_mw": 100, "mw_change": 50, "zones": ["BE"], "max_age_days": 7}
ev = detect.outage_events([base], P, now)
check("a new forced outage of 1000 MW -> outage_new", [e[0] for e in ev] == ["outage_new"], ev)
v2 = {**base, "version": 2, "ends_at": now + dt.timedelta(days=10), "id": 2}
ev = detect.outage_events([base, v2], P, now)
check("version 2 with a later end -> outage_update", [e[0] for e in ev] == ["outage_new", "outage_update"], ev)
v3 = {**v2, "version": 3, "unavailable_mw": 1020, "id": 3}
check("a 20 MW change with the same end is not a major update",
      [e[0] for e in detect.outage_events([base, v2, v3], P, now)] == ["outage_new", "outage_update"])
small = {**base, "message_id": "m2", "unavailable_mw": 58}
check("58 MW (below 100) -> no alert", detect.outage_events([small], P, now) == [])
old = {**base, "message_id": "m3", "ends_at": now - dt.timedelta(hours=1)}
check("an outage that already ended -> no alert", detect.outage_events([old], P, now) == [])
shortened = {**base, "message_id": "m4", "version": 2, "ends_at": now - dt.timedelta(hours=1), "id": 5}
check("an old version that was later shortened to an end in the past -> no alert",
      detect.outage_events([{**base, "message_id": "m4"}, shortened], P, now) == [])
stale = {**base, "message_id": "m5", "learned_at": now, "published_at": now - dt.timedelta(days=60)}
check("first load of a message published 60 days ago -> no 'new' alert (publisher's time counts, not ours)",
      detect.outage_events([stale], P, now) == [])

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
feeds = dict(conn.execute("SELECT key, status FROM outage_feeds").fetchall())
check("feeds: Elia proposed (or active), ENTSO-E waits for its token, Nord Pool and EEX rejected",
      feeds.get("elia_generation") in ("proposed", "active") and feeds.get("entsoe_unavailability") == "waiting_for_token"
      and feeds.get("nordpool_umm") == "rejected" and feeds.get("eex_transparency") == "rejected", feeds)
src = conn.execute("""SELECT status, config ? 'robots_exempt_reason' FROM source_registry
                      WHERE config->>'adapter' = 'elia_outages'""").fetchone()
n = conn.execute("SELECT count(*) FROM outage_events").fetchone()[0]
check(f"nothing stored before approval (source {src[0]}): {n} rows", src[0] == "approved" or n == 0, (src, n))
check("the robots.txt reason is in the proposed config, for the approver to accept", src[1])
ch = detect.outage_new(conn, {**P, "zones": ["BE", "FR", "NL", "DE", "LU"]}) + detect.outage_update(conn, P)
check("the detector reads only approved outage messages", src[0] == "approved" or ch == [], ch)
ctx = markets.outage_context(conn, dt.date(2026, 12, 6))
check("market flag context: outages are labelled context, not a cause",
      all(c["note"] == markets.CONTEXT_NOTE for c in ctx) and (src[0] == "approved" or ctx == []), ctx)
for rule in ("outage_new", "outage_update"):
    check(f"rule {rule} is registered", conn.execute("SELECT 1 FROM change_rules WHERE name = %s", (rule,)).fetchone()
          is not None)
check("the 'outages' topic and watch template exist",
      conn.execute("SELECT count(*) FROM topics WHERE key = 'outages'").fetchone()[0] == 1
      and conn.execute("SELECT count(*) FROM watch_templates WHERE key = 'outages'").fetchone()[0] == 1)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
