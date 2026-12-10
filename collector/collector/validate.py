"""Source config validator: is a registry row's config complete enough for its collector to run?

One place for the rule, used everywhere a source can go wrong:
  * approve    the API and `registry approve` refuse a source whose config is invalid (so a source can no longer be
               approved with an empty config, as regelleistung.net was on 2026-12-09)
  * collect    a source with an invalid config is refused before any fetch, with the reasons, not a KeyError
  * health     the Sources agent's daily self-check lists config problems with the other findings

  python -m collector validate              every approved and proposed source
  python -m collector validate <id> [...]   only these

Plain code, no network, $0. Only keys the collectors READ without a default are required; optional keys are
checked only for their shape (a selector must parse, a regex must compile, a number must be a number).
"""
from __future__ import annotations

import re

from psycopg.rows import dict_row

TYPES_WITH_COLLECTOR = ("rss", "page_listing", "sitemap", "custom")

# required top-level config keys, per type (and per adapter for type 'custom')
REQUIRED: dict[str, tuple[str, ...]] = {
    "rss": (),
    "page_listing": ("item_selector",),
    "sitemap": ("url_pattern",),
}
ADAPTERS: dict[str, tuple[str, ...]] = {
    "document_list": ("documents",),
    "elia_ods134": (),
    "dataset_table": ("columns", "subject", "period_column", "sheet"),
    "ted_search": ("lists", "fields"),
    "elia_outages": ("datasets",),
    "grid_intel": ("base_url", "series", "events"),
    "grid_intel_agents": ("base_url",),
    "json_series": ("endpoints", "provider", "subject", "frequency"),
    "entsoe": ("queries",),
    "consultations": ("site", "listing_url"),
    "elia_capacity_bids": (),          # collector/collector/capacity.py (ods207, ods206); optional "days"
}
SELECTORS = ("item_selector", "link_selector", "title_selector", "date_selector", "content_selector")
REGEXES = ("url_pattern", "index_pattern")
INTS = ("pages", "days", "days_back", "max_chars", "pdf_max_chars", "max_age_days", "limit", "max_records")
GROUPS = ("market", "regulation", "companies", "news")


def problems(src: dict) -> list[str]:
    """Plain-language reasons this source cannot be collected as configured; [] = fine."""
    out: list[str] = []
    typ, cfg = src.get("type"), src.get("config") or {}
    if not isinstance(cfg, dict):
        return ["config is not a JSON object"]
    if typ not in TYPES_WITH_COLLECTOR:
        return [f"there is no collector for type {typ!r} yet"]
    if typ == "custom":
        adapter = cfg.get("adapter")
        if not adapter:
            return ["type 'custom' needs config.adapter"]
        if adapter not in ADAPTERS:
            return [f"unknown adapter {adapter!r} (known: {', '.join(sorted(ADAPTERS))})"]
        need = ADAPTERS[adapter]
    else:
        need = REQUIRED[typ]
    for k in need:
        v = cfg.get(k)
        if v is None or v == "" or v == [] or v == {}:
            out.append(f"config.{k} is missing (the {cfg.get('adapter') or typ} collector needs it)")

    if any(cfg.get(k) for k in SELECTORS):
        from bs4 import BeautifulSoup
        probe = BeautifulSoup("<html><body></body></html>", "html.parser")
        for k in SELECTORS:
            if cfg.get(k):
                try:
                    probe.select(cfg[k])
                except Exception as e:
                    out.append(f"config.{k} is not a valid CSS selector: {e}")
    for k in REGEXES:
        if cfg.get(k):
            try:
                re.compile(cfg[k])
            except re.error as e:
                out.append(f"config.{k} is not a valid regex: {e}")
    for k in INTS:
        if k in cfg:
            try:
                if int(cfg[k]) < 0:
                    out.append(f"config.{k} must not be negative")
            except (TypeError, ValueError):
                out.append(f"config.{k} must be a whole number, not {cfg[k]!r}")
    if typ == "custom" and cfg.get("adapter") == "document_list":
        for i, d in enumerate(cfg.get("documents") or []):
            if not isinstance(d, dict) or not d.get("url") or not d.get("title"):
                out.append(f"config.documents[{i}] needs a url and a title")
    if typ == "page_listing" and "{page}" not in str(cfg.get("listing_url", "{page}")) and int(cfg.get("pages", 1) or 1) > 1:
        out.append("config.pages > 1 but listing_url has no {page} placeholder: every page would be the same")
    grp = src.get("collect_group")
    if grp is not None and grp not in GROUPS:
        out.append(f"collect_group {grp!r} is not one of {', '.join(GROUPS)}")
    return out


def run(args) -> int:
    from . import store
    with store.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        if args.ids:
            cur.execute("SELECT * FROM source_registry WHERE id = ANY(%s) ORDER BY id", ([int(i) for i in args.ids],))
        else:
            cur.execute("SELECT * FROM source_registry WHERE status IN ('approved', 'proposed') ORDER BY id")
        rows = cur.fetchall()
    bad = 0
    for s in rows:
        p = problems(s)
        if p:
            bad += 1
            print(f"[{s['id']}] {s['name']}  ({s['type']}, {s['status']})  INVALID")
            for line in p:
                print(f"    - {line}")
        elif not args.quiet:
            print(f"[{s['id']}] {s['name']}  ok")
    print(f"{len(rows) - bad} valid, {bad} invalid")
    return 1 if bad else 0


def add_parser(sub) -> None:
    p = sub.add_parser("validate", help="check source configs against what their collector needs ($0, no web)")
    p.add_argument("ids", nargs="*", help="registry ids (default: every approved and proposed source)")
    p.add_argument("--quiet", action="store_true", help="print only invalid sources")
    p.set_defaults(func=run)
