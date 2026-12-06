"""The Outages agent: REMIT unavailability of generation units and grid elements. Plain code, no model, $0.

Source (proposed; Domen approves): Elia Open Data, Opendatasoft Explore API v2.1, no key.
  ods202  unavailabilities of technical units (generation above 100 MW), planned and forced, with versions
  ods203  unavailability of grid components 380/220 kV (internal lines, tie-lines, phase shifters)
  ods179  the list of technical units with their fuel type (only used to look up a unit's fuel)
A registry source of type 'custom' with config {"adapter": "elia_outages", "datasets": [...], "days_back": 14}.

Every message version is stored once (feed, message id, version): a later version is a new row, nothing is
overwritten. MW, dates, planned/forced and status are copied from the publisher's own fields; nothing is guessed.
A unit's company is linked only when a known company's name is in the unit name (resolver rules); otherwise it
stays empty (Elia's datasets do not name the owner).

  python -m collector outages dry-run <registry id> [--show N]      what WOULD be stored (no writes)
  python -m collector outages active [--zone BE] [--at 2026-12-06]  active outages, from the database
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys

BASE = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
PAGE = 100
ZONES = ("BE", "FR", "NL", "DE", "LU")
BORDER = {"France": "FR", "Netherlands": "NL", "Germany": "DE", "Luxembourg": "LU", "Great Britain": "GB",
          "United Kingdom": "GB"}


def _ts(v) -> dt.datetime | None:
    return dt.datetime.fromisoformat(v) if v else None


def _num(v):
    return float(v) if isinstance(v, (int, float)) else None


def parse_generation(r: dict, fuel: dict[str, str] | None = None) -> dict:
    """One ods202 record -> an outage_events row (without source / company). Pure."""
    pmax, avail = _num(r.get("technicalpmax")), _num(r.get("availablepowerduringoutage"))
    reason = (r.get("outagereason") or "").strip()
    return {"feed": "elia_generation", "message_id": r["mrid"], "version": int(r.get("version") or 1),
            "publisher": "Elia", "asset_name": r["productionunitname"], "asset_eic": r.get("uniteic"),
            "asset_type": "generation", "asset_detail": None,
            "fuel": (fuel or {}).get(r["productionunitname"]), "bidding_zone": "BE", "border": None,
            "installed_mw": pmax, "available_mw": avail,
            "unavailable_mw": round(pmax - avail, 3) if pmax is not None and avail is not None else None,
            "starts_at": _ts(r.get("startoutagetstime") or r.get("startdatetime")),
            "ends_at": _ts(r.get("endoutagetstime") or r.get("enddatetime")),
            "planned": (r.get("type") or "").lower() == "planned",
            "reason": reason if len(reason) > 1 else None,           # '.' is not a reason
            "status": "cancelled" if (r.get("outagestatus") or "").lower() in ("dismissed", "cancelled") else "active",
            "url": f"{BASE}/ods202/records?where=mrid%3D%22{r['mrid']}%22",
            "published_at": _ts(r.get("lastupdated"))}


def parse_grid(r: dict) -> dict:
    """One ods203 record -> an outage_events row. Grid elements have no MW in this dataset. Pure."""
    border = r.get("outageborder")
    reason = r.get("outagecomment") or r.get("outagereason")
    return {"feed": "elia_grid", "message_id": r["id"], "version": int(r.get("version") or 1),
            "publisher": "Elia", "asset_name": r.get("assetlocation") or r.get("assetname"),
            "asset_eic": r.get("asseteic"), "asset_type": "transmission",
            "asset_detail": f"{r.get('assettype')} {r.get('assetvoltage')} kV".strip(),
            "fuel": None, "bidding_zone": "BE", "border": BORDER.get(border) if border and border != "Internal" else None,
            "installed_mw": None, "available_mw": None, "unavailable_mw": None,
            "starts_at": _ts(r.get("startdatetime")), "ends_at": _ts(r.get("enddatetime")),
            "planned": (r.get("unavailabilitytype") or "").lower() == "planned",
            "reason": reason, "status": "cancelled" if (r.get("outagestatus") or "").lower() in
            ("cancelled", "withdraw", "withdrawn") else "active",
            "url": f"{BASE}/ods203/records?where=id%3D%22{r['id']}%22",
            "published_at": _ts(r.get("lastupdated"))}


def link_company(name: str, companies: list[tuple[int, str]]) -> tuple[int, str] | None:
    """A company only when its full name is a whole word group in the unit name (e.g. 'Fluxys ...'). Pure."""
    low = f" {re.sub(r'[^a-z0-9]+', ' ', name.lower())} "
    for cid, cname in sorted(companies, key=lambda c: -len(c[1])):
        k = re.sub(r"[^a-z0-9]+", " ", cname.lower()).strip()
        if len(k) >= 4 and f" {k} " in low:
            return cid, cname
    return None


# ------------------------------------------------------------------ fetching (fenced, robots-checked)
def _records(src: dict, dataset: str, where: str, order: str) -> list[dict]:
    from . import web
    out, offset = [], 0
    while True:
        r = web.get(f"{BASE}/{dataset}/records", params={"where": where, "order_by": order, "limit": PAGE,
                                                         "offset": offset},
                    allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"]).json()
        out += r["results"]
        offset += PAGE
        if len(r["results"]) < PAGE or offset >= int(src["config"].get("max_records", 2000)) or offset >= 9900:
            return out


def fuel_lookup(src: dict) -> dict[str, str]:
    from . import web
    r = web.get(f"{BASE}/ods179/records", params={"select": "technicalunit, fueltypepublication",
                                                  "group_by": "technicalunit, fueltypepublication", "limit": -1},
                allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"]).json()
    return {x["technicalunit"]: x["fueltypepublication"] for x in r.get("results", []) if x.get("fueltypepublication")}


def fetch(src: dict, today: dt.date | None = None) -> tuple[list[dict], dict]:
    """All message versions updated in the last days_back days, plus every version whose end is still to come
    (long outages are often last updated weeks ago). Returns (rows, raw records by dataset)."""
    cfg = src["config"]
    since = ((today or dt.date.today()) - dt.timedelta(days=int(cfg.get("days_back", 14)))).isoformat()
    where = "lastupdated >= date'{since}' OR {end} >= date'{since}'"
    raw, rows = {}, []
    if "ods202" in cfg["datasets"]:
        fuel = fuel_lookup(src) if cfg.get("fuel_from") == "ods179" else {}
        raw["ods202"] = _records(src, "ods202", where.format(since=since, end="endoutagetstime"), "lastupdated")
        rows += [dict(parse_generation(r, fuel), raw=r) for r in raw["ods202"]]
    if "ods203" in cfg["datasets"]:
        raw["ods203"] = _records(src, "ods203", where.format(since=since, end="enddatetime"), "lastupdated")
        rows += [dict(parse_grid(r), raw=r) for r in raw["ods203"]]
    return [r for r in rows if r["starts_at"] and r["asset_name"]], raw


def save(conn, src: dict, rows: list[dict], raw: dict) -> dict:
    """One sources row for the fetch, then only the message versions not stored yet."""
    from psycopg.types.json import Jsonb

    from . import store
    url = f"{BASE}/{'+'.join(sorted(raw))}/records?lastupdated or end >= last {src['config'].get('days_back', 14)} days"
    res = store.save_fetch(conn, url=url, publisher="Elia", raw=store.canonical(raw), published_at=None, claims=[],
                           registry_id=src["id"])
    if res["status"] == "unchanged":
        return {"new": 0, "unchanged": len(rows)}
    sid = res["source_id"]
    companies = conn.execute("SELECT id, name FROM companies WHERE org_type = 'company'").fetchall()
    new = 0
    with conn.transaction():
        for r in rows:
            co = link_company(r["asset_name"], companies)
            cur = conn.execute("""
                INSERT INTO outage_events (feed, message_id, version, publisher, asset_name, asset_eic, asset_type,
                    asset_detail, company_id, company_name, fuel, bidding_zone, border, installed_mw, unavailable_mw,
                    available_mw, starts_at, ends_at, planned, reason, status, url, published_at, source_id, raw)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (feed, message_id, version) DO NOTHING""",
                (r["feed"], r["message_id"], r["version"], r["publisher"], r["asset_name"], r["asset_eic"],
                 r["asset_type"], r["asset_detail"], co[0] if co else None, co[1] if co else None, r["fuel"],
                 r["bidding_zone"], r["border"], r["installed_mw"], r["unavailable_mw"], r["available_mw"],
                 r["starts_at"], r["ends_at"], r["planned"], r["reason"], r["status"], r["url"], r["published_at"],
                 sid, Jsonb(r["raw"])))
            new += cur.rowcount
    return {"new": new, "unchanged": len(rows) - new}


def collect(conn, src: dict) -> tuple[int, int]:
    """The 'elia_outages' adapter for collect.py (runs only for APPROVED sources)."""
    rows, raw = fetch(src)
    res = save(conn, src, rows, raw)
    with conn.transaction():
        conn.execute("""UPDATE outage_feeds SET status = 'active', note = NULL
                        WHERE registry_id = %s AND status = 'proposed'""", (src["id"],))
    print(f"    {len(rows)} message versions -> {res['new']} new")
    return res["new"], res["unchanged"]


# ------------------------------------------------------------------ dry run (works for proposed sources)
def summary(rows: list[dict], at: dt.datetime) -> dict:
    """Counts of what would be stored, and what is active at `at` (latest version of each message). Pure."""
    latest: dict = {}
    for r in rows:
        k = (r["feed"], r["message_id"])
        if k not in latest or r["version"] > latest[k]["version"]:
            latest[k] = r
    active = [r for r in latest.values() if r["status"] == "active" and r["starts_at"] <= at
              and (r["ends_at"] is None or r["ends_at"] > at)]
    return {"versions": len(rows), "messages": len(latest),
            "generation": sum(1 for r in latest.values() if r["asset_type"] == "generation"),
            "transmission": sum(1 for r in latest.values() if r["asset_type"] == "transmission"),
            "forced": sum(1 for r in latest.values() if not r["planned"]),
            "cancelled": sum(1 for r in latest.values() if r["status"] == "cancelled"),
            "active_now": active}


def from_file(path: str) -> tuple[list[dict], dict]:
    """Rows from saved API records {"ods202": [...], "ods203": [...]} (no fetch)."""
    import json
    raw = {k: v for k, v in json.load(open(path, encoding="utf-8")).items() if not k.startswith("_")}
    rows = [dict(parse_generation(r), raw=r) for r in raw.get("ods202", [])]
    rows += [dict(parse_grid(r), raw=r) for r in raw.get("ods203", [])]
    return rows, raw


def dry_run(conn, sid: int, show: int = 10, path: str | None = None, at: dt.datetime | None = None) -> dict:
    from psycopg.rows import dict_row
    with conn.cursor(row_factory=dict_row) as cur:
        src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (sid,)).fetchone()
    if not src or src["config"].get("adapter") != "elia_outages":
        raise SystemExit(f"source {sid} is not an elia_outages source")
    if path:
        rows, _ = from_file(path)
    else:          # a live fetch: only once approved, because Elia's robots.txt asks bots to stay off /api/ unless
        if src["status"] != "approved":         # the approver accepts the documented-API reason (as for ods134)
            raise SystemExit("not approved yet: robots.txt is respected, so use --file with saved records")
        from . import web
        web.set_robots_exempt(src["config"].get("robots_exempt_reason"))
        rows, _ = fetch(src)
    now = at or dt.datetime.now(dt.timezone.utc)
    s = summary(rows, now)
    companies = conn.execute("SELECT id, name FROM companies WHERE org_type = 'company'").fetchall()
    linked = sum(1 for r in rows if link_company(r["asset_name"], companies))
    print(f"[{sid}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)"
          + (f"\n  records: {os.path.basename(path)} (saved, not fetched)" if path else ""))
    print(f"  {s['versions']} message versions ({s['messages']} messages): {s['generation']} generation, "
          f"{s['transmission']} grid; {s['forced']} forced; {s['cancelled']} cancelled; linked to a company: {linked}")
    gen = sorted((r for r in s["active_now"] if r["asset_type"] == "generation"),
                 key=lambda r: -(r["unavailable_mw"] or 0))
    print(f"  active now ({now:%Y-%m-%d %H:%M} UTC): {len(gen)} generation units, "
          f"{sum(r['unavailable_mw'] or 0 for r in gen):,.0f} MW unavailable in total")
    for r in gen[:show]:
        print(f"    {'planned' if r['planned'] else 'FORCED '}  {r['asset_name'][:28]:28} {r['fuel'] or '-':14} "
              f"{r['unavailable_mw'] or 0:>6,.0f} of {r['installed_mw'] or 0:>5,.0f} MW  {r['starts_at']:%d %b %H:%M} -> "
              f"{r['ends_at']:%d %b %Y %H:%M}  v{r['version']}  (Elia, updated {r['published_at']:%d %b %H:%M})")
    grid = [r for r in s["active_now"] if r["asset_type"] == "transmission"]
    print(f"  active grid outages now: {len(grid)}" + "".join(
        f"\n    {'planned' if r['planned'] else 'FORCED '}  {r['asset_name'][:40]:40} {r['asset_detail']}"
        f"{' (border ' + r['border'] + ')' if r['border'] else ''}  -> {r['ends_at']:%d %b %H:%M}" for r in grid[:5]))
    return s


def add_parser(sub) -> None:
    d = sub.add_parser("outages", help="Outages agent: dry-run a source, or list active outages")
    d.add_argument("ocmd", choices=["dry-run", "active"])
    d.add_argument("source", type=int, nargs="?")
    d.add_argument("--show", type=int, default=10)
    d.add_argument("--zone", default="BE")
    d.add_argument("--at")
    d.add_argument("--file", help="saved API records (nothing is fetched)")
    d.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.ocmd == "dry-run":
            dry_run(conn, a.source, a.show, a.file,
                    dt.datetime.fromisoformat(a.at) if a.at else None)
            return 0
        for r in conn.execute("""SELECT asset_name, unavailable_mw, planned, starts_at, ends_at, state FROM current_outages
                                 WHERE bidding_zone = %s AND state <> 'cancelled' AND starts_at <= coalesce(%s::timestamptz, now())
                                   AND (ends_at IS NULL OR ends_at > coalesce(%s::timestamptz, now()))
                                 ORDER BY unavailable_mw DESC NULLS LAST""", (a.zone, a.at, a.at)):
            print("  ".join(str(x) for x in r))
        return 0
