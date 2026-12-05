"""Onboarding agent v1: "how should we integrate this URL?" Plain code, no AI model.

  python -m collector onboard <url> --as <user> --publisher NAME [--name ...] [--dry-run]
  python -m collector onboard --source <id> --as <user>       (re-check a proposed row)

What it does, in order:
  1. checks the user may onboard (permission 'onboard')
  2. fences itself to the URL's own domain
  3. robots.txt: may we fetch this URL?          (stops if not, unless a reason is given)
  4. looks for terms / licence / legal links on the site's home page (for the human to read)
  5. fetches the URL once and detects the type: rss | api_json | sitemap | atom | html page
  6. drafts the collector config for that type, and fetches a tiny sample (max 2-3 items)
  7. builds a PREVIEW of what the collector would store, plus warnings
  8. writes ONE thing: a proposed registry row with the draft config and this report
It never approves, never stores documents or claims, and never leaves the URL's domain.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from psycopg.types.json import Jsonb

from . import docs, store, web

TERMS_WORDS = re.compile(r"legal|terms|licen[cs]e|copyright|disclaimer|reuse|re-use|conditions", re.I)
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?")


# ------------------------------------------------------------------ helpers
def _src(url: str, publisher: str, type_: str, config: dict, max_items: int = 2) -> dict:
    host = urlsplit(url).hostname
    return {"id": None, "name": "(onboarding sample)", "publisher": publisher, "type": type_,
            "start_url": url, "config": config, "allowed_domains": [host],
            "max_items": max_items, "min_interval_s": 1.5}


def _terms_links(url: str, domains: list[str], page_url: str | None = None) -> list[dict]:
    """Legal/licence links from the home page, or from page_url (e.g. an article, whose footer has them)."""
    root = page_url or "{0.scheme}://{0.netloc}/".format(urlsplit(url))
    try:
        page = BeautifulSoup(web.get(root, allowed_domains=domains).text, "html.parser")
    except Exception as e:
        return [{"note": f"home page not readable: {e}"[:150]}]
    out = []
    for a in page.select("a[href]"):
        text = a.get_text(" ", strip=True)
        if TERMS_WORDS.search(text) or TERMS_WORDS.search(a["href"]):
            out.append({"text": text[:60], "url": urljoin(root, a["href"])})
    seen, unique = set(), []
    for t in out:
        if t["url"] not in seen:
            seen.add(t["url"])
            unique.append(t)
    return unique[:6]


def _detect(resp) -> str:
    ctype = resp.headers.get("Content-Type", "").lower()
    head = resp.text[:2000].lstrip()
    if "json" in ctype or head[:1] in "[{":
        return "api_json"
    if "<rss" in head:
        return "rss"
    if "<feed" in head and "Atom" in head:
        return "atom"
    if "<urlset" in head or "<sitemapindex" in head:
        return "sitemap"
    return "html"


# ------------------------------------------------------------------ RSS
def _guess_content_selector(item_url: str, domains: list[str]) -> tuple[str, int]:
    page = BeautifulSoup(web.get(item_url, allowed_domains=domains).text, "html.parser")
    for sel in ("article", "main", "[role=main]", "#content", ".content"):
        node = page.select_one(sel)
        if node and len(node.get_text(" ", strip=True)) >= 300:
            return sel, len(node.get_text(" ", strip=True))
    return "body", len(page.body.get_text(" ", strip=True)) if page.body else 0


def _rss(url: str, resp, publisher: str, report: dict) -> tuple[str, dict]:
    root = ET.fromstring(resp.content)
    items = list(root.iter("item"))
    report["feed_title"] = (root.findtext("channel/title") or "").strip()
    report["items_in_feed"] = len(items)
    host = urlsplit(url).hostname
    if not items:
        report["warnings"].append("the feed has no <item> entries")
        return "rss", {}

    links = [(i.findtext("link") or "").strip() for i in items]
    off = [l for l in links if l and urlsplit(urljoin(url, l)).hostname != host]
    if off:
        report["warnings"].append(f"{len(off)} of {len(links)} item links leave {host}; the fence will skip "
                                  f"them unless their domain is added (e.g. {urlsplit(off[0]).hostname})")
    config = {"kind": "news"}
    if links and "%3Ca" in links[0]:
        config["link_is_encoded_html"] = True

    raw_date = (items[0].findtext("pubDate") or "").strip()
    if raw_date and docs._parse_date(raw_date, {}) is None:
        report["warnings"].append(f"pubDate '{raw_date}' is not standard; set config.date_format")
    first = next((urljoin(url, l) for l in links if l and urlsplit(urljoin(url, l)).hostname == host), None)
    if first:
        sel, n = _guess_content_selector(first, [host])
        if not [t for t in report.get("terms_links", []) if t.get("url")]:
            # some home pages are only a language picker; an article page has the full footer
            report["terms_links"] = _terms_links(url, [host], page_url=first)
            print(f"  terms/legal links on the first article: {len(report['terms_links'])}"
                  + "".join(f"\n     - {t.get('text') or ''} {t.get('url') or t.get('note')}"
                            for t in report["terms_links"]))
        config["content_selector"] = sel
        report["content_selector_choice"] = f"'{sel}' gives {n} characters of text on the first article"
    return "rss", config


# ------------------------------------------------------------------ JSON API
def _records(data) -> tuple[str | None, list]:
    if isinstance(data, list):
        return "", data
    if isinstance(data, dict):
        for key in ("results", "records", "data", "items", "values"):
            if isinstance(data.get(key), list):
                return key, data[key]
        for key, val in data.items():
            if isinstance(val, list) and val and isinstance(val[0], dict):
                return key, val
    return None, []


def _api_json(url: str, resp, publisher: str, report: dict) -> tuple[str, dict]:
    path, recs = _records(resp.json())
    recs = [r for r in recs if isinstance(r, dict)][:20]
    if path is None or not recs:
        report["warnings"].append("no list of records found in the JSON")
        return "api_json", {}
    fields = {k for r in recs for k in r}
    def values(k): return [r.get(k) for r in recs if r.get(k) is not None]
    time_fields = [k for k in fields if values(k) and all(isinstance(v, str) and ISO.match(v) for v in values(k))]
    numeric = [k for k in fields if values(k) and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                       for v in values(k))]
    dims = [k for k in fields - set(time_fields) - set(numeric)
            if values(k) and all(isinstance(v, str) and len(v) <= 40 for v in values(k))
            and len(set(values(k))) <= max(2, len(recs) // 2)]
    time_field = sorted(time_fields, key=lambda k: (k not in ("datetime", "timestamp", "date", "time"), k))
    config = {
        "records_path": path,
        "time_field": time_field[0] if time_field else None,
        "dimension_fields": sorted(dims),
        "value_fields": {k: {"predicate": k, "unit": None} for k in sorted(numeric)},
        "subject_template": publisher + " " + " ".join("{" + d + "}" for d in sorted(dims)),
    }
    report["records_in_sample"] = len(recs)
    if not config["time_field"]:
        report["warnings"].append("no date/time field found: claims need happened_at")
    if numeric:
        report["warnings"].append("units are unknown: fill in value_fields.*.unit (e.g. MW, EUR/MWh)")
    else:
        report["warnings"].append("no numeric fields found: this may be documents, not measurements")
    if "limit" in url or "offset" in url:
        config["paging"] = {"style": "offset", "limit_param": "limit", "offset_param": "offset"}
    report["_records"] = recs[:3]
    return "api_json", config


def _preview_json(config: dict, recs: list) -> list[str]:
    out = []
    for r in recs:
        subject = config["subject_template"]
        for d in config["dimension_fields"]:
            subject = subject.replace("{" + d + "}", str(r.get(d, "")))
        for field, spec in list(config["value_fields"].items())[:4]:
            if r.get(field) is not None:
                out.append(f"claim: subject='{subject.strip()}' predicate='{spec['predicate']}' "
                           f"value={r[field]} unit={spec['unit']} happened_at={r.get(config['time_field'])}")
    return out[:8]


# ------------------------------------------------------------------ main
def run(args) -> int:
    with store.connect() as conn:
        actor = args.by.lower()
        if not conn.execute("SELECT user_can(%s, 'onboard')", (actor,)).fetchone()[0]:
            print(f"REFUSED: {actor} may not onboard sources (needs the 'onboard' permission)")
            return 1
        row = None
        if args.source:
            row = conn.execute("SELECT id, name, publisher, start_url, status FROM source_registry WHERE id=%s",
                               (args.source,)).fetchone()
            if not row:
                print(f"no source {args.source}")
                return 1
            if row[4] != "proposed":
                print(f"REFUSED: source {row[0]} is {row[4]}; the onboarding agent only works on proposed sources")
                return 1
        conn.rollback()

    url = args.url or row[3]
    publisher = args.publisher or (row[2] if row else None)
    if not url or not publisher:
        print("give a URL and --publisher (or --source <id>)")
        return 2
    host = urlsplit(url).hostname
    domains = [host]
    report = {"checked_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
              "checked_by": args.by.lower(), "url": url, "warnings": []}
    print(f"Onboarding {url}\n  fence: only {host}")

    # robots.txt
    if args.robots_exempt_reason:
        web.set_robots_exempt(args.robots_exempt_reason)
        report["robots"] = f"exempt, reason given by {args.by}: {args.robots_exempt_reason}"
    elif not web._robots_ok(url):
        report["robots"] = "DISALLOWED"
        print(f"  robots.txt: DISALLOWED for {url}. Stopping. (An approver may decide on an exemption; "
              f"re-run with --robots-exempt-reason \"...\" to record why.)")
        return 3
    else:
        report["robots"] = "allowed"
    print(f"  robots.txt: {report['robots']}")

    report["terms_links"] = _terms_links(url, domains)
    print(f"  terms/legal links found: {len(report['terms_links'])}"
          + "".join(f"\n     - {t.get('text') or ''} {t.get('url') or t.get('note')}" for t in report["terms_links"]))

    try:
        resp = web.get(url, allowed_domains=domains)
    except Exception as e:      # an error page is a finding for the approver, not a crash
        code = getattr(getattr(e, "response", None), "status_code", None)
        print(f"  STOPPED: the URL answered {f'HTTP {code}' if code else type(e).__name__}; nothing was written. "
              "Check the address and its parameters (do not work around 403/401: that means no).")
        return 4
    kind = _detect(resp)
    print(f"  detected type: {kind}")
    config, preview = {}, []
    if kind == "rss":
        kind, config = _rss(url, resp, publisher, report)
        try:
            for d in docs.rss(_src(url, publisher, "rss", config)):
                preview.append(f"document: {d.published_at} | {d.title[:70]} | {len(d.text)} chars | {d.url}")
        except Exception as e:
            report["warnings"].append(f"sample collection failed: {e}"[:200])
    elif kind == "api_json":
        kind, config = _api_json(url, resp, publisher, report)
        preview = _preview_json(config, report.pop("_records", [])) if config else []
    elif kind == "html":
        soup = BeautifulSoup(resp.text, "html.parser")
        feeds = [urljoin(url, l["href"]) for l in soup.select('link[rel=alternate][href]')
                 if "rss" in (l.get("type") or "") or "atom" in (l.get("type") or "")]
        if feeds:
            report["warnings"].append("this page advertises feeds; onboard one of them instead: " + ", ".join(feeds[:3]))
        else:
            report["warnings"].append("an HTML page: selectors for a page_listing are needed (onboarding v2, "
                                      "with a model, will draft them)")
        kind = "page_listing"
    else:
        report["warnings"].append(f"type '{kind}' has no collector yet")
        kind = "custom" if kind not in ("sitemap",) else "sitemap"
    web.set_robots_exempt(None)
    if args.robots_exempt_reason:
        config["robots_exempt_reason"] = args.robots_exempt_reason

    report["detected_type"] = kind
    report["draft_config"] = config
    report["preview"] = preview
    print("  draft config:\n" + "\n".join("     " + ln for ln in json.dumps(config, indent=2).splitlines()))
    print("  PREVIEW (nothing stored):" + "".join(f"\n     - {p}" for p in preview) if preview else "  PREVIEW: (empty)")
    if report["warnings"]:
        print("  warnings:" + "".join(f"\n     ! {w}" for w in report["warnings"]))

    if args.dry_run:
        print("  dry run: nothing written")
        return 0

    name = args.name or (f"{publisher}: {report.get('feed_title')}" if report.get("feed_title") else f"{publisher}: {url}")
    terms = "; ".join(t.get("url", "") for t in report["terms_links"] if t.get("url"))
    legal = f"robots.txt: {report['robots']}. Terms links to read before approving: {terms or 'none found'}"
    with store.connect() as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.actor', %s, true), set_config('app.reason', %s, true)",
                         (args.by, "drafted by the onboarding agent v1"))
            if row:
                conn.execute("""UPDATE source_registry SET type=%s, config=%s, legal_notes=%s, onboarding_report=%s
                                WHERE id=%s""", (kind, Jsonb(config), legal, Jsonb(report), row[0]))
                sid = row[0]
            else:
                sid = conn.execute(
                    """INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains, config,
                                                    legal_notes, owner, onboarding_report)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                    (name[:200], publisher, kind, url, domains, Jsonb(config),
                     legal,
                     args.by.lower(), Jsonb(report))).fetchone()[0]
    print(f"  wrote PROPOSED source {sid}: '{name[:80]}'. An approver must review and approve it.")
    return 0


def add_parser(sub) -> None:
    o = sub.add_parser("onboard", help="check a new URL and draft a proposed source (never approves)")
    o.add_argument("url", nargs="?")
    o.add_argument("--source", type=int, help="re-check an existing proposed source")
    o.add_argument("--publisher")
    o.add_argument("--name")
    o.add_argument("--as", "--by", dest="by", required=True, help="your username (needs 'onboard')")
    o.add_argument("--robots-exempt-reason", help="only if a person decided robots.txt does not apply, and why")
    o.add_argument("--dry-run", action="store_true", help="check and preview only; write nothing")
    o.set_defaults(func=run)
