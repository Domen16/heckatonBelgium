"""Generic collector for public JSON time-series APIs, driven by a declarative config. No model, $0.

A registry source of type 'custom' with config {"adapter": "json_series", ...}:
  provider      market_series provider, e.g. "jao", "elexon", "openmeteo"
  subject       the claims' subject, e.g. "JAO Core flow-based"
  frequency     "quarter_hour", "half_hour" or "hour" (how many values a day the Markets agent expects);
                an endpoint may set its own "frequency" (JAO: net positions per quarter-hour, limits per hour)
  days          complete past days to (re)read, plus today (default 14)
  step          "day": one request per UTC day ({start}/{end} = that day), "once": one request ({start}/{end} =
                the whole window)
  time_format   strftime for {start}/{end} (default ISO "%Y-%m-%dT%H:%M:%SZ"); {date} is always YYYY-MM-DD
  endpoints     [{"url": TEMPLATE, "shape": "records" | "columns", "path": ["data"], "time": "dateTimeUtc",
                  "series": {"<field>": {"key", "predicate", "name", "unit", "products", "topic_key"}}}]
                records: path leads to a list of objects, each with a time field and value fields
                columns: path leads to an object of parallel lists (Open-Meteo "hourly"): time list + value lists
Times without a zone are UTC. Every claim keeps the endpoint URL, the field and the licence note in qualifiers.
Each request is one sources row (its extracted rows); only new or revised values become claims (store.save_fetch),
so re-running is safe. The configured series become market_series rows, live as soon as the source runs (it runs
only when approved). Changing the config sends the source back to 'proposed' (four-eyes).

  python -m collector jsonseries dry-run <registry id>     what one run WOULD store (works for proposed sources)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

UTC = dt.timezone.utc


def _dig(obj, path: list):
    for p in path:
        obj = obj[p]
    return obj


def _time(v: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def windows(cfg: dict, today: dt.date) -> list[tuple[dt.datetime, dt.datetime]]:
    days = int(cfg.get("days", 14))
    first = dt.datetime.combine(today - dt.timedelta(days=days), dt.time(), UTC)
    if cfg.get("step", "day") == "once":
        return [(first, dt.datetime.combine(today + dt.timedelta(days=1), dt.time(), UTC))]
    return [(first + dt.timedelta(days=i), first + dt.timedelta(days=i + 1)) for i in range(days + 1)]


def url_for(ep: dict, cfg: dict, start: dt.datetime, end: dt.datetime) -> str:
    f = cfg.get("time_format", "%Y-%m-%dT%H:%M:%SZ")
    return ep["url"].format(start=start.strftime(f), end=end.strftime(f), date=start.strftime("%Y-%m-%d"),
                            past_days=int(cfg.get("days", 14)))


def rows_of(ep: dict, payload) -> list[dict]:
    """Normalise to [{"t": datetime, field: value, ...}]."""
    data = _dig(payload, ep.get("path", []))
    if ep.get("shape", "records") == "columns":
        times = data[ep["time"]]
        return [{"t": _time(t), **{f: data[f][i] for f in ep["series"] if f in data}} for i, t in enumerate(times)]
    return [{"t": _time(r[ep["time"]]), **{f: r.get(f) for f in ep["series"]}} for r in data]


def claims_of(ep: dict, cfg: dict, rows: list[dict], url: str, src: dict, upto: dt.datetime | None = None) -> list[dict]:
    out = []
    for r in rows:
        if upto and r["t"] > upto:          # forecast APIs: keep only what has happened (no future values as facts)
            continue
        for field, spec in ep["series"].items():
            v = r.get(field)
            if v is None:
                continue
            v = float(v)
            out.append({"subject": spec.get("subject", cfg["subject"]), "predicate": spec["predicate"],
                        "object_value": f"{v:g} {spec['unit']}", "value_num": v, "unit": spec["unit"],
                        "happened_at": r["t"],
                        "qualifiers": {"quality_status": None, "dataset": cfg["provider"], "field": field,
                                       "endpoint": url.split("?")[0], "licence": src.get("legal_notes", "")[:200]}})
    return out


def _get(src: dict, url: str):
    from . import web
    return web.get(url, allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"]).json()


def register_series(conn, src: dict) -> None:
    cfg = src["config"]
    with conn.transaction():
        for ep in cfg["endpoints"]:
            for field, s in ep["series"].items():
                conn.execute("""
                    INSERT INTO market_series (key, name, description, provider, dataset, predicate, unit, registry_id,
                                               status, products, topic_key, frequency)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'active', %s, %s, %s)
                    ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
                        provider = EXCLUDED.provider, dataset = EXCLUDED.dataset, predicate = EXCLUDED.predicate,
                        unit = EXCLUDED.unit, registry_id = EXCLUDED.registry_id, status = 'active',
                        status_note = NULL, products = EXCLUDED.products, topic_key = EXCLUDED.topic_key,
                        frequency = EXCLUDED.frequency""",
                    (s["key"], s["name"], s.get("description", f"{s['name']} ({src['publisher']}, field {field})."),
                     cfg["provider"], ep["url"].split("?")[0], s["predicate"], s["unit"], src["id"],
                     s.get("products", []), s.get("topic_key"), ep.get("frequency", cfg["frequency"])))


def collect(conn, src: dict) -> tuple[int, int]:
    """The 'json_series' adapter for collect.py (runs only for APPROVED sources)."""
    from . import store
    cfg = src["config"]
    register_series(conn, src)
    now = dt.datetime.now(UTC)
    new = unchanged = 0
    for start, end in windows(cfg, now.date()):
        for ep in cfg["endpoints"]:
            url = url_for(ep, cfg, start, end)
            rows = rows_of(ep, _get(src, url))
            claims = claims_of(ep, cfg, rows, url, src, upto=now)
            if not claims:
                continue
            raw = store.canonical([{**r, "t": r["t"].isoformat()} for r in rows])
            res = store.save_fetch(conn, url=url, publisher=src["publisher"], raw=raw, published_at=None,
                                   claims=claims, registry_id=src["id"])
            print(f"    {start:%Y-%m-%d} {ep['url'].split('?')[0][-40:]}: {len(rows)} rows -> {res['status']}, "
                  f"{res['claims_new']} new claims")
            new, unchanged = (new, unchanged + 1) if res["status"] == "unchanged" else (new + 1, unchanged)
    return new, unchanged


# ------------------------------------------------------------------ command line
def add_parser(sub) -> None:
    j = sub.add_parser("jsonseries", help="JSON time-series sources: dry-run a source without storing")
    j.add_argument("jcmd", choices=["dry-run"])
    j.add_argument("source", type=int)
    j.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import psycopg
    from psycopg.rows import dict_row
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (a.source,)).fetchone()
    if not src or src["config"].get("adapter") != "json_series":
        raise SystemExit(f"source {a.source} is not a json_series source")
    cfg, now = src["config"], dt.datetime.now(UTC)
    start, end = windows(cfg, now.date())[-2 if cfg.get("step", "day") == "day" else -1]
    print(f"[{src['id']}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    total = 0
    for ep in cfg["endpoints"]:
        url = url_for(ep, cfg, start, end)
        claims = claims_of(ep, cfg, rows_of(ep, _get(src, url)), url, src, upto=now)
        total += len(claims)
        print(f"  {url[:110]}")
        for field, s in ep["series"].items():
            vals = [c["value_num"] for c in claims if c["qualifiers"]["field"] == field]
            print(f"    {s['key']:34} {len(vals):4} values" + (f"  min {min(vals):g}  max {max(vals):g} {s['unit']}" if vals else ""))
    print(json.dumps({"would_store": {"claims_in_window": total}}))
    return 0
