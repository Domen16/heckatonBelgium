"""Follow a company through its own links: portal, news, press, consultation answers, position papers.

  python -m collector company add "smartEn" --country EU --as bram
  python -m collector company link "smartEn" https://smarten.eu/news/feed/ --kind news --as bram [--dry-run]
  python -m collector company sources ["smartEn"]

'link' runs the onboarding agent on the URL (domain fence, robots.txt, terms links, type, preview) and, if it
passes, writes a PROPOSED registry source tied to the company. Nothing is collected until someone else approves
it (four-eyes): python -m collector registry approve <id> --as ana --reason "..."
Companies only: a name that looks like a person is refused by the database.
"""
from __future__ import annotations

from argparse import Namespace

from . import onboard, store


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
