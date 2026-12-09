"""Queries on power plant outages (ENTSO-E A80, stored by sources/entsoe.py).

Shared by the event analysts, the change-alert context, the chat tool and the API, so every place picks and
describes outages the same way. Plants and companies only: the reports carry no personal data.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row

from . import config, db

BXL = ZoneInfo("Europe/Brussels")
ZONE_LABEL = {"BE": "Belgium", "FR": "France", "NL": "Netherlands", "DE-LU": "Germany-Luxembourg"}
PREFIX_ZONE = {"be": "BE", "fr": "FR", "nl": "NL", "de-lu": "DE-LU", "fcr": "BE"}
MIN_MW = 100          # REMIT reporting starts at 100 MW; smaller gaps are partial derates
COLUMNS = """mrid, unit_id, kind, zone, unit_name, plant_name, fuel, nominal_mw, unavailable_mw, ts_start, ts_end,
             reason_code, reason, published_at, revision"""


def zone_of(series_id: str | None) -> str | None:
    if not series_id:
        return None
    return PREFIX_ZONE.get(series_id.split(".", 1)[0])


def zones_for(series_ids: list[str | None], category: str | None) -> list[str]:
    """Zones whose outages matter for a graph: its own zone; for Belgian prices, imbalance and flows also France,
    the neighbour with the largest fleet (its nuclear availability moves the coupled prices)."""
    zs = [z for z in dict.fromkeys(zone_of(s) for s in series_ids) if z]
    if "BE" in zs and category in ("Prices", "Imbalance", "Cross-border flows", "Balancing (1 min)", "FCR capacity"):
        zs += [z for z in ("FR", "NL") if z not in zs]
    return [z for z in zs if z in config.OUTAGE_ZONES]


def _rows(sql: str, params) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def covered(zone: str, ts: datetime) -> bool:
    """Whether every report overlapping `ts` has been loaded (the history loads in the background, newest first)."""
    with db.pool.connection() as conn:
        row = conn.execute("SELECT done, oldest FROM sync_state WHERE key = %s", (f"backfill:entsoe:outages:{zone}",)).fetchone()
    return bool(row) and (row[0] or (row[1] is not None and row[1] <= ts))


def around(zones: list[str], start: datetime, end: datetime, limit: int = 5, lead: timedelta = timedelta(days=1)) -> list[dict]:
    """Outages that matter for [start, end): unplanned ones active then, and planned ones that began or ended in it
    (or up to `lead` before it). Long outages (construction, closure) only when they began in the window.
    Unplanned first, then by size."""
    if not zones:
        return []
    rows = _rows(f"""SELECT {COLUMNS} FROM outages
                     WHERE status = 'active' AND zone = ANY(%(z)s) AND unavailable_mw >= %(mw)s
                       AND ts_start < %(e)s AND ts_end > %(s)s
                       AND ((kind = 'forced' AND ts_end - ts_start < %(long)s)
                            OR ts_start >= %(s)s - %(lead)s OR (ts_end >= %(s)s - %(lead)s AND ts_end < %(e)s))""",
                 {"z": zones, "mw": MIN_MW, "s": start, "e": end, "lead": lead, "long": timedelta(days=config.OUTAGE_LONG_DAYS)})
    # One row per unit (units often have several reports): unplanned first, then the largest, then the one that
    # covers most of the window.
    def key(r: dict) -> tuple:
        overlap = (min(r["ts_end"], end) - max(r["ts_start"], start)).total_seconds()
        return r["kind"] == "forced", r["unavailable_mw"], overlap
    best: dict[str, dict] = {}
    for r in rows:
        k = r["unit_id"]
        if k not in best or key(r) > key(best[k]):
            best[k] = r
    out = sorted(best.values(), key=lambda r: (r["kind"] != "forced", -r["unavailable_mw"]))
    return out[:limit]


def search(zone: str | None = None, fuel: str | None = None, kind: str | None = None, state: str = "now",
           q: str | None = None, min_mw: float = MIN_MW, at: datetime | None = None, limit: int = 100,
           start: datetime | None = None, end: datetime | None = None) -> list[dict]:
    """Outages by state: now (active at `at`), upcoming (start in the next 30 days), recent (ended in the last 14 days),
    window (overlapping [start, end)), or all."""
    at = at or datetime.now(BXL)
    where = ["status = 'active'", "unavailable_mw >= %(mw)s"]
    p: dict = {"mw": min_mw, "at": at, "zone": zone, "fuel": fuel, "kind": kind, "q": f"%{q}%" if q else None,
               "s": start, "e": end, "limit": limit}
    if zone:
        where.append("zone = %(zone)s")
    if fuel:
        where.append("fuel = %(fuel)s")
    if kind:
        where.append("kind = %(kind)s")
    if q:
        where.append("(unit_name ILIKE %(q)s OR plant_name ILIKE %(q)s OR reason ILIKE %(q)s)")
    order = "unavailable_mw DESC"
    if state == "now":
        where.append("ts_start <= %(at)s AND ts_end > %(at)s")
    elif state == "upcoming":
        where.append("ts_start > %(at)s AND ts_start < %(at)s + interval '30 days'")
        order = "ts_start, unavailable_mw DESC"
    elif state == "recent":
        where.append("ts_end <= %(at)s AND ts_end > %(at)s - interval '14 days'")
        order = "ts_end DESC, unavailable_mw DESC"
    elif state == "window" and start and end:
        where.append("ts_start < %(e)s AND ts_end > %(s)s")
        order = "kind = 'forced' DESC, unavailable_mw DESC"
    rows = _rows(f"SELECT {COLUMNS} FROM outages WHERE {' AND '.join(where)} ORDER BY {order} LIMIT %(limit)s", p)
    if state == "now":   # several reports for one unit can be active at once: keep the largest
        seen: set[str] = set()
        rows = [r for r in rows if not (r["unit_id"] in seen or seen.add(r["unit_id"]))]
    return rows


def summary(at: datetime | None = None) -> dict:
    """Unavailable capacity now per zone (each unit once), unplanned part, long outages, and per fuel."""
    at = at or datetime.now(BXL)
    rows = _rows("""SELECT zone, unit_id, fuel, kind, unavailable_mw, ts_end - ts_start AS dur FROM outages
                    WHERE status = 'active' AND ts_start <= %s AND ts_end > %s""", (at, at))
    long_ = timedelta(days=config.OUTAGE_LONG_DAYS)
    per: dict[str, dict] = {}
    units: dict[tuple, dict] = {}
    for r in rows:
        k = (r["zone"], r["unit_id"])
        if k not in units or r["unavailable_mw"] > units[k]["unavailable_mw"]:
            units[k] = r
    for (zone, _), r in units.items():
        z = per.setdefault(zone, {"zone": zone, "label": ZONE_LABEL.get(zone, zone), "total_mw": 0.0, "forced_mw": 0.0,
                                  "long_mw": 0.0, "units": 0, "by_fuel": {}})
        z["total_mw"] += r["unavailable_mw"]
        z["units"] += 1
        if r["kind"] == "forced":
            z["forced_mw"] += r["unavailable_mw"]
        if r["dur"] >= long_:
            z["long_mw"] += r["unavailable_mw"]
        z["by_fuel"][r["fuel"]] = z["by_fuel"].get(r["fuel"], 0.0) + r["unavailable_mw"]
    order = {z: i for i, z in enumerate(config.OUTAGE_ZONES)}
    out = sorted(per.values(), key=lambda z: order.get(z["zone"], 99))
    for z in out:
        z["by_fuel"] = dict(sorted(z["by_fuel"].items(), key=lambda kv: -kv[1]))
    return {"at": at.isoformat(), "zones": out}


def _local(ts: datetime) -> str:
    t = ts.astimezone(BXL)
    return f"{t:%a} {t.day} {t:%b %Y %H:%M}"


def describe(o: dict) -> str:
    """'TIHANGE 3 (Belgium, nuclear, 1,030 MW unavailable, unplanned, from Tue 10 Nov 2026 06:00 to ...)'."""
    kind = "unplanned" if o["kind"] == "forced" else "planned"
    span = f"from {_local(o['ts_start'])} to {_local(o['ts_end'])}"
    return (f"{o['unit_name'] or o['plant_name']} ({ZONE_LABEL.get(o['zone'], o['zone'])}, {o['fuel']}, "
            f"{o['unavailable_mw']:,.0f} MW unavailable, {kind}, {span})")


def as_dict(o: dict) -> dict:
    """JSON-ready, for the API, the chat tool and alert context."""
    return {
        "id": f"{o['mrid']}:{o['unit_id']}", "unit": o["unit_name"], "plant": o["plant_name"], "zone": o["zone"],
        "zone_label": ZONE_LABEL.get(o["zone"], o["zone"]), "fuel": o["fuel"], "kind": o["kind"],
        "unavailable_mw": round(o["unavailable_mw"]), "nominal_mw": round(o["nominal_mw"]) if o["nominal_mw"] else None,
        "start": o["ts_start"].isoformat(), "end": o["ts_end"].isoformat(), "reason": o["reason"],
        "published_at": o["published_at"].isoformat() if o["published_at"] else None, "revision": o["revision"],
        "series": f"{o['zone'].lower()}.outage.{'forced' if o['kind'] == 'forced' else 'total'}",
    }
