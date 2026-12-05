"""Users from role starter packs (migration 22).

  python -m collector user packs                                   list the packs
  python -m collector user onboard rita --name "Rita" --pack reg-affairs --as admin [--access viewer]
  python -m collector user show rita                               pack, watches, starter questions

Onboarding creates the user (if new) and the pack's watches, through the database function
onboard_user(): only someone with manage_users may do it, a pack never makes an admin, and every
onboarding is logged in user_onboarding_log. The person can change everything afterwards.
"""
from __future__ import annotations

from . import store


def packs(args) -> int:
    with store.connect() as conn:
        for key, job, desc, digest, ch, watches in conn.execute(
                "SELECT key, job_title, description, digest, default_channel, watches FROM role_packs ORDER BY key"):
            print(f"{key:12} {job}: {desc}\n             watches: {', '.join(w['name'] for w in watches)} "
                  f"| digest: {digest.get('period')}, {digest.get('headlines')} headlines | channel: {ch}")
    return 0


def onboard(args) -> int:
    with store.connect() as conn:
        try:
            user, created, ids = conn.execute("SELECT * FROM onboard_user(%s, %s, %s, %s, %s)",
                                              (args.by.lower(), args.username, args.name, args.pack,
                                               args.access)).fetchone()
            conn.commit()
        except Exception as e:
            conn.rollback()
            print(f"REFUSED: {getattr(getattr(e, 'diag', None), 'message_primary', None) or e}")
            return 1
        from . import watch
        n = watch.deliver(conn) if ids else 0
    print(f"{'created' if created else 'updated'} {user} from pack '{args.pack}': {len(ids)} new watch(es) {ids}, "
          f"{n} existing alert(s) delivered to the new watches")
    return show_user(conn=None, username=user)


def show_user(conn=None, username: str = "") -> int:
    with store.connect() as conn:
        row = conn.execute("""SELECT u.display_name, u.job_title, u.role, p.key, p.starter_questions, p.digest
                              FROM app_users u LEFT JOIN role_packs p ON p.key = u.role_pack
                              WHERE u.username = %s""", (username.lower(),)).fetchone()
        if not row:
            print("no such user"); return 1
        name, job, role, pack, qs, digest = row
        print(f"\n{name} ({job}), access: {role}, pack: {pack or '-'}")
        for wid, wname, ch, timing in conn.execute(
                "SELECT id, name, channel, timing FROM watches WHERE owner = %s AND active ORDER BY id", (username.lower(),)):
            print(f"  watch {wid}: {wname}  [{ch}, {timing}]")
        if digest:
            print(f"  digest: {digest.get('period')}, {digest.get('headlines')} headlines. Style: {digest.get('style')}")
        for q in qs or []:
            print(f"  ? {q}")
    return 0


def add_parser(sub) -> None:
    u = sub.add_parser("user", help="users from role starter packs")
    us = u.add_subparsers(dest="user_cmd", required=True)
    us.add_parser("packs").set_defaults(func=packs)
    o = us.add_parser("onboard")
    o.add_argument("username")
    o.add_argument("--name", default="")
    o.add_argument("--pack", required=True)
    o.add_argument("--access", default="viewer", choices=["viewer", "proposer", "approver"])
    o.add_argument("--as", "--by", dest="by", required=True)
    o.set_defaults(func=onboard)
    s = us.add_parser("show")
    s.add_argument("username")
    s.set_defaults(func=lambda a: show_user(username=a.username))
