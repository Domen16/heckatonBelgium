"""Registry commands: list, show, propose, approve, reject, disable.

Every change runs in a transaction that first says who acts and why:
    SET LOCAL app.actor = ...; SET LOCAL app.reason = ...;
The database triggers (db/init/05_source_registry.sql) enforce the rules and write the log;
this file only collects your input and prints results.
"""
from __future__ import annotations

import json

from psycopg.rows import dict_row

from . import store


def _as(conn, actor: str, reason: str | None):
    conn.execute("SELECT set_config('app.actor', %s, true), set_config('app.reason', %s, true)",
                  (actor, reason or ""))


def list_sources(args) -> int:
    with store.connect() as conn, conn.cursor() as cur:
        cur.execute("""SELECT r.id, r.status, r.type, r.schedule, r.name,
                              (SELECT max(started_at) FROM collector_runs c WHERE c.source_id = r.id) AS last_run
                       FROM source_registry r ORDER BY r.id""")
        print(f"{'id':>3}  {'status':9} {'type':13} {'schedule':8} {'last run':16}  name")
        for i, st, ty, sch, name, last in cur:
            print(f"{i:>3}  {st:9} {ty:13} {sch:8} {last.strftime('%Y-%m-%d %H:%M') if last else '-':16}  {name}")
    return 0


def show(args) -> int:
    with store.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM source_registry WHERE id = %s", (args.id,))
        row = cur.fetchone()
        if not row:
            print(f"no source {args.id}")
            return 1
        for k, v in row.items():
            print(f"  {k:17} {json.dumps(v, indent=2, ensure_ascii=False) if k in ('config', 'onboarding_report') else v}")
        cur.execute("""SELECT at, old_status, new_status, actor, reason FROM source_approval_log
                       WHERE source_id = %s ORDER BY id""", (args.id,))
        print("  history:")
        for r in cur:
            print(f"    {r['at']:%Y-%m-%d %H:%M}  {r['old_status'] or '(new)':9} -> {r['new_status']:9}"
                  f"  by {r['actor']}  {('— ' + r['reason']) if r['reason'] else ''}")
    return 0


def propose(args) -> int:
    with store.connect() as conn:
        with conn.transaction():
            _as(conn, args.by, args.reason)
            cur = conn.execute(
                """INSERT INTO source_registry (name, publisher, type, start_url, allowed_domains,
                                               schedule, config, legal_notes, owner)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (args.name, args.publisher, args.type, args.url, args.domains.split(","),
                 args.schedule, args.config, args.legal, args.owner))
            new_id = cur.fetchone()[0]
    print(f"proposed source {new_id}: {args.name}  (it will not be collected until approved)")
    return 0


def set_status(new_status: str):
    def run(args) -> int:
        with store.connect() as conn:
            if new_status == "approved":            # only a config its collector can run may be approved
                from psycopg.rows import dict_row
                from . import validate
                with conn.cursor(row_factory=dict_row) as cur:
                    src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (args.id,)).fetchone()
                conn.rollback()
                bad = validate.problems(src) if src else []
                if bad:
                    print(f"source {args.id} NOT approved: its config is invalid")
                    for line in bad:
                        print(f"  - {line}")
                    return 1
            with conn.transaction():
                _as(conn, args.by, args.reason)
                cur = conn.execute("UPDATE source_registry SET status = %s WHERE id = %s RETURNING name",
                                   (new_status, args.id))
                row = cur.fetchone()
        print(f"source {args.id} ({row[0]}) is now {new_status}, by {args.by}" if row else f"no source {args.id}")
        return 0 if row else 1
    return run


def _friendly(fn):
    """Show the database's refusal as one line instead of a Python traceback."""
    import psycopg

    def run(args) -> int:
        try:
            return fn(args)
        except psycopg.Error as e:
            print(f"REFUSED by the database: {e.diag.message_primary or e}")
            return 1
    return run


def add_parser(sub) -> None:
    reg = sub.add_parser("registry", help="list / show / propose / approve / reject / disable sources")
    rsub = reg.add_subparsers(dest="action", required=True)

    rsub.add_parser("list").set_defaults(func=list_sources)
    s = rsub.add_parser("show")
    s.add_argument("id", type=int)
    s.set_defaults(func=show)

    p = rsub.add_parser("propose")
    p.add_argument("--name", required=True)
    p.add_argument("--publisher", required=True)
    p.add_argument("--type", required=True, choices=["rss", "api_json", "page_listing", "sitemap", "custom"])
    p.add_argument("--url", required=True, help="start URL")
    p.add_argument("--domains", required=True, help="comma list, e.g. www.creg.be")
    p.add_argument("--schedule", default="manual", choices=["hourly", "daily", "weekly", "manual"])
    p.add_argument("--config", default="{}", help="JSON settings for the collector type")
    p.add_argument("--legal", help="why collecting this is okay")
    p.add_argument("--owner")
    p.add_argument("--as", "--by", dest="by", required=True, help="your username, e.g. bram (checked against app_users)")
    p.add_argument("--reason")
    p.set_defaults(func=_friendly(propose))

    for action, status in (("approve", "approved"), ("reject", "rejected"),
                           ("disable", "disabled"), ("reopen", "proposed")):
        a = rsub.add_parser(action)
        a.add_argument("id", type=int)
        a.add_argument("--as", "--by", dest="by", required=True, help="your username, e.g. ana (checked against app_users)")
        a.add_argument("--reason", required=action in ("approve", "reject", "disable"))
        a.set_defaults(func=_friendly(set_status(status)))
