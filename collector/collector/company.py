"""Follow a company through its own links: portal, news, press, consultation answers, position papers.

  python -m collector company add "smartEn" --country EU --as bram
  python -m collector company link "smartEn" https://smarten.eu/news/feed/ --kind news --as bram [--dry-run]
  python -m collector company sources ["smartEn"]
  python -m collector company import /app/common/market_party_sources.json --as andraz [--dry-run] [--only ENGIE]

'link' runs the onboarding agent on the URL (domain fence, robots.txt, terms links, type, preview) and, if it
passes, writes a PROPOSED registry source tied to the company. Nothing is collected until someone else approves
it (four-eyes): python -m collector registry approve <id> --as ana --reason "..."
Companies only: a name that looks like a person is refused by the database.

'import' does the same for every entry of a source manifest (a reviewed JSON file, see
common/market_party_sources.json), so teammates can rebuild the same proposals on their own database. Per entry,
in this order, and it stops at the first check that fails (nothing is written for that entry):
  1. the company must be tracked (company add / scripts/add_market_parties.sql)
  2. duplicate check: a registry source with the same start URL is reused (linked if needed), never added again
  3. the config must pass validate.py (the same rule approve and collect use)
  4. a PREVIEW with the real collector for its type (domain fence, robots.txt, pacing): at least one item with
     real text, else "no collectable content"
  5. the onboarding agent writes the PROPOSED row (it re-checks robots.txt and lists the terms links); the
     manifest's type and config are set on that row and it is tied to the company with the manifest's kind and
     relation (own / subsidiary / parent publisher) in the link note
Entries under "not_registered" are listed with their reason and never written.
"""
from __future__ import annotations

import contextlib
import io
import itertools
import json
import re
from argparse import Namespace
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from . import docs, onboard, store, validate


def _company(conn, name: str):
    return conn.execute("""SELECT id, name FROM companies WHERE lower(name) = lower(%s)
                           UNION ALL
                           SELECT c.id, c.name FROM entity_aliases a JOIN companies c ON c.id = canonical_entity(a.entity_id)
                           WHERE lower(a.alias) = lower(%s) LIMIT 1""", (name, name)).fetchone()


def add(args) -> int:
    with store.connect() as conn:
        eid = conn.execute("SELECT add_company(%s, %s, %s, %s)",
                           (args.by.lower(), args.name, args.country, args.description)).fetchone()[0]
        conn.commit()
    print(f"company '{args.name}' is bubble {eid}; now link its pages: collector company link \"{args.name}\" <url> "
          f"--kind news|press|portal|consultation|positions --as {args.by}")
    return 0


def link(args) -> int:
    with store.connect() as conn:
        c = _company(conn, args.company)
        conn.rollback()
    if not c:
        print(f"no tracked company '{args.company}': add it first (collector company add \"{args.company}\" --as ...)")
        return 1
    code = onboard.run(Namespace(url=args.url, source=None, publisher=args.publisher or c[1],
                                 name=args.name or f"{c[1]}: {args.kind} ({args.url})", by=args.by,
                                 robots_exempt_reason=None, dry_run=args.dry_run))
    if code != 0 or args.dry_run:
        return code
    with store.connect() as conn:
        sid = conn.execute("SELECT id FROM source_registry WHERE start_url = %s ORDER BY id DESC LIMIT 1",
                           (args.url,)).fetchone()[0]
        conn.execute("SELECT link_company_source(%s, %s, %s, %s, %s)",
                     (args.by.lower(), c[0], sid, args.kind, "via the onboarding agent"))
        conn.commit()
    print(f"  tied source {sid} to company '{c[1]}' ({args.kind}). It stays PROPOSED until someone other than "
          f"{args.by} approves it.")
    return 0


def sources(args) -> int:
    with store.connect() as conn:
        rows = conn.execute("""
            SELECT c.name, l.kind, r.id, r.status, r.start_url, l.added_by,
                   (SELECT count(*) FROM sources s WHERE s.registry_id = r.id) AS docs
            FROM current_company_sources l JOIN companies c ON c.id = l.company_id
            JOIN source_registry r ON r.id = l.registry_id
            WHERE %s::text IS NULL OR lower(c.name) = lower(%s) ORDER BY c.name, r.id""",
                            (args.company, args.company)).fetchall()
    for r in rows:
        print(f"{r[0]:<20} {r[1]:<13} source {r[2]:<4} {r[3]:<9} docs {r[6]:<4} {r[4]}  (added by {r[5]})")
    if not rows:
        print("no company sources yet")
    return 0


RELATIONS = ("own", "subsidiary", "parent")
COLLECTORS = {"rss": docs.rss, "page_listing": docs.page_listing, "sitemap": docs.sitemap}
MOJIBAKE = re.compile("Ã[\u0080-¿]|â\u0080")      # UTF-8 read as Latin-1: 'é' -> 'Ã©', '’' -> 'â\x80\x99'


def _preview(src: dict, n: int = 2, min_chars: int = 200) -> tuple[list[str], str | None]:
    """Run the source's real collector for at most n items, store nothing. (lines, None) or (lines, why not)."""
    fn = docs.document_list if src["type"] == "custom" and src["config"].get("adapter") == "document_list" \
        else COLLECTORS.get(src["type"])
    if fn is None:
        return [], f"no preview for type {src['type']!r}"
    lines, out = [], io.StringIO()
    try:
        with contextlib.redirect_stdout(out):                    # the collectors print their skips
            got = list(itertools.islice(fn({**src, "max_items": n}), n))
    except Exception as e:
        return [], f"the collector failed: {type(e).__name__}: {e}"[:300]
    for d in got:
        lines.append(f"{d.published_at.date() if d.published_at else '(no date)'} | {d.title[:70]} | "
                     f"{len(d.text)} chars | {d.url}")
    if not any(len(d.text.strip()) >= min_chars for d in got):
        skipped = " ".join(out.getvalue().split())[:250]
        return lines, f"no collectable content: {len(got)} item(s), none with {min_chars}+ chars of text" + \
            (f" (collector said: {skipped})" if skipped else "")
    garbled = sum(len(MOJIBAKE.findall(d.title + " " + d.text)) for d in got)
    if garbled >= 3:
        return lines, (f"text is read with the wrong character set ({garbled} garbled characters such as 'Ã©'): the "
                       "site does not declare its encoding, so storing it would store broken text. Needs a collector "
                       "fix (decode by the page's own charset) before this source is proposed")
    return lines, None


def _import_one(e: dict, d: dict, by: str, dry_run: bool) -> dict:
    res = {"company": e["company"], "url": e["start_url"], "kind": e["kind"], "relation": e.get("relation")}
    if e.get("relation") not in RELATIONS:
        return {**res, "result": "rejected", "why": f"relation must be one of {RELATIONS}"}
    with store.connect() as conn:
        c = _company(conn, e["company"])
        dup = conn.execute("SELECT id, status FROM source_registry WHERE start_url = %s OR name = %s ORDER BY id LIMIT 1",
                           (e["start_url"], e["name"])).fetchone()
        linked = dup and conn.execute("SELECT 1 FROM current_company_sources WHERE company_id = %s AND registry_id = %s",
                                      (c[0], dup[0])).fetchone() if c else None
        conn.rollback()
    if not c:                                                                      # 1
        return {**res, "result": "rejected", "why": "not a tracked company: add it first"}
    if dup:                                                                        # 2
        if not linked and not dry_run:
            with store.connect() as conn:
                conn.execute("SELECT link_company_source(%s, %s, %s, %s, %s)",
                             (by, c[0], dup[0], e["kind"], f"relation: {e['relation']}; from the source manifest"))
                conn.commit()
        return {**res, "result": "exists", "registry_id": dup[0], "status": dup[1],
                "why": "already registered" + ("" if linked else (" (would link it)" if dry_run else "; linked now"))}

    host = urlsplit(e["start_url"]).hostname
    src = {"name": e["name"], "publisher": e["publisher"], "type": e["type"], "start_url": e["start_url"],
           "allowed_domains": [host], "config": e["config"], "collect_group": d.get("collect_group", "companies"),
           "max_items": e.get("max_items", d.get("max_items", 20)),
           "min_interval_s": e.get("min_interval_s", d.get("min_interval_s", 1.5))}
    bad = validate.problems(src)                                                   # 3
    if bad:
        return {**res, "result": "rejected", "why": "config invalid: " + "; ".join(bad)}
    lines, why = _preview(src)                                                     # 4
    res["preview"] = lines
    if why:
        return {**res, "result": "rejected", "why": why}
    if dry_run:
        return {**res, "result": "would propose"}

    out = io.StringIO()                                                            # 5
    with contextlib.redirect_stdout(out):
        code = onboard.run(Namespace(url=e["start_url"], source=None, publisher=e["publisher"], name=e["name"],
                                     by=by, robots_exempt_reason=None, dry_run=False))
    if code != 0:
        log = [ln.strip() for ln in out.getvalue().splitlines() if "STOPPED" in ln or "DISALLOWED" in ln or "REFUSED" in ln]
        return {**res, "result": "rejected", "why": "onboarding agent refused: " + (" ".join(log) or f"exit {code}")}
    with store.connect() as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.actor', %s, true), set_config('app.reason', %s, true)",
                         (by, "type and config from the reviewed source manifest (common/market_party_sources.json)"))
            sid = conn.execute("SELECT id FROM source_registry WHERE start_url = %s AND status = 'proposed' "
                               "ORDER BY id DESC LIMIT 1", (e["start_url"],)).fetchone()[0]
            manifest_note = {"relation": e["relation"], "page_url": e.get("page_url"), "note": e.get("note"),
                             "kind": e["kind"], "preview": lines}
            conn.execute("""UPDATE source_registry
                            SET type = %s, config = config || %s, schedule = %s, max_items = %s, min_interval_s = %s,
                                collect_group = %s,
                                onboarding_report = coalesce(onboarding_report, '{}') || jsonb_build_object('manifest', %s::jsonb)
                            WHERE id = %s AND status = 'proposed'""",
                         (src["type"], Jsonb(src["config"]), e.get("schedule", d.get("schedule", "daily")),
                          src["max_items"], src["min_interval_s"], src["collect_group"], Jsonb(manifest_note), sid))
            conn.execute("SELECT link_company_source(%s, %s, %s, %s, %s)",
                         (by, c[0], sid, e["kind"], f"relation: {e['relation']}; {e.get('note') or ''}".strip("; ")[:500]))
    return {**res, "result": "proposed", "registry_id": sid}


def import_manifest(args) -> int:
    with open(args.file, encoding="utf-8") as f:
        m = json.load(f)
    by = args.by.lower()
    with store.connect() as conn:
        ok = conn.execute("SELECT user_can(%s, 'propose') AND user_can(%s, 'onboard')", (by, by)).fetchone()[0]
        conn.rollback()
    if not ok:
        print(f"REFUSED: {by} needs the 'propose' and 'onboard' permissions")
        return 1
    only = {o.lower() for o in args.only or []}
    entries = [e for e in m["sources"] if not only or e["company"].lower() in only]
    print(f"{'DRY RUN: ' if args.dry_run else ''}{len(entries)} source(s) from {args.file}, as {by}\n")
    results = []
    for e in entries:
        r = _import_one(e, m.get("defaults", {}), by, args.dry_run)
        if r["result"] == "rejected" and e.get("blocked_by"):
            r["why"] += f"\n    known blocker: {e['blocked_by']}"
        results.append(r)
        print(f"[{r['result'].upper()}] {r['company']} ({r['kind']}, {r['relation']}) {r['url']}"
              + (f"  -> source {r['registry_id']}" if r.get("registry_id") else "")
              + (f"\n    why: {r['why']}" if r.get("why") else ""))
        for ln in r.get("preview", []):
            print(f"    - {ln}")
    for n in m.get("not_registered", []):
        if not only or n["company"].lower() in only:
            print(f"[NOT REGISTERED] {n['company']} {n['url']}\n    why: {n['reason']}")
    counts = {k: sum(1 for r in results if r["result"] == k) for k in ("proposed", "would propose", "exists", "rejected")}
    print("\n" + ", ".join(f"{v} {k}" for k, v in counts.items() if v)
          + f"; {len(m.get('not_registered', []))} listed as not registered")
    if counts["proposed"]:
        print("Every new source is PROPOSED: someone other than the proposer must approve it "
              "(python -m collector registry approve <id> --as <approver> --reason \"...\").")
    if args.json:
        print(json.dumps(results, ensure_ascii=False, default=str))
    return 1 if counts["rejected"] else 0


def add_parser(sub) -> None:
    p = sub.add_parser("company", help="follow a company through its own pages (positions, news)")
    s = p.add_subparsers(dest="company_cmd", required=True)
    a = s.add_parser("add")
    a.add_argument("name")
    a.add_argument("--country")
    a.add_argument("--description")
    a.add_argument("--as", "--by", dest="by", required=True)
    a.set_defaults(func=add)
    ln = s.add_parser("link")
    ln.add_argument("company")
    ln.add_argument("url")
    ln.add_argument("--kind", required=True, choices=["portal", "news", "press", "consultation", "positions"])
    ln.add_argument("--publisher")
    ln.add_argument("--name")
    ln.add_argument("--as", "--by", dest="by", required=True)
    ln.add_argument("--dry-run", action="store_true")
    ln.set_defaults(func=link)
    so = s.add_parser("sources")
    so.add_argument("company", nargs="?")
    so.set_defaults(func=sources)
    im = s.add_parser("import", help="propose every source of a reviewed manifest (checks, preview, then PROPOSED)")
    im.add_argument("file", help="the manifest, e.g. /app/common/market_party_sources.json")
    im.add_argument("--as", "--by", dest="by", required=True, help="your username (needs 'propose' and 'onboard')")
    im.add_argument("--only", action="append", help="only this company (repeatable)")
    im.add_argument("--dry-run", action="store_true", help="checks and previews only; write nothing")
    im.add_argument("--json", action="store_true", help="also print the results as JSON")
    im.set_defaults(func=import_manifest)
