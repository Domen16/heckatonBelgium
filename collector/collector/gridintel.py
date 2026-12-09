"""Grid Intel adapter: market data from the Grid Intel engine (grid-intel/), read through its API. No model, $0.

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

A second registry source, {"adapter": "grid_intel_agents", ...}, reads what Grid Intel's specialist agents concluded
(Laya triage -> specialist agents -> lead agent, grid-intel/backend/app/ai/investigate.py):
  base_url, public_url   as above
  days                   finished investigations of the last N days (default 30)
  require_checks_ok      only conclusions whose every number was found in the agents' evidence (default true)
  kinds                  ["change", "news"]: explanations of unusual changes, and news checked against the data
Each conclusion becomes one 'gridintel_analysis' claim (subject "Grid Intel analysis change <finding id>" or "... news
<news id>"; a newer investigation of the same subject is a new version). They are model-written explanations, not
measurements: qualifiers say so (generated_by, model, confidence), and the change rule 'gridintel_analysis' and the Ask
tool 'gridintel_analyses' present them as Grid Intel's agents' reading, never as fact.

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
import re
import sys

UTC = dt.timezone.utc
PREDICATE = "gridintel_event"
ANALYSIS = "gridintel_analysis"
GENERATED_BY = "Grid Intel specialist agents (LLM), lead agent's conclusion"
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


# ------------------------------------------------------------------ the agents' conclusions (adapter grid_intel_agents)
_MARK = re.compile(r"\s?\[\d+(?:\s*,\s*\d+)*\]")      # Grid Intel's own evidence markers [2], [1, 3]: not our citations


def _plain(text) -> str:
    return _MARK.sub("", str(text or "")).strip()


def fetch_analyses(src: dict) -> tuple[str, list[dict]]:
    since = dt.datetime.now(UTC) - dt.timedelta(days=int(src["config"].get("days", 30)))
    r = _get(src, "/api/investigations", {"since": since.isoformat(), "limit": 1000})
    return public(src, r.url), r.json()["items"]


def _day(d) -> dt.datetime:
    return dt.datetime.combine(dt.date.fromisoformat(str(d)[:10]), dt.time(), UTC)


def analysis_claims(items: list[dict], src: dict) -> list[dict]:
    """One claim per finished investigation that passes the config's filters (kinds, number check)."""
    cfg = src["config"]
    pub = cfg.get("public_url", "").rstrip("/")
    kinds = set(cfg.get("kinds", ["change", "news"]))
    out = []
    for it in items:
        c = it.get("conclusion") or {}
        if it["kind"] not in kinds or not c.get("headline") or (cfg.get("require_checks_ok", True) and not it.get("checks_ok")):
            continue
        if it["kind"] == "change":
            if not it.get("finding_id") or not it.get("peak_day"):
                continue
            subject, when = f"Grid Intel analysis change {it['finding_id']}", _day(it["peak_day"])
            link = f"{pub}/admin/pipeline" + (f"?story={it['decision_id']}" if it.get("decision_id") else "")
            about = {"finding_id": it["finding_id"], "finding_title": it.get("finding_title"),
                     "detector": it.get("detector"), "gridintel_series": it.get("series_id"),
                     "other_series": it.get("other_series"), "series_name": it.get("series_name"),
                     "category": it.get("category"), "direction": it.get("direction"),
                     "day_from": str(it.get("day_from") or "")[:10] or None, "day_to": str(it.get("day_to") or "")[:10] or None,
                     "every_days": it.get("every_days"), "beyond": it.get("beyond")}
            value = float(it["every_days"]) if it.get("every_days") is not None else None
        else:
            if not it.get("news_id"):
                continue
            subject = f"Grid Intel analysis news {it['news_id']}"
            when = dt.datetime.fromisoformat(it["news_published"]) if it.get("news_published") else _day(it["finished_at"])
            link = f"{pub}/admin/pipeline?view=news" + (f"&item={it['news_decision_id']}" if it.get("news_decision_id") else "")
            about = {"news_id": it["news_id"], "news_title": it.get("news_title"), "news_source": it.get("news_source"),
                     "news_url": it.get("news_url"), "impact": c.get("impact"), "impact_detail": _plain(c.get("impact_detail"))}
            value = None
        out.append({
            "subject": subject, "predicate": ANALYSIS, "object_value": _plain(c["headline"]), "value_num": value,
            "unit": "days (1 in N)" if value is not None else None, "happened_at": when,
            # a newer investigation of the same subject is a new version of the claim
            "qualifiers": {"quality_status": f"investigation {it['id']}", "dataset": "grid_intel", "kind": it["kind"],
                           "investigation_id": it["id"], "generated_by": GENERATED_BY, "provider": it.get("provider"),
                           "model": it.get("model"), "checks_ok": bool(it.get("checks_ok")),
                           "trigger": it.get("trigger"), "finished_at": str(it.get("finished_at")),
                           "headline": _plain(c["headline"]), "what_happened": _plain(c.get("what_happened")),
                           "causes": [{"cause": _plain(x.get("cause")), "confidence": x.get("confidence"),
                                       "support": _plain(x.get("support"))} for x in c.get("causes") or []],
                           "not_explained": _plain(c.get("not_explained")),
                           "disagreements": _plain(c.get("disagreements")),
                           "watch_next": [_plain(w) for w in c.get("watch_next") or []],
                           "confidence": c.get("confidence"),
                           "agents": [a.get("name") for a in it.get("agents") or []],
                           "link": link, **about}})
    return out


def collect_analyses(conn, src: dict) -> tuple[int, int]:
    from . import store
    url, items = fetch_analyses(src)
    claims = analysis_claims(items, src)
    if not claims:
        print(f"    {len(items)} finished investigations, none to store")
        return 0, 1
    res = store.save_fetch(conn, url=url, publisher=src["publisher"], raw=store.canonical(items),
                           published_at=None, claims=claims, registry_id=src["id"])
    print(f"    {len(items)} finished investigations -> {res['status']}, {res['claims_new']} new or newer conclusions")
    return (0, 1) if res["status"] == "unchanged" else (1, 0)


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
    if not src or src["config"].get("adapter") not in ("grid_intel", "grid_intel_agents"):
        raise SystemExit(f"source {sid} is not a grid_intel or grid_intel_agents source")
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
    if src["config"]["adapter"] == "grid_intel_agents":
        return _dry_run_analyses(src)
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


def _dry_run_analyses(src: dict) -> int:
    _, items = fetch_analyses(src)
    claims = analysis_claims(items, src)
    print(f"[{src['id']}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    print(f"  {len(items)} finished investigations in the last {src['config'].get('days', 30)} days, "
          f"{len(claims)} would be stored")
    for c in claims[:10]:
        q = c["qualifiers"]
        print(f"    {c['happened_at']:%Y-%m-%d} [{q['kind']}, {q['confidence']}] {c['object_value'][:110]}")
    print(json.dumps({"would_store": {"analysis_claims": len(claims)}}))
    return 0
