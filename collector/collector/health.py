"""The Sources agent's self-check: is every approved source still fresh, working and allowed?

  python -m collector health                 check every approved source from what we stored ($0, no web)
  python -m collector health --probe         also look at each source once (fenced, robots.txt respected)
  python -m collector health --weekly        also re-check robots.txt and the site's terms/legal links
  python -m collector health --quiet         one line per source

Per approved source (plain code, no model):
  config      validate.py: the config has what its collector needs (else the collector refuses it)
  freshness   last successful run vs its schedule (hourly 3 h, daily 36 h, weekly 9 days; manual: no deadline)
  failures    errors in a row since the last successful run; collection refused
  volume      runs and new items in the last 7 days, items stored in total, newest item
  drift       --probe: an RSS feed with no items, a listing whose item selector finds nothing, an API not
              answering JSON: the site changed shape, so the collector would silently get nothing
  allowed     --weekly / --probe: robots.txt still allows it (or a recorded exemption), HTTP 401/403 = no
              (never worked around); terms/legal links compared with last week's
Status: ok | stale | failing | blocked, with the reasons in plain words. A source whose status changes becomes
a change (rule source_health), delivered to the approvers' "Source health" watch.
"""
from __future__ import annotations

import datetime as dt
import json
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from psycopg.rows import dict_row, tuple_row
from psycopg.types.json import Jsonb

from . import store, web
from .detect import Change, save

LIMIT = {"hourly": dt.timedelta(hours=3), "daily": dt.timedelta(hours=36), "weekly": dt.timedelta(days=9)}
SEVERITY = {"blocked": "major", "failing": "major", "stale": "notable", "ok": "info"}
FAIL_LIMIT = 2          # errors in a row that make a source "failing" (one error: a warning only)


def _ago(t: dt.datetime | None, now: dt.datetime) -> str:
    if not t:
        return "never"
    h = (now - t).total_seconds() / 3600
    return f"{h:.0f} h ago" if h < 48 else f"{h / 24:.1f} days ago"


def _stats(conn, src: dict) -> dict:
    sid = src["id"]
    runs = conn.execute("""SELECT status, started_at, finished_at, items_new, error FROM collector_runs
                           WHERE source_id = %s ORDER BY id DESC LIMIT 50""", (sid,)).fetchall()
    out = {"last_run_at": runs[0]["started_at"] if runs else None,
           "last_run_status": runs[0]["status"] if runs else None,
           "last_error": next((r["error"] for r in runs if r["status"] == "error"), None) if runs else None,
           "last_ok_at": next((r["finished_at"] for r in runs if r["status"] == "ok"), None),
           "failures_in_row": 0}
    for r in runs:
        if r["status"] == "ok":
            break
        out["failures_in_row"] += r["status"] == "error"
    week = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)
    recent = [r for r in runs if r["started_at"] >= week and r["status"] != "refused"]
    out["runs_7d"] = len(recent)
    out["new_items_7d"] = sum(r["items_new"] or 0 for r in recent)
    docs = conn.execute("""SELECT count(*) AS n, max(published_at) AS newest FROM sources
                           WHERE registry_id = %s""", (sid,)).fetchone()
    pts = conn.execute("""SELECT count(*) AS n, max(c.happened_at) AS newest FROM claims c
                          JOIN sources s ON s.id = c.source_id WHERE s.registry_id = %s""", (sid,)).fetchone()
    if pts["n"]:                            # a data source: count its data points, newest point
        out["items_total"], out["newest_item_at"] = pts["n"], pts["newest"]
    else:
        out["items_total"], out["newest_item_at"] = docs["n"], docs["newest"]
    return out


def _probe(src: dict) -> dict:
    """One fenced look at the source (robots.txt respected unless an exemption is recorded)."""
    cfg, url = src["config"] or {}, src["start_url"]
    if src["type"] == "page_listing":
        url = cfg.get("listing_url", url).replace("{page}", "0")
    p = {"url": url}
    web.set_robots_exempt(cfg.get("robots_exempt_reason"))
    try:
        if not cfg.get("robots_exempt_reason") and not web._robots_ok(url):
            return {**p, "robots": "disallowed", "items": None}
        p["robots"] = f"exempt: {cfg['robots_exempt_reason'][:80]}" if cfg.get("robots_exempt_reason") else "allowed"
        resp = web.get(url, allowed_domains=src["allowed_domains"], min_interval=float(src["min_interval_s"]))
        p["http"] = resp.status_code
        ctype = resp.headers.get("content-type", "")
        if src["type"] in ("rss", "sitemap"):
            root = ET.fromstring(resp.content)
            p["items"] = len(root.findall(".//item")) + len(root.findall(".//{http://www.w3.org/2005/Atom}entry")) \
                + len(root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}url"))
        elif src["type"] == "page_listing":
            soup = BeautifulSoup(resp.text, "html.parser")
            p["items"] = len(soup.select(cfg.get("item_selector", "article")))
        else:
            data = resp.json() if "json" in ctype else None
            p["items"] = (data.get("total_count") if isinstance(data, dict) else None) if data is not None else 0
            p["json"] = data is not None
    except Exception as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        p.update(http=code, items=None, error=f"{type(e).__name__}: {e}"[:200])
        if "robots" in str(e).lower() or "disallow" in str(e).lower():
            p["robots"] = "disallowed"
    finally:
        web.set_robots_exempt(None)
    return p


def _judge(src: dict, s: dict, probe: dict | None, now: dt.datetime) -> tuple[str, list[str]]:
    reasons: list[str] = []
    status = "ok"
    if probe and (probe.get("robots") == "disallowed" or probe.get("http") in (401, 403)):
        status = "blocked"
        reasons.append("robots.txt now disallows it" if probe.get("robots") == "disallowed"
                       else f"the site answered HTTP {probe['http']}: that means no (not worked around)")
    from . import validate
    bad = validate.problems(src)                 # config invalid: the collector refuses it, so it is failing
    if bad:
        status = status if status == "blocked" else "failing"
        reasons.append("config invalid: " + "; ".join(bad)[:200])
    if s["failures_in_row"] >= FAIL_LIMIT:
        status = status if status == "blocked" else "failing"
        reasons.append(f"{s['failures_in_row']} failed runs in a row; last error: {(s['last_error'] or '')[:120]}")
    elif s["failures_in_row"] == 1:
        reasons.append(f"the last run failed ({(s['last_error'] or '')[:100]}); one more and it counts as failing")
    if probe and status == "ok" and probe.get("items") == 0:
        status = "failing"
        reasons.append("structure drift: the source answered, but its feed/listing has no items "
                       "(the site may have changed; the collector would get nothing)")
    if probe and status == "ok" and probe.get("error") and probe.get("http") not in (401, 403):
        reasons.append(f"live check failed: {probe['error'][:120]}")
    limit = LIMIT.get(src["schedule"])
    if not s["last_ok_at"]:
        if status == "ok":
            status = "stale"
        reasons.append("approved, but never collected successfully yet")
    elif limit and now - s["last_ok_at"] > limit:
        if status == "ok":
            status = "stale"
        reasons.append(f"last successful collection {_ago(s['last_ok_at'], now)}; its schedule is {src['schedule']}")
    if status == "ok":
        reasons.insert(0, f"collected {_ago(s['last_ok_at'], now)} ({src['schedule']}); "
                          f"{s['new_items_7d']} new items in 7 days, {s['items_total']} stored"
                          + (f", newest from {s['newest_item_at']:%d %b %Y}" if s["newest_item_at"] else ""))
    return status, reasons


def run(args) -> int:
    now = dt.datetime.now(dt.timezone.utc)
    changes: list[Change] = []
    with store.connect() as conn:
        conn.row_factory = dict_row
        srcs = conn.execute("SELECT * FROM source_registry WHERE status = 'approved' ORDER BY id").fetchall()
        prev = {r["registry_id"]: r for r in conn.execute("""SELECT DISTINCT ON (registry_id) registry_id, status,
                    terms_links FROM source_checks ORDER BY registry_id, id DESC""")}
        last_terms = {r["registry_id"]: r["terms_links"] for r in conn.execute("""
            SELECT DISTINCT ON (registry_id) registry_id, terms_links FROM source_checks
            WHERE terms_links IS NOT NULL ORDER BY registry_id, id DESC""")}
        conn.rollback()
        counts: dict = {}
        for src in srcs:
            s = _stats(conn, src)
            conn.rollback()
            probe = _probe(src) if (args.probe or args.weekly) else None
            status, reasons = _judge(src, s, probe, now)
            terms, changed = None, None
            if args.weekly:
                from .onboard import _terms_links
                try:
                    terms = sorted({t.get("url") or t.get("note") or "" for t in
                                    _terms_links(src["start_url"], src["allowed_domains"])})
                except Exception as e:
                    terms = [f"could not read: {type(e).__name__}"]
                old = last_terms.get(src["id"])
                changed = old is not None and sorted(old) != terms
                if changed:
                    reasons.append("its terms/legal links changed since last week: an approver should re-read them")
            robots = (probe or {}).get("robots") or "not checked"
            if not getattr(args, "dry", False):
                with conn.transaction():
                    conn.execute("""INSERT INTO source_checks (registry_id, status, reasons, schedule, last_run_at,
                                        last_run_status, last_ok_at, failures_in_row, runs_7d, new_items_7d, items_total,
                                        newest_item_at, probe, robots, terms_links, terms_changed)
                                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                 (src["id"], status, reasons, src["schedule"], s["last_run_at"], s["last_run_status"],
                                  s["last_ok_at"], s["failures_in_row"], s["runs_7d"], s["new_items_7d"], s["items_total"],
                                  s["newest_item_at"], Jsonb(probe) if probe else None, robots,
                                  Jsonb(terms) if terms is not None else None, changed))
            counts[status] = counts.get(status, 0) + 1
            was = prev.get(src["id"], {}).get("status")
            if status != was and (status != "ok" or was is not None):
                changes.append(Change(
                    rule="source_health", severity=SEVERITY[status], subject=src["name"], predicate="health",
                    happened_from=now, publisher=src["publisher"], title=src["name"],
                    summary=(f"Source {src['id']} '{src['name']}' is {status.upper()}"
                             + (f" (was {was})" if was else "") + f": {reasons[0] if reasons else ''}")[:400],
                    dedup_key=f"health:{src['id']}:{now:%Y%m%d%H%M}:{status}",
                    baseline={"registry_id": src["id"], "status": status, "was": was, "reasons": reasons}))
            line = f"[{src['id']:>3}] {status.upper():8} {src['name'][:60]}"
            print(line if args.quiet else line + "".join(f"\n        - {r}" for r in reasons)
                  + (f"\n        probe: {json.dumps(probe, default=str)[:200]}" if probe else ""))
        new = delivered = 0
        if changes and not getattr(args, "dry", False):
            conn.row_factory = tuple_row
            new, _ = save(conn, changes)
            from . import watch
            delivered = watch.deliver(conn)
    print(f"\n{len(srcs)} approved sources: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
          + f"; {new} health alert(s), {delivered} notification(s)")
    return 0


def add_parser(sub) -> None:
    h = sub.add_parser("health", help="Sources agent self-check: freshness, failures, drift, robots/terms")
    h.add_argument("--probe", action="store_true", help="look at each source once (fenced, robots respected)")
    h.add_argument("--weekly", action="store_true", help="also re-check robots.txt and terms/legal links")
    h.add_argument("--quiet", action="store_true")
    h.add_argument("--dry", action="store_true", help="only print: store no check, raise no alert (for validate)")
    h.set_defaults(func=run)
