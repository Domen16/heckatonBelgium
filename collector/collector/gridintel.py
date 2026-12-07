"""Grid Intel adapter: market data from the Grid Intel engine (../grid-intel), read through its API. No model, $0.

Grid Intel collects Elia, Energy-Charts, ENTSO-E and regelleistung.net data into its own database. This adapter
copies a CHOSEN set of its series into our claims, so our Markets agent, Ask, alerts and digests use them with the
same provenance and approval rules as every other source. Raw history stays in Grid Intel.

A registry source of type 'custom' with config {"adapter": "grid_intel", ...}:
  base_url     the Grid Intel API inside the compose network, e.g. "http://gridintel-api:8000"
  public_url   Grid Intel's web UI for deep links in alerts, e.g. "http://localhost:8080"
  days         complete past days to (re)read on every run, plus today (default 14; the Markets agent needs them)
  series       {"<Grid Intel series id>": {"key": ..., "predicate": ..., "products": [...], "topic_key": ...}}
               Quarter-hour (PT15M), hourly (PT60M) and 4-hour (PT4H, FCR auctions) series. Adding a series changes
               the config, so the source drops back to 'proposed' and needs a new approval (four-eyes).
  events       {"days": 30, "skip_series": [...]}: Grid Intel's anomaly events of the last N days become
               'gridintel_event' claims; the change detector's rule 'gridintel_event' turns serious and critical ones
               into alerts. skip_series: series whose alerts we already raise ourselves (imbalance price and system
               imbalance come from our Elia ods134 source and its price_spike / imbalance_extreme rules).

What is stored:
  - one sources row per day of points (the extracted rows), claims only for new or revised values
    (subject = the series name, predicate = our predicate, qualifiers keep Grid Intel's id, quality flag,
    and the ORIGINAL source and licence, so a citation reads "Grid Intel <- Elia Open Data ods134")
  - one sources row per run of events; one claim per event version (a longer event or a new severity adds a row)
  - market_series rows for the configured series (provider 'gridintel'), live as soon as the source runs

  python -m collector gridintel catalogue <registry id>     Grid Intel's series, and which ones we track
  python -m collector gridintel dry-run <registry id>       what one run WOULD store (works for proposed sources)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import sys

UTC = dt.timezone.utc
PREDICATE = "gridintel_event"
MAX_IDS = 40                     # Grid Intel's API takes at most 40 series per request
FREQUENCY = {"PT15M": "quarter_hour", "PT60M": "hour", "PT4H": "four_hour"}


def frequency(resolution: str | None) -> str | None:
    """Our frequency for a Grid Intel resolution; "PT60M→PT15M" (day-ahead prices) is stored per quarter-hour."""
    r = str(resolution or "")
    return next((f for k, f in FREQUENCY.items() if r.endswith(k)), None)


def _unit(u: str | None) -> str | None:
    return u.replace("€", "EUR") if u else u


# ------------------------------------------------------------------ reading the Grid Intel API (fenced)
def _get(src: dict, path: str, params: dict | None = None):
    from . import web
    return web.get(src["config"]["base_url"].rstrip("/") + path, params=params,
                   allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"])


def public(src: dict, url: str) -> str:
    """The same request through Grid Intel's web UI (its nginx proxies /api), so a citation link opens in a browser."""
    base, pub = src["config"]["base_url"].rstrip("/"), src["config"].get("public_url", "").rstrip("/")
    return pub + url[len(base):] if pub and url.startswith(base) else url


def catalogue(src: dict) -> dict[str, dict]:
    return {s["id"]: s for s in _get(src, "/api/series").json()["series"]}


def check_config(src: dict, cat: dict[str, dict]) -> None:
    """Stop before storing anything when a configured series is missing or not quarter-hour."""
    for sid in src["config"]["series"]:
        if sid not in cat:
            raise ValueError(f"Grid Intel has no series {sid!r}: renamed or removed?")
        if not frequency(cat[sid].get("resolution")):
            raise ValueError(f"{sid}: resolution {cat[sid].get('resolution')!r} is not supported "
                             f"(only {', '.join(FREQUENCY)})")


def fetch_points(src: dict, day: dt.date) -> tuple[str, list[dict]]:
    """Raw rows (no bucketing) for one UTC day of every configured series (in requests of at most 40 series)."""
    ids = list(src["config"]["series"])
    start = dt.datetime.combine(day, dt.time(), UTC)
    rows, url = [], None
    for i in range(0, len(ids), MAX_IDS):
        params = {"ids": ",".join(ids[i:i + MAX_IDS]), "start": start.isoformat(),
                  "end": (start + dt.timedelta(days=1)).isoformat()}
        r = _get(src, "/api/observations.csv", params)
        url = url or public(src, r.url)
        rows += list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"))))
    return url, rows


def point_claims(rows: list[dict], src: dict, cat: dict[str, dict]) -> list[dict]:
    out = []
    for row in rows:
        spec, info = src["config"]["series"].get(row["series_id"]), cat.get(row["series_id"])
        if not spec or not info or row["value"] in ("", None):
            continue
        v = float(row["value"])
        unit = _unit(info["unit"])
        out.append({"subject": info["name"], "predicate": spec["predicate"], "object_value": f"{v:g} {unit}",
                    "value_num": v, "unit": unit, "happened_at": dt.datetime.fromisoformat(row["ts_utc"]),
                    "qualifiers": {"quality_status": row.get("quality") or None, "dataset": "grid_intel",
                                   "gridintel_series": row["series_id"], "origin": info.get("source"),
                                   "origin_url": info.get("source_url"), "licence": info.get("license")}})
    return out


def fetch_events(src: dict, days: int) -> list[dict]:
    since = dt.datetime.now(UTC) - dt.timedelta(days=days)
    return _get(src, "/api/events", {"start": since.isoformat(), "limit": 1000}).json()["events"]


def event_claims(events: list[dict], src: dict, cat: dict[str, dict]) -> list[dict]:
    pub = src["config"].get("public_url", "").rstrip("/")
    preds = {sid: spec["predicate"] for sid, spec in src["config"]["series"].items()}
    skip = set(src["config"].get("events", {}).get("skip_series", []))
    out = []
    for e in events:
        if e.get("peak_value") is None or e["series_id"] in skip:
            continue
        info = cat.get(e["series_id"]) or {}
        unit = _unit(e.get("series_unit"))
        out.append({
            "subject": f"Grid Intel event {e['id']}", "predicate": PREDICATE,
            "object_value": f"{e['title']} (peak {e['peak_value']:g} {unit})", "value_num": e["peak_value"],
            "unit": unit, "happened_at": dt.datetime.fromisoformat(e["ts_start"]),
            # quality_status is what store.save_fetch compares: a new severity or end time is a new version
            "qualifiers": {"quality_status": f"{e['severity']}|{e['ts_end']}", "dataset": "grid_intel",
                           "event_id": e["id"], "rule": e["rule"], "severity": e["severity"], "title": e["title"],
                           "detail": e["detail"], "ts_end": e["ts_end"], "peak_ts": e["peak_ts"],
                           "threshold": e.get("threshold"), "gridintel_series": e["series_id"],
                           "series_name": e.get("series_name"), "predicate": preds.get(e["series_id"]),
                           "origin": info.get("source"), "licence": info.get("license"),
                           "link": f"{pub}/events/{e['id']}" if pub else None}})
    return out


# ------------------------------------------------------------------ the collector (APPROVED sources only)
def _register_series(conn, src: dict, cat: dict[str, dict]) -> None:
    with conn.transaction():
        for sid, spec in src["config"]["series"].items():
            info = cat[sid]
            conn.execute("""
                INSERT INTO market_series (key, name, description, provider, dataset, predicate, unit, registry_id,
                                           status, products, topic_key, frequency)
                VALUES (%s, %s, %s, 'gridintel', %s, %s, %s, %s, 'active', %s, %s, %s)
                ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
                    provider = 'gridintel', dataset = EXCLUDED.dataset, predicate = EXCLUDED.predicate,
                    unit = EXCLUDED.unit, registry_id = EXCLUDED.registry_id, status = 'active', status_note = NULL,
                    products = EXCLUDED.products, topic_key = EXCLUDED.topic_key, frequency = EXCLUDED.frequency""",
                (spec["key"], info["name"],
                 f"{info.get('description') or info['name']} Via Grid Intel; origin: {info.get('source')}.",
                 sid, spec["predicate"], _unit(info["unit"]), src["id"], spec.get("products", []),
                 spec.get("topic_key"), frequency(info.get("resolution"))))


def collect(conn, src: dict) -> tuple[int, int]:
    from . import store
    cfg = src["config"]
    cat = catalogue(src)
    check_config(src, cat)
    _register_series(conn, src, cat)
    today = dt.datetime.now(UTC).date()
    new = unchanged = 0
    for day in [today - dt.timedelta(days=i) for i in reversed(range(int(cfg.get("days", 14)) + 1))]:
        url, rows = fetch_points(src, day)
        claims = point_claims(rows, src, cat)
        if not claims:
            continue
        res = store.save_fetch(conn, url=url, publisher=src["publisher"], raw=store.canonical(rows),
                               published_at=None, claims=claims, registry_id=src["id"])
        print(f"    {day}  {len(rows)} points -> {res['status']}, {res['claims_new']} new claims")
        new, unchanged = (new, unchanged + 1) if res["status"] == "unchanged" else (new + 1, unchanged)
    if cfg.get("events"):
        events = fetch_events(src, int(cfg["events"].get("days", 30)))
        claims = event_claims(events, src, cat)
        res = store.save_fetch(conn, url=public(src, src["config"]["base_url"] + "/api/events"), publisher=src["publisher"],
                               raw=store.canonical(events), published_at=None, claims=claims, registry_id=src["id"])
        print(f"    events: {len(events)} -> {res['status']}, {res['claims_new']} new or changed")
        new, unchanged = (new, unchanged + 1) if res["status"] == "unchanged" else (new + 1, unchanged)
    return new, unchanged


# ------------------------------------------------------------------ command line
def _source(conn, sid: int) -> dict:
    from psycopg.rows import dict_row
    with conn.cursor(row_factory=dict_row) as cur:
        src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (sid,)).fetchone()
    if not src or src["config"].get("adapter") != "grid_intel":
        raise SystemExit(f"source {sid} is not a grid_intel source")
    return src


def add_parser(sub) -> None:
    g = sub.add_parser("gridintel", help="Grid Intel source: list its series, dry-run a source without storing")
    g.add_argument("gcmd", choices=["catalogue", "dry-run"])
    g.add_argument("source", type=int)
    g.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        src = _source(conn, a.source)
    cat = catalogue(src)
    tracked = src["config"]["series"]
    if a.gcmd == "catalogue":
        for sid, s in cat.items():
            mark = f"tracked as {tracked[sid]['key']}" if sid in tracked else ""
            print(f"{sid:28} {s.get('resolution') or '':12} {_unit(s['unit']) or '':8} {s['name'][:48]:48} {mark}")
        return 0
    check_config(src, cat)
    day = dt.datetime.now(UTC).date() - dt.timedelta(days=1)
    _, rows = fetch_points(src, day)
    claims = point_claims(rows, src, cat)
    print(f"[{src['id']}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    print(f"  {day}: {len(rows)} points, {len(claims)} claims for {len(tracked)} series")
    for sid in tracked:
        vals = [c["value_num"] for c in claims if c["qualifiers"]["gridintel_series"] == sid]
        print(f"    {sid:28} {len(vals):3} points" + (f"  min {min(vals):g}  max {max(vals):g}" if vals else ""))
    if src["config"].get("events"):
        ev = event_claims(fetch_events(src, int(src["config"]["events"].get("days", 30))), src, cat)
        print(f"  events (last {src['config']['events'].get('days', 30)} days): {len(ev)}")
        for c in ev[:5]:
            print(f"    {c['happened_at']:%Y-%m-%d %H:%M} [{c['qualifiers']['severity']}] {c['qualifiers']['title']}")
    print(json.dumps({"would_store": {"point_claims_per_day": len(claims)}}))
    return 0
