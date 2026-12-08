"""Personal watches: each person's "agent" is a saved filter over the shared changes.

  python -m collector watch templates
  python -m collector watch create --as ana --from-template afrr-po --name "My aFRR watch" [--price-above 400] ...
  python -m collector watch list [--as ana]
  python -m collector watch disable <id> --as ana
  python -m collector watch match              (deliver changes to watches; `detect` also does this)
  python -m collector feed --as ana [--unread] [--mark-read]

A watch never fetches anything and can only name APPROVED sources. Wanting a new source
means proposing it (onboard / registry propose), which goes through approval.
Instant watches are told on their channel (common/channels.py: feed, log, email stub, Teams for real,
WhatsApp simulated); every delivery is written to delivery_log. Daily/weekly watches get the digest.
"""
from __future__ import annotations

import json

from psycopg.types.json import Jsonb

from common import channels
from common.names import norm, other_names

from . import store

SEVERITY = {"info": 0, "notable": 1, "major": 2}
DOC_RULES = ("new_document", "document_version")
TOPIC_RULES = (*DOC_RULES, "graph_fact", "topic_deadline", "topic_decision", "position_change", "company_statement",
               "procurement_deadline", "procurement_award", "outage_new", "outage_update",
               "tech_signal", "geo_signal", "financial_fact", "grid_mix",
               "news_story")          # rules whose text is checked against a watch's topics
FIELDS = ("topics", "publishers", "products", "regions", "rules")


def _csv(v: str | None) -> list[str] | None:
    return None if v is None else [x.strip() for x in v.split(",") if x.strip()]


def _can(conn, user: str, perm: str) -> bool:
    return bool(conn.execute("SELECT user_can(%s, %s)", (user, perm)).fetchone()[0])


# ------------------------------------------------------------------ matching
def matches(w: dict, c: dict, doc_text: str) -> str | None:
    """None if the change is for this watch, else the reason it is not (handy when explaining)."""
    if SEVERITY[c["severity"]] < SEVERITY[w["min_severity"]]:
        return f"severity {c['severity']} < {w['min_severity']}"
    # A fact the graph read from a document belongs to the document family: a watch that follows new
    # documents also gets the verified facts in them (still filtered by its topics, publishers, severity).
    doc_family = c["rule"] == "graph_fact" and "new_document" in (w["rules"] or [])
    if c["rule"] == "source_health" and "source_health" not in (w["rules"] or []):
        return "source health goes only to watches that ask for it"      # plumbing, not market news
    if w["rules"] and c["rule"] not in w["rules"] and not doc_family:
        return f"rule {c['rule']} not watched"
    pubs = w.get("_publishers") or {norm(p) for p in w["publishers"]}
    if w["publishers"] and norm(c["publisher"] or "") not in pubs:
        return f"publisher {c['publisher']} not watched"
    if w["regions"] and not set(w["regions"]) & set(c["regions"]):
        return "region"
    if w["products"] and not set(w["products"]) & set(c["products"]):
        return "product"
    if w.get("companies") and not set(w["companies"]) & c.get("_entities", set()):
        return "not about a watched company"
    if w.get("topic_keys") and not set(w["topic_keys"]) & c.get("_topics", set()):
        return "not about a watched topic"
    if w["topics"] and c["rule"] in TOPIC_RULES:
        text = f"{c['title'] or ''} {doc_text}"
        low, words = text.lower(), f" {norm(text)} "
        # the watch's own words as before; their other names (from the resolver) as whole words only
        if not (any(t.lower() in low for t in w["topics"])
                or any(f" {a} " in words for a in w.get("_aliases", ()))):
            return "no watched topic in the document"
    o, v = w["overrides"], c["new_value"]
    if v is not None:
        if c["rule"] == "price_spike" and "price_above" in o and v < o["price_above"]:
            return f"peak {v:g} below personal threshold {o['price_above']}"
        if c["rule"] == "negative_price" and "price_below" in o and v > o["price_below"]:
            return f"low {v:g} above personal threshold {o['price_below']}"
        if c["rule"] == "imbalance_extreme" and "imbalance_above" in o and abs(v) < o["imbalance_above"]:
            return f"imbalance {v:g} within personal threshold {o['imbalance_above']}"
    return None


def deliver(conn) -> int:
    """Match every active watch against every change; new matches become notifications."""
    cols = ["id", "owner", "name", "min_severity", "channel", "timing", "overrides", "companies", "topic_keys", *FIELDS]
    watches = [dict(zip(cols, r)) for r in conn.execute(f"SELECT {', '.join(cols)} FROM watches WHERE active")]
    for w in watches:      # "CREG" also means "Commissie voor de Regulering van de Elektriciteit en het Gas", etc.
        w["_publishers"] = {norm(p) for p in other_names(conn, w["publishers"])}
        w["_aliases"] = {a for a in (norm(x) for x in other_names(conn, w["topics"]) - set(w["topics"])) if len(a) >= 3}
    ccols = ["id", "rule", "severity", "publisher", "regions", "products", "title", "new_value", "summary", "source_ids",
             "supersedes", "baseline"]
    # approved_changes = the latest version of each change, from sources approved right now
    changes = [dict(zip(ccols, r)) for r in conn.execute(f"SELECT {', '.join(ccols)} FROM approved_changes ORDER BY id")]
    if any(w["companies"] for w in watches):
        _change_entities(conn, changes)
    if any(w["topic_keys"] for w in watches):
        _change_topics(conn, changes)
    earlier = {(w, c): read for w, c, read in conn.execute(
        "SELECT watch_id, change_id, read_at FROM notifications WHERE change_id = ANY(%s)",
        ([c["supersedes"] for c in changes if c["supersedes"]],))}
    texts = {sid: t for sid, t in conn.execute(
        "SELECT id, coalesce(raw_text, '') FROM approved_sources WHERE id = ANY(%s)",
        ([s for c in changes if c["rule"] in DOC_RULES for s in c["source_ids"]],))}
    new, outbox = 0, []
    with conn.transaction():
        for w in watches:
            for c in changes:
                # a graph fact is judged on the fact itself (its summary and quote), not the whole document
                if c["rule"] in ("graph_fact", "topic_deadline", "topic_decision", "position_change", "company_statement"):
                    text = c["summary"] or ""
                else:
                    text = " ".join(texts.get(s, "") for s in c["source_ids"][-1:])
                if c["new_value"] is not None:
                    c["new_value"] = float(c["new_value"])
                if matches(w, c, text) is not None:
                    continue
                # A correction replaces the earlier alert in the same feed: it keeps that alert's
                # read/unread state, so the person is not alerted twice for one event.
                is_fix = (w["id"], c["supersedes"]) in earlier
                cur = conn.execute("""INSERT INTO notifications (watch_id, change_id, owner, read_at) VALUES (%s,%s,%s,%s)
                                      ON CONFLICT (watch_id, change_id) DO NOTHING""",
                                   (w["id"], c["id"], w["owner"], earlier.get((w["id"], c["supersedes"]))))
                # instant watches are told right away on their channel; daily/weekly ones get the digest
                if cur.rowcount and w["channel"] != "feed" and w["timing"] == "instant":
                    outbox.append((w, c, is_fix))
                new += cur.rowcount
    # Send AFTER the notifications are saved: a slow or failing channel never loses a feed item.
    if outbox:
        srcs = {sid: (pub, title, url) for sid, pub, title, url in conn.execute(
            "SELECT id, publisher, title, url FROM approved_sources WHERE id = ANY(%s)",
            ([s for _, c, _ in outbox for s in c["source_ids"]],))}
        with conn.transaction():
            for w, c, is_fix in outbox:
                r = channels.send(conn, w["owner"], w["channel"], alert_message(w, c, is_fix, srcs),
                                  watch_id=w["id"], change_id=c["id"])
                print(f"  -> {w['owner']} via {r['target']}: {r['status']} ({r['detail']})")
    return new


def _change_entities(conn, changes: list[dict]) -> None:
    """Which graph bubbles (companies, regulators, ...) each change is about, for company watches:
    a graph fact -> both ends of its lines; a document -> what the graph read in it; data -> lines built from it."""
    rel = {}
    for cid, ids in conn.execute("""SELECT id, baseline->'relation_ids' FROM approved_changes
                                    WHERE rule = 'graph_fact' AND id = ANY(%s)""", ([c["id"] for c in changes],)):
        rel[cid] = [int(x) for x in (ids or [])]
    by_rel = {r: {s, o} for r, s, o in conn.execute(
        "SELECT id, subject_cid, object_cid FROM graph_lines WHERE id = ANY(%s)", ([x for v in rel.values() for x in v],))}
    by_src: dict = {}
    for sid, s_, o in conn.execute("""SELECT source_id, subject_cid, object_cid FROM graph_lines
                                      WHERE source_id = ANY(%s)""", ([s for c in changes for s in c["source_ids"]],)):
        by_src.setdefault(sid, set()).update((s_, o))
    by_chg: dict = {}
    for chg, s_, o in conn.execute("SELECT change_id, subject_cid, object_cid FROM graph_lines WHERE change_id = ANY(%s)",
                                   ([c["id"] for c in changes],)):
        by_chg.setdefault(chg, set()).update((s_, o))
    for c in changes:
        ents = set().union(*(by_rel.get(r, set()) for r in rel.get(c["id"], [])))
        if c["rule"] in DOC_RULES:
            ents |= set().union(*(by_src.get(s, set()) for s in c["source_ids"]))
        ents |= by_chg.get(c["id"], set())
        ents |= {int(x) for x in (c.get("baseline") or {}).get("company_ids") or []}   # Companies agent alerts
        c["_entities"] = ents


def _change_topics(conn, changes: list[dict]) -> None:
    """Which topics (Topics agent keys) each change is about: topic alerts carry theirs; a document has the
    topics the Topics agent gave it; a data alert follows its products (aFRR -> afrr, imbalance -> balancing)."""
    by_doc: dict = {}
    for sid, key in conn.execute("SELECT source_id, topic_key FROM approved_document_topics WHERE source_id = ANY(%s)",
                                 ([s for c in changes for s in c["source_ids"]],)):
        by_doc.setdefault(sid, set()).add(key)
    by_product: dict = {}
    for key, products, parent in conn.execute("SELECT key, products, parent FROM topics"):
        for p in products or []:
            by_product.setdefault(p, set()).update({key} | ({parent} if parent else set()))
    for c in changes:
        t = set((c.get("baseline") or {}).get("topics") or [])
        if c["rule"] in DOC_RULES:
            t |= set().union(*(by_doc.get(s, set()) for s in c["source_ids"]))
        t |= set().union(*(by_product.get(p, set()) for p in c["products"] or []))
        c["_topics"] = t


def company_ids(conn, names: list[str]) -> tuple[list[int], list[str]]:
    """Tracked companies (companies view) by any of their names -> (ids, names not found)."""
    ids, missing = [], []
    for n in names:
        row = conn.execute("""SELECT c.id FROM companies c WHERE c.id IN (
                                  SELECT canonical_entity(entity_id) FROM entity_aliases WHERE alias_norm = %s)
                              OR lower(c.name) = lower(%s) LIMIT 1""", (norm(n), n)).fetchone()
        (ids.append(row[0]) if row else missing.append(n))
    return ids, missing


def alert_message(w: dict, c: dict, is_fix: bool, srcs: dict) -> channels.Message:
    """One change as a channel message: the summary, how it was checked, and its source links."""
    links = []
    for sid in c["source_ids"][-2:]:
        if sid in srcs:
            pub, title, url = srcs[sid]
            links.append((pub if c["rule"] not in TOPIC_RULES else f"{pub}: {(title or '')[:50]}", url))
    check = ("verified: a second model checked the quote against the document" if c["rule"] == "graph_fact"
             else "checked by code against approved data")
    return channels.Message(
        kind="alert", severity=c["severity"],
        title=("CORRECTION: " if is_fix else "") + f"{w['name']}: {RULE_NAMES.get(c['rule'], c['rule'])}",
        items=[channels.Item(c["summary"], "✓", links)],
        facts=[("Watch", w["name"]), ("Publisher", c["publisher"] or "-"), ("Check", check)])


RULE_NAMES = {"price_spike": "imbalance price spike", "negative_price": "negative imbalance price",
              "imbalance_extreme": "extreme system imbalance", "daily_move": "big daily price move",
              "new_document": "new document", "document_version": "document changed",
              "revision": "published value revised", "validation": "value validated",
              "graph_fact": "new verified fact"}


# ------------------------------------------------------------------ commands
def templates(args) -> int:
    with store.connect() as conn:
        for key, name, desc, topics, pubs, rules, ov, sev in conn.execute(
                "SELECT key, name, description, topics, publishers, rules, overrides, min_severity FROM watch_templates ORDER BY key"):
            print(f"{key:10} {name}\n           {desc}\n           topics={topics or 'any'} publishers={pubs or 'any'} "
                  f"rules={rules or 'any'} overrides={json.dumps(ov)} min_severity={sev}")
    return 0


def create(args) -> int:
    with store.connect() as conn:
        if not _can(conn, args.by, "read"):
            print(f"REFUSED: {args.by} is not an active user"); return 1
        t = {}
        if args.from_template:
            row = conn.execute(f"SELECT {', '.join(FIELDS)}, overrides, min_severity FROM watch_templates WHERE key=%s",
                               (args.from_template,)).fetchone()
            if not row:
                print(f"no template '{args.from_template}' (see: watch templates)"); return 1
            t = dict(zip([*FIELDS, "overrides", "min_severity"], row))
        w = {f: (_csv(getattr(args, f)) if getattr(args, f) is not None else t.get(f, [])) for f in FIELDS}
        overrides = dict(t.get("overrides", {}))
        for key in ("price_above", "price_below", "imbalance_above"):
            if getattr(args, key) is not None:
                overrides[key] = getattr(args, key)
        # A watch may only name approved sources; a new source goes through the approval flow.
        approved = {r[0] for r in conn.execute("SELECT DISTINCT publisher FROM source_registry WHERE status='approved'")}
        bad = [p for p in w["publishers"] if p not in approved]
        if bad:
            print(f"REFUSED: {', '.join(bad)} is not an approved source. Approved: {', '.join(sorted(approved))}.\n"
                  f"To get a new source, propose it: python -m collector onboard <url> --as {args.by} ...")
            return 1
        companies, missing = company_ids(conn, _csv(args.company) or [])
        if missing:
            print(f"REFUSED: not a tracked company: {', '.join(missing)} (see: python -m agent companies list)")
            return 1
        unknown = [r for r in w["rules"] if r not in {x[0] for x in conn.execute("SELECT name FROM change_rules")}]
        if unknown:
            print(f"unknown rule(s): {unknown}"); return 1
        wid = conn.execute(f"""INSERT INTO watches (owner, name, template, {', '.join(FIELDS)}, overrides, min_severity,
                                                    channel, timing, companies)
                               VALUES (%s,%s,%s,{', '.join(['%s'] * len(FIELDS))},%s,%s,%s,%s,%s) RETURNING id""",
                           (args.by.lower(), args.name, args.from_template, *[w[f] for f in FIELDS], Jsonb(overrides),
                            args.min_severity or t.get("min_severity", "notable"), args.channel, args.timing,
                            companies)).fetchone()[0]
        conn.commit()
        n = deliver(conn)
        print(f"created watch {wid} for {args.by}: '{args.name}'  ({n} existing change(s) delivered to feeds)")
    return 0


def list_watches(args) -> int:
    with store.connect() as conn:
        q = f"""SELECT w.id, w.owner, w.name, w.active, {', '.join('w.' + f for f in FIELDS)}, w.overrides, w.min_severity,
                       w.channel, w.timing, (SELECT count(*) FROM notifications n WHERE n.watch_id = w.id)
                FROM watches w {'WHERE w.owner = %s' if args.by else ''} ORDER BY w.id"""
        for r in conn.execute(q, (args.by.lower(),) if args.by else ()):
            wid, owner, name, active, *rest = r
            topics, pubs, prods, regions, rules, ov, sev, ch, timing, n = rest
            print(f"watch {wid} [{owner}] {name}{'' if active else '  (disabled)'}\n"
                  f"   topics={topics or 'any'} publishers={pubs or 'any'} regions={regions or 'any'} "
                  f"rules={rules or 'any'}\n   overrides={json.dumps(ov)} min_severity={sev} channel={ch} "
                  f"timing={timing}  -> {n} notification(s)")
    return 0


def disable(args) -> int:
    with store.connect() as conn:
        owner = conn.execute("SELECT owner FROM watches WHERE id=%s", (args.id,)).fetchone()
        if not owner:
            print("no such watch"); return 1
        if owner[0] != args.by.lower() and not _can(conn, args.by, "manage_users"):
            print(f"REFUSED: watch {args.id} belongs to {owner[0]}"); return 1
        conn.execute("UPDATE watches SET active=false, updated_at=now() WHERE id=%s", (args.id,))
        conn.commit()
    print(f"watch {args.id} disabled")
    return 0


def match(args) -> int:
    with store.connect() as conn:
        print(f"{deliver(conn)} new notification(s)")
    return 0


def feed(args) -> int:
    with store.connect() as conn:
        if not _can(conn, args.by, "read"):
            print(f"REFUSED: {args.by} is not an active user"); return 1
        rows = conn.execute(f"""
            SELECT n.id, n.read_at, w.name, c.severity, c.happened_from,
                   c.summary || CASE WHEN c.supersedes IS NOT NULL THEN '  (corrected: ' || c.correction_reason || ')'
                                     ELSE '' END,
                   c.claim_ids, c.source_ids
            FROM notifications n JOIN watches w ON w.id = n.watch_id
            JOIN approved_changes c ON c.id = n.change_id          -- latest version only, approved sources only
            WHERE n.owner = %s {'AND n.read_at IS NULL' if args.unread else ''}
            ORDER BY CASE c.severity WHEN 'major' THEN 0 WHEN 'notable' THEN 1 ELSE 2 END, c.happened_from DESC
            LIMIT %s""", (args.by.lower(), args.limit)).fetchall()
        srcs = {r[0]: r[1:] for r in conn.execute(
            "SELECT id, publisher, url, coalesce(published_at, fetched_at) FROM approved_sources WHERE id = ANY(%s)",
            ([s for r in rows for s in r[7]],))}
        name = conn.execute("SELECT display_name, job_title FROM app_users WHERE username=%s", (args.by.lower(),)).fetchone()
        print(f"FEED for {name[0]} ({name[1]}): {len(rows)} item(s)\n")
        for nid, read, wname, sev, when, summary, claims, sources in rows:
            print(f"{'  ' if read else '* '}[{sev:7}] {when:%Y-%m-%d} {summary}")
            cites = ([f"claim:{claims[0]}" + (f" (+{len(claims) - 1} more)" if len(claims) > 1 else "")] if claims else [])
            for s in sources[-1:]:
                if s in srcs:
                    pub, url, d = srcs[s]
                    cites.append(f"source:{s} {pub} {d:%Y-%m-%d} {url}")
            print(f"     via '{wname}' | " + " | ".join(cites))
        if args.mark_read and rows:
            conn.execute("UPDATE notifications SET read_at=now() WHERE id = ANY(%s) AND read_at IS NULL",
                         ([r[0] for r in rows],))
            conn.commit()
            print("\n(marked as read)")
    return 0


def add_parser(sub) -> None:
    w = sub.add_parser("watch", help="personal watches: what to track and how to be told")
    ws = w.add_subparsers(dest="watch_cmd", required=True)
    ws.add_parser("templates").set_defaults(func=templates)
    c = ws.add_parser("create")
    c.add_argument("--as", "--by", dest="by", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--from-template")
    for f in FIELDS:
        c.add_argument(f"--{f}", help="comma list (overrides the template); empty = any")
    c.add_argument("--price-above", type=float, help="price spikes: only peaks at or above this")
    c.add_argument("--price-below", type=float, help="negative prices: only lows at or below this")
    c.add_argument("--imbalance-above", type=float, help="imbalance extremes: only |MW| at or above this")
    c.add_argument("--min-severity", choices=list(SEVERITY))
    c.add_argument("--company", help="comma list of tracked companies (any of their names): only changes about them")
    c.add_argument("--channel", default="feed", choices=["feed", "log", "email", "teams", "whatsapp"])
    c.add_argument("--timing", default="instant", choices=["instant", "daily", "weekly"])
    c.set_defaults(func=create)
    l = ws.add_parser("list")
    l.add_argument("--as", "--by", dest="by")
    l.set_defaults(func=list_watches)
    d = ws.add_parser("disable")
    d.add_argument("id", type=int)
    d.add_argument("--as", "--by", dest="by", required=True)
    d.set_defaults(func=disable)
    ws.add_parser("match").set_defaults(func=match)

    f = sub.add_parser("feed", help="your notifications")
    f.add_argument("--as", "--by", dest="by", required=True)
    f.add_argument("--unread", action="store_true")
    f.add_argument("--mark-read", action="store_true")
    f.add_argument("--limit", type=int, default=30)
    f.set_defaults(func=feed)
