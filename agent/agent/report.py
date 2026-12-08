"""The Reporting & Recommendation agent: numbered intelligence reports and a register of recommendations.

  python -m agent report build [--period week|month] [--days N] [--dry-run] [--if-due]   next edition ($0)
                       --if-due: only when the last edition of that period is a full period old (daily pipeline);
                       otherwise it only adds the latest strategy run's actions to the register
  python -m agent report list                                               editions, newest first
  python -m agent report show [ID]                                          one edition as Markdown (default: latest)
  python -m agent report send [ID] --to ana [--channel log|teams|email]     deliver an edition's summary
  python -m agent report recs [--status open]                               the recommendation register
  python -m agent report mark REC_ID accepted|in_progress|done|dismissed|open --as ana [--note "..."]

It writes no new facts and calls no model ($0). Everything in a report was verified by another agent:
  * the intel cards (cards.py) of the period, per area, best first, each with its sources;
  * "coming up": dated cards in the next 30 days (consultation deadlines, decisions, dates of effect);
  * risks and opportunities: the latest Strategic Impact run (current_strategy_items), with its labels;
  * recommendations: the checked "what to look into" actions of that run, kept in a register with a stable key, so a
    person can accept, start, finish or dismiss one (recommendation_events, append-only, who and when). An action the
    latest run no longer holds is shown as "no longer supported by current evidence", never deleted;
  * blind spots: approved sources that are failing or stale, sources still waiting for approval, empty areas.
An edition is frozen (append-only): later changes to cards never rewrite it. "New" = a card not in the previous
edition of the same period kind.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys

from psycopg.types.json import Jsonb

from . import cards as intel

AREAS = ("news", "market", "gridmix", "regulatory", "companies", "financial", "infrastructure", "outages",
         "technology", "geopolitics")
PER_AREA = 5
TOP = 8
AHEAD_DAYS = 30
PERIOD_DAYS = {"week": 7, "month": 30}
SEV = intel.SEV
STATUSES = ("open", "accepted", "in_progress", "done", "dismissed")
CITE = re.compile(r"\s*\[card:([^\]]+)\]")
LABELS = {"verified": "Verified fact: found in an approved source and checked by the agent that made it",
          "inferred": "Inferred by code rules (grouping, business area, severity); the rule is named",
          "assumption": "Assumption: generic TSO functions, not Elia's organisation",
          "prediction": "Checked model text: cites the cards it rests on; a prompt for expert review, not a fact"}
CAVEATS = ["Built from approved public sources only; nothing about Elia's internal plans, costs or organisation is "
           "known or assumed.",
           "No financial exposure is estimated.",
           "Risks, opportunities and recommendations come from the Strategic Impact agent: groupings are "
           "co-occurrences, not causes; recommendations are prompts for expert review.",
           "This report calls no model: every line is copied from verified cards or checked strategy items."]


# ---------------------------------------------------------------- helpers

def rec_key(department: str, action: str) -> str:
    """The same key as the recommendation_status view computes in SQL."""
    return hashlib.md5(f"{department.lower()}|{re.sub(r'[^a-z0-9]+', ' ', action.lower())}".encode()).hexdigest()


def plain(action: str) -> str:
    return CITE.sub("", action or "").strip()


def _ts(c) -> float:
    return c["happened_at"].timestamp() if c.get("happened_at") else 0.0


def _rank(c) -> tuple:
    return (SEV.get(c.get("severity"), 3), -_ts(c))


def _card(c: dict, new: bool) -> dict:
    """A card frozen for the report: only what a reader needs, with its sources."""
    return {"id": c["id"], "category": c.get("from_category") or c["category"], "title": c["title"],
            "text": c.get("text"), "headline": c.get("headline"), "severity": c.get("severity"),
            "status": c["status"], "happened_at": c["happened_at"].isoformat() if c.get("happened_at") else None,
            "sources": [{k: (v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for k, v in s.items()}
                        for s in (c.get("sources") or [])][:3],
            "new": new}


def _window(conn, period: str, days: int | None):
    end = dt.datetime.now(dt.timezone.utc)
    prev = conn.execute("""SELECT id, edition, period_end, card_ids FROM reports WHERE period = %s
                           ORDER BY edition DESC LIMIT 1""", (period,)).fetchone()
    start = end - dt.timedelta(days=days or PERIOD_DAYS[period])
    return start, end, prev


# ---------------------------------------------------------------- sections (code only)

def areas(conn, start, end, seen: set) -> tuple[list[dict], list[dict]]:
    """Per area: the period's verified cards, best first; and the dated cards still ahead."""
    out, ahead = [], []
    horizon = end + dt.timedelta(days=AHEAD_DAYS)
    for cat in AREAS:
        try:
            cs = [c for c in intel.cards(conn, cat, 300) if c["status"] == "verified"]
        except Exception as e:                     # one broken area must not stop the report; it is listed instead
            conn.rollback()
            out.append({"key": cat, "label": intel.LABELS[cat], "count": 0, "cards": [],
                        "note": f"could not be read ({type(e).__name__})"})
            continue
        now_cards = [c for c in cs if c.get("happened_at") and start <= c["happened_at"] <= end]
        ahead += [c for c in cs if c.get("happened_at") and end < c["happened_at"] <= horizon]
        now_cards.sort(key=_rank)
        out.append({"key": cat, "label": intel.LABELS[cat], "count": len(now_cards),
                    "new": sum(c["id"] not in seen for c in now_cards),
                    "cards": [_card(c, c["id"] not in seen) for c in now_cards[:PER_AREA]],
                    "note": None if now_cards else (intel._note(conn, cat) or "Nothing verified in this period.")})
    ahead.sort(key=lambda c: c["happened_at"])
    uniq, ids = [], set()
    for c in ahead:
        if c["id"] not in ids:
            ids.add(c["id"])
            uniq.append(_card(c, c["id"] not in seen))
    return out, uniq[:12]


def top_developments(sections: list[dict]) -> list[dict]:
    """At most 2 per area, major / notable first, then newest."""
    pool = [c for s in sections for c in s["cards"][:2]]
    pool.sort(key=lambda c: (SEV.get(c["severity"], 3), not c["new"], -(dt.datetime.fromisoformat(
        c["happened_at"]).timestamp() if c["happened_at"] else 0)))
    return pool[:TOP]


def strategy(conn) -> tuple[dict | None, list[dict], list[dict]]:
    """The latest finished Strategic Impact run: top risks and opportunities, and every checked action."""
    run = conn.execute("""SELECT id, finished_at, cards_read, items, window_days FROM strategy_runs
                          WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1""").fetchone()
    if not run:
        return None, [], []
    rows = conn.execute("""SELECT id, kind, title, summary, severity, confidence, horizon, why, consider,
                                  narrative_key, evidence
                           FROM current_strategy_items ORDER BY score DESC""").fetchall()
    items, actions = [], []
    for iid, kind, title, summary, sev, conf, hor, why, consider, nkey, evidence in rows:
        if kind in ("risk", "opportunity") and sum(i["kind"] == kind for i in items) < 3:
            items.append({"id": iid, "kind": kind, "title": title, "summary": summary, "severity": sev,
                          "confidence": conf, "horizon": hor, "why": plain(why) if why else None,
                          "cards": [e.get("id") for e in (evidence or [])][:6]})
        for c in consider or []:
            if c.get("department") and c.get("action"):
                actions.append({"department": c["department"], "action": c["action"], "item_title": title,
                                "item_kind": kind, "narrative_key": nkey,
                                "card_ids": CITE.findall(c["action"]) or list(c.get("cards") or [])})
    return {"id": run[0], "finished_at": run[1], "cards_read": run[2], "items": run[3], "window_days": run[4]}, \
        items, actions


def register(conn, actions: list[dict], run_id: int | None, dry: bool = False) -> list[str]:
    """Add new actions to the register (insert-only); return the keys of the actions this run holds."""
    keys = []
    for a in actions:
        k = rec_key(a["department"], a["action"])
        keys.append(k)
        if not dry:
            conn.execute("""INSERT INTO recommendations (key, department, action, item_title, item_kind, card_ids,
                                                         narrative_key, first_run)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (key) DO NOTHING""",
                         (k, a["department"], a["action"], a["item_title"], a["item_kind"], a["card_ids"],
                          a["narrative_key"], run_id))
    return list(dict.fromkeys(keys))


REC_COLS = ("id", "key", "department", "action", "item_title", "item_kind", "card_ids", "created_at", "status",
            "status_by", "status_at", "status_note", "supported", "editions")


def recs(conn, status: str | None = None) -> list[dict]:
    rows = conn.execute(f"""SELECT {', '.join(REC_COLS)} FROM recommendation_status
                            WHERE (%(s)s::text IS NULL OR status = %(s)s)
                            ORDER BY supported DESC, (status IN ('open', 'accepted', 'in_progress')) DESC,
                                     created_at DESC, id""", {"s": status}).fetchall()
    return [dict(zip(REC_COLS, r), action_text=plain(r[3])) for r in rows]


def blind_spots(conn, sections: list[dict]) -> list[dict]:
    out = []
    for name, status, reasons in conn.execute("""SELECT name, status, reasons FROM source_health
                                                WHERE registry_status = 'approved' AND status IN ('failing', 'stale')
                                                ORDER BY status, name"""):
        why = "; ".join(reasons) if isinstance(reasons, list) else (reasons or "")
        out.append({"kind": f"source {status}", "what": name, "detail": str(why)[:200]})
    for name, publisher in conn.execute("""SELECT name, publisher FROM source_health
                                           WHERE registry_status = 'proposed' ORDER BY name"""):
        out.append({"kind": "waiting for approval", "what": name, "detail": f"{publisher}: proposed, not collected"})
    for s in sections:
        if not s["count"]:
            out.append({"kind": "empty area", "what": s["label"], "detail": s["note"]})
    return out


# ---------------------------------------------------------------- build

def build(conn, period: str = "week", days: int | None = None, dry: bool = False, by: str = "agent") -> dict:
    start, end, prev = _window(conn, period, days)
    seen = set(prev[3]) if prev else set()
    edition = (prev[1] + 1) if prev else 1
    sections, ahead = areas(conn, start, end, seen)
    run, items, actions = strategy(conn)
    keys = register(conn, actions, run["id"] if run else None, dry)
    all_recs = {r["key"]: r for r in recs(conn)}
    if dry:                                        # not stored: show the run's actions as they would be registered
        for a in actions:
            k = rec_key(a["department"], a["action"])
            all_recs.setdefault(k, {"id": None, "key": k, "department": a["department"], "action": a["action"],
                                    "action_text": plain(a["action"]), "item_title": a["item_title"],
                                    "item_kind": a["item_kind"], "card_ids": a["card_ids"], "status": "open",
                                    "status_by": None, "status_note": None, "supported": True})
    rec_rows = [all_recs[k] for k in keys if k in all_recs]
    prev_keys = set()
    if prev:
        st = conn.execute("SELECT stats FROM reports WHERE id = %s", (prev[0],)).fetchone()[0] or {}
        prev_keys = set(st.get("rec_keys") or [])
    dropped = [r for r in all_recs.values() if r["key"] in prev_keys and r["key"] not in keys]
    for r in rec_rows:
        r["new"] = r["key"] not in prev_keys
    shown = [c["id"] for s in sections for c in s["cards"]] + [c["id"] for c in ahead]
    total = sum(s["count"] for s in sections)
    new = sum(s.get("new", 0) for s in sections)
    title = (f"{'Weekly' if period == 'week' else 'Monthly'} intelligence report #{edition}: "
             f"{start:%d %b} – {end:%d %b %Y}")
    content = {
        "title": title, "period": period, "edition": edition,
        "period_start": start.isoformat(), "period_end": end.isoformat(),
        "at_a_glance": {"verified_cards": total, "new_since_last": new if prev else None,
                        "areas_with_news": sum(1 for s in sections if s["count"]),
                        "coming_up": len(ahead), "risks": sum(i["kind"] == "risk" for i in items),
                        "opportunities": sum(i["kind"] == "opportunity" for i in items),
                        "open_recommendations": sum(r["status"] in ("open", "accepted", "in_progress")
                                                    for r in rec_rows),
                        "previous_edition": prev[0] if prev else None},
        "top": top_developments(sections),
        "areas": sections,
        "coming_up": ahead,
        "strategy": {"run": {k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in run.items()}
                     if run else None, "items": items,
                     "note": None if run else "No Strategic Impact run yet: python -m agent strategy run"},
        "recommendations": [_rec_out(r) for r in rec_rows],
        "no_longer_supported": [_rec_out(r) for r in dropped],
        "blind_spots": blind_spots(conn, sections),
        "labels": LABELS, "caveats": CAVEATS,
    }
    md = markdown(content)
    stats = {"cards": total, "new": new, "rec_keys": keys, "areas": {s["key"]: s["count"] for s in sections},
             "cost_usd": 0}
    if dry:
        return {"id": None, **content, "markdown": md, "stats": stats}
    rid = conn.execute("""INSERT INTO reports (edition, period, period_start, period_end, created_by, title, content,
                                               markdown, card_ids, stats, strategy_run)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                       (edition, period, start, end, by, title, Jsonb(json.loads(json.dumps(content, default=str))),
                        md, shown, Jsonb(stats), run["id"] if run else None)).fetchone()[0]
    return {"id": rid, **content, "markdown": md, "stats": stats}


def _rec_out(r: dict) -> dict:
    return {"id": r["id"], "department": r["department"], "action": r["action_text"], "from": r["item_title"],
            "kind": r["item_kind"], "cards": r["card_ids"], "status": r["status"], "status_by": r["status_by"],
            "status_note": r["status_note"], "supported": r["supported"], "new": r.get("new", False)}


# ---------------------------------------------------------------- Markdown

def _src(c: dict) -> str:
    s = c["sources"][0] if c.get("sources") else None
    if not s:
        return ""
    name = s.get("publisher") or "source"
    return f" — [{name}]({s['url']})" if s.get("url") else f" — {name}"


def _day(iso: str | None) -> str:
    return dt.datetime.fromisoformat(iso).strftime("%d %b") if iso else ""


def markdown(r: dict) -> str:
    g = r["at_a_glance"]
    L = [f"# {r['title']}", ""]
    L.append(f"**At a glance:** {g['verified_cards']} verified items in {g['areas_with_news']} areas"
             + (f", {g['new_since_last']} new since the last edition" if g["new_since_last"] is not None else "")
             + f"; {g['coming_up']} dates in the next {AHEAD_DAYS} days; {g['risks']} risks and "
               f"{g['opportunities']} opportunities; {g['open_recommendations']} open recommendations.")
    L += ["", "## Top developments", ""]
    for c in r["top"]:
        L.append(f"- **{c['title']}**{' (new)' if c['new'] else ''} · {c['severity'] or 'info'} · "
                 f"{_day(c['happened_at'])}{_src(c)}")
    L += ["", "## Coming up", ""]
    L += [f"- {_day(c['happened_at'])}: {c['title']}{_src(c)}" for c in r["coming_up"]] or ["- Nothing dated."]
    L += ["", "## Risks and opportunities (Strategic Impact; inferred, not facts)", ""]
    if r["strategy"]["note"]:
        L.append(f"- {r['strategy']['note']}")
    for i in r["strategy"]["items"]:
        L.append(f"- **{i['kind'].title()}: {i['title']}** · severity {i['severity']}, confidence "
                 f"{i['confidence']}, horizon {i['horizon']}")
        if i["why"]:
            L.append(f"  - Why it may matter (checked model text): {i['why']}")
    L += ["", "## Recommendations to look into (prompts for expert review)", ""]
    for x in r["recommendations"]:
        L.append(f"- [{x['status']}] **{x['department']}**: {x['action']}{' (new)' if x['new'] else ''}"
                 f" — from \"{x['from']}\" · #{x['id']}")
    if not r["recommendations"]:
        L.append("- None in the latest Strategic Impact run.")
    if r["no_longer_supported"]:
        L += ["", "No longer supported by current evidence:"]
        L += [f"- {x['department']}: {x['action']} · #{x['id']}" for x in r["no_longer_supported"]]
    L += ["", "## By area", ""]
    for s in r["areas"]:
        L.append(f"### {s['label']} ({s['count']})")
        if s["note"]:
            L.append(f"_{s['note']}_")
        for c in s["cards"]:
            L.append(f"- {c['title']}{' (new)' if c['new'] else ''} · {_day(c['happened_at'])}{_src(c)}")
        L.append("")
    L += ["## Blind spots", ""]
    L += [f"- {b['kind']}: {b['what']} — {b['detail']}" for b in r["blind_spots"]] or ["- None."]
    L += ["", "## How to read this", ""] + [f"- {c}" for c in r["caveats"]]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- deliver / mark

def send(conn, rid: int | None, owner: str, channel: str) -> dict:
    from common import channels
    row = _get(conn, rid)
    if not row:
        raise SystemExit("no report yet: python -m agent report build")
    c = row["content"]
    items = [channels.Item(f"{x['title']} ({x['severity'] or 'info'}, {_day(x['happened_at'])})", "✓",
                           [(s.get("publisher") or "source", s["url"]) for s in x["sources"][:1] if s.get("url")])
             for x in c["top"]]
    items += [channels.Item(f"{x['department']}: {x['action']}", "") for x in c["recommendations"][:3]]
    g = c["at_a_glance"]
    msg = channels.Message(kind="digest", title=row["title"], items=items,
                           facts=[("Verified items", str(g["verified_cards"])), ("Coming up", str(g["coming_up"])),
                                  ("Open recommendations", str(g["open_recommendations"]))],
                           footer="Reporting agent: copied from verified cards and checked strategy items; no model.")
    return channels.send(conn, owner, channel, msg)


def mark(conn, rec_id: int, status: str, actor: str, note: str | None = None) -> dict:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    if not conn.execute("SELECT 1 FROM recommendations WHERE id = %s", (rec_id,)).fetchone():
        raise LookupError(f"no recommendation #{rec_id}")
    conn.execute("""INSERT INTO recommendation_events (recommendation_id, actor, status, note)
                    VALUES (%s,%s,%s,%s)""", (rec_id, actor, status, (note or "")[:500] or None))
    return next(r for r in recs(conn) if r["id"] == rec_id)


def _get(conn, rid: int | None) -> dict | None:
    r = conn.execute("""SELECT id, title, content, markdown, created_at FROM reports
                        WHERE (%(i)s::bigint IS NULL OR id = %(i)s) ORDER BY id DESC LIMIT 1""", {"i": rid}).fetchone()
    return dict(zip(("id", "title", "content", "markdown", "created_at"), r)) if r else None


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent report")
    ap.add_argument("cmd", choices=["build", "list", "show", "send", "recs", "mark"])
    ap.add_argument("ref", nargs="?")
    ap.add_argument("status", nargs="?")
    ap.add_argument("--period", choices=list(PERIOD_DAYS), default="week")
    ap.add_argument("--days", type=int)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--if-due", action="store_true")
    ap.add_argument("--to")
    ap.add_argument("--channel", default="log")
    ap.add_argument("--as", dest="actor")
    ap.add_argument("--note")
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd == "build":
            if a.if_due:
                last = conn.execute("SELECT max(period_end) FROM reports WHERE period = %s", (a.period,)).fetchone()[0]
                due = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=PERIOD_DAYS[a.period], hours=-2)
                if last and last > due:
                    run, _, actions = strategy(conn)       # still keep the register current with today's run ($0)
                    keys = register(conn, actions, run["id"] if run else None)
                    print(f"report: the last {a.period} edition ended {last:%d %b %H:%M}; next one is not due yet. "
                          f"Register synced: {len(keys)} actions in the latest strategy run")
                    return 0
            r = build(conn, a.period, a.days, a.dry_run)
            print(r["markdown"])
            print(f"{'DRY RUN, not stored' if a.dry_run else 'stored as report #' + str(r['id'])}: "
                  f"{r['stats']['cards']} verified cards, {len(r['recommendations'])} recommendations, $0")
            return 0
        if a.cmd == "list":
            for rid, title, created, stats in conn.execute(
                    "SELECT id, title, created_at, stats FROM reports ORDER BY id DESC LIMIT 20"):
                print(f"#{rid:<4} {created:%Y-%m-%d %H:%M}  {title}  ({stats.get('cards')} cards, "
                      f"{stats.get('new')} new)")
            return 0
        if a.cmd == "show":
            r = _get(conn, int(a.ref) if a.ref else None)
            print(r["markdown"] if r else "no report yet")
            return 0
        if a.cmd == "send":
            if not a.to:
                raise SystemExit("--to USER is required")
            print(send(conn, int(a.ref) if a.ref else None, a.to, a.channel))
            return 0
        if a.cmd == "recs":
            for r in recs(conn, a.ref):
                print(f"#{r['id']:<4} [{r['status']:11}] {'supported' if r['supported'] else 'NO LONGER SUPPORTED'}"
                      f"  {r['department']}: {r['action_text'][:110]}")
            return 0
        if not (a.ref and a.status and a.actor):
            raise SystemExit("usage: report mark REC_ID STATUS --as USER [--note ...]")
        r = mark(conn, int(a.ref), a.status, a.actor, a.note)
        print(f"#{r['id']} is now {r['status']} (by {r['status_by']})")
        return 0
