"""Personal alerts (the inbox): threshold crossings, anomaly events on tracked rules, changes found by the detectors,
and news that fits.

Runs in the collector every few minutes, and once right after a profile is saved. A new profile's inbox
is filled from the last ALERT_BACKFILL_DAYS days, so it is useful straight away.

News alerts use no LLM. An item qualifies when it names a tracked company, or when its score for the profile
is in the profile's own top 10% of the last 30 days and its label is at least the profile's minimum
importance (top 5% if it has no label yet). The score is embedding similarity plus small bonuses for
tracked products, markets, keywords and importance. The same story in another language (embedding
similarity >= 0.9 to an alert of the last 3 days) is not alerted twice.

Changes (app/ai/detectors.py) are found once for everyone; this module decides who hears about which. A change reaches a
profile when it concerns a graph the profile follows and is rarer than the profile's setting (about once every 90, 30 or
10 days). Graphs only suggested to the profile, or moving with a followed graph, must be 3 times rarer. Thumbs on change
alerts raise or lower the bar for that detector on that graph (and a little for the detector overall). Several changes
on one graph in the same days become one alert. Each alert carries what else changed at the same time on connected
graphs, and news from those days.

Laya (app/ai/laya.py) then reads each new story with the colleague's card. It also sees stories up to LAYA_RELAX times
less rare than the setting. In shadow mode (the default) the rules above still decide who is told and Laya's decision
is stored beside them; in live mode Laya decides. Either way the decision names the specialist agents and evidence for
the story's investigation (app/ai/investigate.py), queued when the alert is created.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

import numpy as np
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .. import config, db, outages as plants
from . import embed, investigate, laya, news_laya, newsmatch, profile as profiles, thresholds
from .analysts import BXL
from .taxonomy import IMPORTANCE

log = logging.getLogger(__name__)
UTC = timezone.utc
OP_TEXT = {"above": "above", "below": "below", "outside": "beyond ±"}
SAME_STORY = profiles.SAME_STORY


def _rows(sql: str, params=None) -> list[dict]:
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def _fmt(v: float, unit: str) -> str:
    s = f"{abs(v):,.0f}" if abs(v) >= 100 else f"{abs(v):,.1f}"
    return f"{'−' if v < 0 else ''}{s} {unit}".strip()


def _bxl(ts: datetime) -> str:
    return ts.astimezone(BXL).strftime("%a %d %b %H:%M")


# ---------------------------------------------------------------- thresholds

def run_watches(p: dict, now: datetime) -> int:
    n = 0
    backfill = now - timedelta(days=config.ALERT_BACKFILL_DAYS)
    for w in _rows("SELECT w.*, s.name, s.unit FROM watches w LEFT JOIN series s ON s.id = w.series_id "
                   "WHERE w.profile_id = %s AND w.enabled", (p["id"],)):
        # Rescan a day back: data arrive late and are revised (generation by fuel is published the next day).
        start = max(backfill, (w["checked_to"] - timedelta(days=1)) if w["checked_to"] else backfill)
        ts, v = thresholds.values(w["series_id"], w["minus_series"], start, now + timedelta(days=2))
        eps = thresholds.episodes(ts, v, w["op"], w["level"])
        gap = timedelta(seconds=thresholds.gap_seconds(ts)) if len(ts) else timedelta(minutes=30)
        name = w["name"] or w["series_id"]
        what = f"{name} minus day-ahead forecast" if w["minus_series"] else name
        with db.pool.connection() as conn:
            with conn.cursor() as cur:
                for a, b, pk in eps:
                    t0, t1, tp = (datetime.fromtimestamp(ts[i], UTC) for i in (a, b, pk))
                    peak = float(v[pk])
                    title = f"{what} {OP_TEXT[w['op']]}{_fmt(w['level'], w['unit'] or '')}: {_fmt(peak, w['unit'] or '')} at {_bxl(tp)}"
                    mins = int((t1 - t0).total_seconds() // 60)
                    span = f"from {_bxl(t0)} to {_bxl(t1)} ({mins} min)" if mins else f"at {_bxl(t0)} (one data point)"
                    detail = f"Beyond your level {span}. Peak {_fmt(peak, w['unit'] or '')}."
                    cur.execute("""SELECT id FROM alerts WHERE watch_id = %s AND ts_end >= %s AND ts_start <= %s
                                   ORDER BY id LIMIT 1""", (w["id"], t0 - gap, t1 + gap))
                    hit = cur.fetchone()
                    if hit:
                        cur.execute("""UPDATE alerts SET title=%s, detail=%s, ts_start=least(ts_start, %s), ts_end=greatest(ts_end, %s),
                                              peak_ts=%s, peak_value=%s, updated_at=now()
                                       WHERE id=%s AND (peak_value IS DISTINCT FROM %s OR ts_end < %s)""",
                                    (title, detail, t0, t1, tp, peak, hit[0], peak, t1))
                    else:
                        cur.execute("""INSERT INTO alerts (profile_id, kind, watch_id, title, detail, why, ts_start, ts_end, peak_ts, peak_value)
                                       VALUES (%s, 'watch', %s, %s, %s, %s, %s, %s, %s, %s)""",
                                    (p["id"], w["id"], title, detail, f"your threshold on {name}", t0, t1, tp, peak))
                        n += 1
                cur.execute("UPDATE watches SET checked_to = %s WHERE id = %s", (now, w["id"]))
    return n


# ---------------------------------------------------------------- anomaly events

def run_events(p: dict, now: datetime) -> int:
    rules = profiles.tracked(p, "rule")
    since = p["events_checked_to"] or (now - timedelta(days=config.ALERT_BACKFILL_DAYS))
    n = 0
    if rules:
        with db.pool.connection() as conn:
            n = conn.execute(
                """INSERT INTO alerts (profile_id, kind, event_id, title, detail, why, ts_start, ts_end, peak_ts, peak_value)
                   SELECT %s, 'event', e.id, e.title, e.detail, 'anomaly rule you follow: ' || e.rule,
                          e.ts_start, e.ts_end, e.peak_ts, e.peak_value
                   FROM events e
                   WHERE e.rule = ANY(%s) AND e.severity IN ('serious', 'critical') AND e.updated_at > %s
                     AND e.ts_start > %s
                   ON CONFLICT (profile_id, event_id) WHERE event_id IS NOT NULL DO NOTHING""",
                (p["id"], rules, since, now - timedelta(days=config.ALERT_BACKFILL_DAYS))).rowcount
    with db.pool.connection() as conn:
        conn.execute("UPDATE profiles SET events_checked_to = %s WHERE id = %s", (now, p["id"]))
    return n


# ---------------------------------------------------------------- news

NEWS_SQL = """SELECT n.id, n.source, n.title, n.summary, n.url, n.published_at, n.fetched_at,
                     l.importance, l.products, l.markets, l.companies
              FROM news_items n
              LEFT JOIN LATERAL (SELECT * FROM news_labels x WHERE x.news_id = n.id
                                 ORDER BY CASE x.labeler WHEN 'human' THEN 0 WHEN 'claude' THEN 1 ELSE 2 END LIMIT 1) l ON true
              WHERE n.scope <> 'general' AND {where}"""


def run_news(p: dict, now: datetime) -> int:
    if not p["news_alerts"]:
        return 0
    vec = profiles.pref_vector(str(p["id"]))
    since = p["news_checked_to"]
    # Laya's news mode "live": Laya decides who is told about the items it classified (app/ai/news_laya.py); this
    # ranking waits 15 minutes for it and only handles the items Laya did not get to.
    live = news_laya.enabled() and news_laya.mode() == "live"
    hold = " AND n.fetched_at <= now() - interval '15 minutes'" if live else ""
    if since is None:
        new = _rows(NEWS_SQL.format(where="n.published_at > %s" + hold), (now - timedelta(days=config.ALERT_BACKFILL_DAYS),))
    else:
        new = _rows(NEWS_SQL.format(where="n.fetched_at > %s" + hold), (since,))
    newest = max([r["fetched_at"] for r in new], default=since or now)
    if live:
        decided = news_laya.decided_ids([r["id"] for r in new])
        new = [r for r in new if r["id"] not in decided]
    if not new:
        if live and newest != since:
            with db.pool.connection() as conn:
                conn.execute("UPDATE profiles SET news_checked_to = %s WHERE id = %s", (newest, p["id"]))
        return 0
    profiles.score_news(p, new, vec)
    # The profile's own scale: scores of the last 30 days of news.
    recent = profiles.score_news(p, _rows(NEWS_SQL.format(where="n.published_at > %s"), (now - timedelta(days=30),)), vec)
    scores = np.array([r["score"] for r in recent if r.get("similarity") is not None])
    cut90 = float(np.quantile(scores, 0.90)) if len(scores) >= 20 else float("inf")
    cut95 = float(np.quantile(scores, 0.95)) if len(scores) >= 20 else float("inf")
    min_rank = IMPORTANCE.index(p["min_importance"]) if p["min_importance"] in IMPORTANCE else 1

    sent = _rows("SELECT count(*) AS n FROM alerts WHERE profile_id = %s AND kind = 'news' AND created_at > now() - interval '1 day'",
                 (p["id"],))[0]["n"]
    budget = max(0, config.NEWS_ALERTS_PER_DAY - sent) if since is not None else config.NEWS_ALERTS_PER_DAY * config.ALERT_BACKFILL_DAYS
    recent_alerts = _rows("SELECT news_id FROM alerts WHERE profile_id = %s AND news_id IS NOT NULL AND created_at > now() - interval '3 days'",
                          (p["id"],))
    seen = list(embed.load("news", [str(r["news_id"]) for r in recent_alerts]).values())
    news_vecs = embed.load("news", [str(r["id"]) for r in new])
    picked = 0
    for r in sorted(new, key=lambda r: -r["score"]):
        if picked >= budget:
            break
        imp = r.get("importance")
        if imp == "none":
            continue
        reasons = list(r["why"])
        ok = False
        if imp and IMPORTANCE.index(imp) <= min_rank and (r["score"] >= cut90 or any(w.startswith("about ") for w in reasons)):
            ok = True
        elif not imp and r["score"] >= cut95:
            ok = True
        elif any(w.startswith("names ") for w in reasons):
            ok = True   # a tracked company is named
        if not ok:
            continue
        v = news_vecs.get(str(r["id"]))
        if v is not None and seen and max(float(np.dot(v, s)) for s in seen) >= SAME_STORY:
            continue  # same story as an alert already sent (often another language)
        with db.pool.connection() as conn:
            done = conn.execute(
                """INSERT INTO alerts (profile_id, kind, news_id, title, detail, why, ts_start, score)
                   VALUES (%s, 'news', %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (profile_id, news_id) WHERE news_id IS NOT NULL DO NOTHING""",
                (p["id"], r["id"], r["title"], f"{r['source']}" + (f" · {imp} importance" if imp else ""),
                 "; ".join(reasons) or None, r["published_at"], r["score"])).rowcount
        if done:
            picked += 1
            if v is not None:
                seen.append(v)
    with db.pool.connection() as conn:
        conn.execute("UPDATE profiles SET news_checked_to = %s WHERE id = %s", (newest, p["id"]))
    return picked


# ---------------------------------------------------------------- changes (detectors)

CHANGE_CUT = {"rare": 90.0, "normal": 30.0, "more": 10.0}   # about once every N days, on a graph the profile follows
LESS_DIRECT = 3.0          # suggested graphs, or graphs that move with a followed one, must be this much rarer
CATEGORY_NEWS = {          # news topics (newsmatch keyword groups) and products for each kind of graph
    "Imbalance": (["imbalance", "supply", "belgium"], ["imbalance", "aFRR", "mFRR"]),
    "Balancing (1 min)": (["imbalance", "supply", "belgium"], ["imbalance", "aFRR", "mFRR"]),
    "Prices": (["prices", "supply", "belgium"], ["market coupling"]),
    "Load": (["supply", "belgium"], []),
    "Wind": (["renewables", "imbalance", "belgium"], []),
    "Solar": (["renewables", "imbalance", "belgium"], []),
    "Generation by fuel": (["supply", "renewables", "belgium"], []),
    "Cross-border flows": (["supply", "prices", "belgium"], ["market coupling", "congestion management"]),
    "FCR capacity": (["fcr", "imbalance"], ["FCR"]),
}


def _midnight(d) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=BXL).astimezone(UTC)


def _day_end(d) -> datetime:
    """Where a change sorts in the inbox: the end of the day it describes (after that day's news and crossings)."""
    return _midnight(d) + timedelta(days=1) - timedelta(minutes=1)


def _links(min_r: float) -> list[dict]:
    return _rows("SELECT a, b, r, lag_hours FROM series_links WHERE abs(r) >= %s", (min_r,))


def _follow_map(p: dict) -> tuple[dict, dict, dict]:
    """series -> the followed (or suggested) series it stands for. Aliases: the same quantity from two sources."""
    follow = {s: s for s in profiles.tracked(p, "series")}
    maybe = {s: s for s in profiles.tracked(p, "series", ("maybe",)) if s not in follow}
    links = _links(0.6)
    for r in links:
        if r["r"] >= 0.98 and r["lag_hours"] == 0:
            for a, b in ((r["a"], r["b"]), (r["b"], r["a"])):
                if a in follow and b not in follow:
                    follow[b] = follow[a]
                elif a in maybe and b not in maybe and b not in follow:
                    maybe[b] = maybe[a]
    moves = {}
    for r in links:
        for a, b in ((r["a"], r["b"]), (r["b"], r["a"])):
            if a in follow and b not in follow and b not in maybe:
                moves.setdefault(b, follow[a])
    return follow, maybe, moves


def _relevance(f: dict, follow: dict, maybe: dict, moves: dict, names: dict) -> tuple[float, str] | None:
    ids = [f["series_id"]] + ([f["other_series"]] if f["other_series"] else [])
    for table, factor, text in ((follow, 1.0, "you follow {}"), (maybe, LESS_DIRECT, "suggested for you: {}"),
                                (moves, LESS_DIRECT, "moves with {}, which you follow")):
        for i in ids:
            if i in table:
                return factor, text.format(names.get(table[i], table[i]))
    return None


def _thumbs(pid: str) -> dict:
    rows = _rows("""SELECT f.detector, f.signal, count(*) FILTER (WHERE a.rating = 1) AS up,
                           count(*) FILTER (WHERE a.rating = -1) AS down
                    FROM alerts a JOIN findings f ON f.id = a.finding_id
                    WHERE a.profile_id = %s AND a.rating IS NOT NULL GROUP BY 1, 2""", (pid,))
    return {(r["detector"], r["signal"]): (r["up"], r["down"]) for r in rows}


def _feedback(pid: str, thumbs: dict | None = None) -> tuple[dict, dict]:
    thumbs = _thumbs(pid) if thumbs is None else thumbs
    sig = {k: down - up for k, (up, down) in thumbs.items()}
    det: dict[str, int] = {}
    for (d, _), v in sig.items():
        det[d] = det.get(d, 0) + v
    return sig, det


def _thumb_card(f: dict, thumbs: dict) -> dict:
    up, down = thumbs.get((f["detector"], f["signal"]), (0, 0))
    du = sum(u for (d, _), (u, _) in thumbs.items() if d == f["detector"])
    dd = sum(x for (d, _), (_, x) in thumbs.items() if d == f["detector"])
    return {"up": up, "down": down, "det_up": du, "det_down": dd}


def feedback_factor(f: dict, sig: dict, det: dict) -> float:
    """How much rarer a change must be because of the colleague's thumbs (below 1: thumbs up lowered the bar)."""
    a = min(5.0, max(0.5, 1.6 ** sig.get((f["detector"], f["signal"]), 0)))
    b = min(3.0, max(0.6, 1.25 ** det.get(f["detector"], 0)))
    return a * b


def connected(f: dict, g: dict, links: dict) -> bool:
    fa = {f["series_id"], f["other_series"]} - {None}
    ga = {g["series_id"], g["other_series"]} - {None}
    if fa & ga or (f.get("category") and f.get("category") == g.get("category")):
        return True
    return any(links.get((x, y)) or links.get((y, x)) for x in fa for y in ga)


def context(f: dict, grouped: list[int]) -> dict:
    """What else changed at the same time on connected graphs, and news from those days."""
    links = {(r["a"], r["b"]): r["r"] for r in _links(0.4)}
    near = _rows("""SELECT id, detector, signal, series_id, other_series, category, title, every_days, beyond FROM findings
                    WHERE signal <> %s AND NOT (id = ANY(%s)) AND day_to >= %s AND day_from <= %s AND every_days >= 10
                    ORDER BY every_days DESC LIMIT 200""",
                 (f["signal"], grouped, f["day_from"] - timedelta(days=1), f["day_to"] + timedelta(days=1)))
    members = _rows("SELECT signal, series_id, other_series FROM findings WHERE id = ANY(%s)", (grouped,))
    in_group = {r["signal"] for r in members}
    same, seen, signals = [], set(), set(in_group)
    for g in near:
        if not connected(f, g, links) or g["signal"] in signals:
            continue
        dup = (g["detector"], g["category"], round(g["every_days"]))
        if dup in seen:   # the same change on a twin graph (one quantity from two sources)
            continue
        seen.add(dup)
        signals.add(g["signal"])
        same.append({k: g[k] for k in ("id", "detector", "signal", "title", "every_days", "beyond")})
        if len(same) >= 4:
            break
    topics, products = CATEGORY_NEWS.get(f.get("category") or "", (["belgium"], []))
    start = _midnight(max(f["day_from"], f["day_to"] - timedelta(days=2)))
    try:
        ranked = newsmatch.rank({"ts_start": start, "ts_end": _midnight(f["day_to"]) + timedelta(days=1)}, products,
                                top=3, topics=topics)["items"]
    except Exception:
        log.exception("news for finding %s failed", f["id"])
        ranked = []
    # Only news that is about the topic (a matching product or keyword group), not merely important that week.
    news = [{"id": n["id"], "title": n["title"], "url": n["url"], "source": n["source"],
             "published_at": n["published_at"].isoformat() if n["published_at"] else None, "why": n["why"]}
            for n in ranked if n["score"] > 1.0 and any(w.startswith(("products", "keywords")) for w in n["why"])]
    # Every graph in the group, so a later change on any of them (or a spread that includes one) joins this alert.
    series = list(dict.fromkeys(i for r in [f, *members] for i in (r["series_id"], r["other_series"]) if i))
    # Power plants reported unavailable in those days (ENTSO-E): unplanned ones, and planned ones that began or ended.
    try:
        zones = plants.zones_for(series, f.get("category"))
        out = [plants.as_dict(o) for o in plants.around(zones, _midnight(f["day_from"]),
                                                          _midnight(f["day_to"]) + timedelta(days=1), limit=5)]
    except Exception:
        log.exception("outages for finding %s failed", f["id"])
        out = []
    return {"signal": f["signal"], "series": series, "findings": grouped, "same_time": same, "news": news, "outages": out}


def _overlap(a: dict, b: dict) -> bool:
    """Two changes belong to one story: they share a graph and their days overlap (one day of slack)."""
    sa = {a["series_id"], a["other_series"]} - {None}
    sb = {b["series_id"], b["other_series"]} - {None}
    return bool(sa & sb) and a["day_from"] <= b["day_to"] + timedelta(days=1) and b["day_from"] <= a["day_to"] + timedelta(days=1)


def _stories(items: list[tuple]) -> list[list[tuple]]:
    """Connected groups of changes (union-find over _overlap), rarest group first. Clustering before routing makes
    the result independent of the order in which changes arrive."""
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if _overlap(items[i][0], items[j][0]):
                parent[find(i)] = find(j)
    groups: dict[int, list[tuple]] = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)
    return sorted(groups.values(), key=lambda g: -max(x[0]["every_days"] for x in g))


def _lead_key(item: tuple) -> tuple:
    """The headline of a story: the rarest change; above once a year, prefer a graph the colleague follows directly,
    then a single graph over a spread, error or pair."""
    f, factor, _ = item
    return (min(f["every_days"], 365.0), factor == 1.0, f["signal_kind"] == "series", f["every_days"])


def run_changes(p: dict, now: datetime) -> int:
    pid = str(p["id"])
    since = p.get("findings_checked_to")
    first_day = (now - timedelta(days=config.ALERT_BACKFILL_DAYS)).astimezone(BXL).date()
    rows = _rows("SELECT * FROM findings WHERE day_to >= %s" + (" AND updated_at > %s" if since else "") + " ORDER BY every_days DESC",
                 (first_day, since) if since else (first_day,))
    newest = max([r["updated_at"] for r in rows], default=since or now)
    if not p.get("change_alerts", True) or not rows:
        with db.pool.connection() as conn:
            conn.execute("UPDATE profiles SET findings_checked_to = %s WHERE id = %s", (newest, pid))
        return 0
    base = CHANGE_CUT.get(p.get("change_sensitivity") or "normal", 30.0)
    muted = set(p.get("muted_detectors") or [])
    follow, maybe, moves = _follow_map(p)
    names = {r["id"]: r["name"] for r in _rows("SELECT id, name FROM series")}
    thumbs = _thumbs(pid)
    fb_sig, fb_det = _feedback(pid, thumbs)
    run_mode = laya.mode()
    relax = config.LAYA_RELAX if run_mode != "rules" and config.LAYA_URL else 1.0
    sent = _rows("SELECT count(*) AS n FROM alerts WHERE profile_id = %s AND kind = 'change' AND created_at > now() - interval '1 day'",
                 (pid,))[0]["n"]
    budget = config.CHANGE_ALERTS_PER_DAY * (config.ALERT_BACKFILL_DAYS if since is None else 1) - sent
    passing, rules_ok, cuts = [], {}, {}
    for f in rows:
        if f["detector"] in muted:
            continue
        rel = _relevance(f, follow, maybe, moves, names)
        if rel is None:
            continue
        fb = feedback_factor(f, fb_sig, fb_det)
        cut = base * rel[0] * fb
        if f["every_days"] < cut / relax:   # Laya also sees changes somewhat below the setting
            continue
        rules_ok[f["id"]], cuts[f["id"]] = f["every_days"] >= cut, cut
        why = (f"{rel[1]}; your setting lets through changes rarer than about 1 in {int(round(cut))} days"
               + (" (3 times rarer for graphs you do not follow directly)" if rel[0] > 1 else ""))
        if fb > 1.05:
            why += "; you marked similar changes as not useful, so the bar is higher"
        elif fb < 0.95:
            why += "; you found similar changes useful, so the bar is lower"
        passing.append((f, rel[0], why))

    recent = _rows("""SELECT id, finding_id, score, context, ts_start, ts_end FROM alerts WHERE profile_id = %s AND kind = 'change'
                      AND created_at > now() - interval '10 days'""", (pid,))
    n, laya_calls, to_investigate = 0, 0, []
    for story in _stories(passing):
        lead, _, why = max(story, key=_lead_key)
        ids = [f["id"] for f, _, _ in story]
        rules_important = any(rules_ok.get(f["id"]) for f, _, _ in story)
        series = {i for f, _, _ in story for i in (f["series_id"], f["other_series"]) if i}
        t0 = _midnight(min(f["day_from"] for f, _, _ in story))
        t1 = _midnight(max(f["day_to"] for f, _, _ in story)) + timedelta(days=1)
        own = next((a for a in recent if set((a["context"] or {}).get("findings") or [a["finding_id"]]) & set(ids)), None) or \
            next((a for a in recent if set((a["context"] or {}).get("series") or []) & series
                  and a["ts_end"] >= t0 - timedelta(days=1) and a["ts_start"] <= t1 + timedelta(days=1)), None)
        with db.pool.connection() as conn:
            with conn.cursor() as cur:
                if own is not None:
                    old = (own["context"] or {}).get("findings") or [own["finding_id"]]
                    all_ids = list(dict.fromkeys(old + ids))
                    if lead["every_days"] > (own["score"] or 0) or own["finding_id"] == lead["id"]:
                        resurface = lead["every_days"] >= 2 * (own["score"] or 0) and own["finding_id"] != lead["id"]
                        ctx = context(lead, all_ids)
                        cur.execute("""UPDATE alerts SET finding_id = %s, title = %s, detail = %s, why = %s, score = %s, context = %s,
                                              ts_start = least(ts_start, %s), ts_end = greatest(ts_end, %s), peak_ts = %s,
                                              read_at = CASE WHEN %s THEN NULL ELSE read_at END, updated_at = now()
                                       WHERE id = %s""",
                                    (lead["id"], lead["title"], lead["detail"], why, lead["every_days"], Jsonb(ctx),
                                     t0, t1, _day_end(lead["peak_day"]), resurface, own["id"]))
                        own.update(finding_id=lead["id"], score=lead["every_days"], context=ctx)
                    elif len(all_ids) > len(old):
                        lead_f = _rows("SELECT * FROM findings WHERE id = %s", (own["finding_id"],))
                        if lead_f:
                            ctx = context(lead_f[0], all_ids)
                            cur.execute("UPDATE alerts SET context = %s, ts_end = greatest(ts_end, %s), updated_at = now() WHERE id = %s",
                                        (Jsonb(ctx), t1, own["id"]))
                            own["context"] = ctx
                    continue
                if budget <= 0 or (run_mode == "rules" and not rules_important):
                    continue
                prev = laya.recent(pid, lead["id"])
                use_model = laya_calls < config.LAYA_MAX_PER_RUN
                if prev is None and not use_model and not rules_important:
                    continue   # a near miss, and Laya has had enough calls this run
                ctx = context(lead, ids)
                if prev is not None:
                    dec = {**prev, "rules": None}
                else:
                    dec = laya.decide(p, [f for f, _, _ in story], lead, why, ctx, rules_important=rules_important,
                                      run_mode=run_mode, feedback=_thumb_card(lead, thumbs), sent_today=sent,
                                      cut=cuts.get(lead["id"], base), use_model=use_model)
                    laya_calls += int(use_model and dec["source"] == "laya")
                by_laya = run_mode == "live" and dec["source"] == "laya"
                if not (dec["important"] if by_laya else rules_important):
                    continue
                if by_laya and dec.get("reason"):
                    why = f"{why}. Laya: {dec['reason']}"
                cur.execute("""INSERT INTO alerts (profile_id, kind, finding_id, title, detail, why, ts_start, ts_end, peak_ts, score,
                                                   context, decision_id)
                               VALUES (%s, 'change', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                               ON CONFLICT (profile_id, finding_id) WHERE finding_id IS NOT NULL DO NOTHING RETURNING id""",
                            (pid, lead["id"], lead["title"], lead["detail"], why, t0, t1, _day_end(lead["peak_day"]),
                             lead["every_days"], Jsonb(ctx), dec["id"]))
                row = cur.fetchone()
                if row:
                    n += 1
                    budget -= 1
                    to_investigate.append((row[0], dec, lead, ids))
                    recent.append({"id": row[0], "finding_id": lead["id"], "score": lead["every_days"], "context": ctx,
                                   "ts_start": t0, "ts_end": t1})
    with db.pool.connection() as conn:
        conn.execute("UPDATE profiles SET findings_checked_to = %s WHERE id = %s", (newest, pid))
    for alert_id, dec, lead, ids in to_investigate:   # after the alerts are committed
        try:
            investigate.queue(alert_id, dec, lead, ids)
        except Exception:
            log.exception("queueing the investigation of alert %s failed", alert_id)
    return n


def preview(series: list[str], maybe: list[str], muted: list[str], days: int = 30) -> dict:
    """How many change alerts a setup would have received in the last `days` days, at each sensitivity."""
    p = {"items": [{"kind": "series", "key": s, "state": "track"} for s in series]
                  + [{"kind": "series", "key": s, "state": "maybe"} for s in maybe if s not in series]}
    follow, mb, moves = _follow_map(p)
    names = {r["id"]: r["name"] for r in _rows("SELECT id, name FROM series")}
    since = (datetime.now(UTC) - timedelta(days=days)).astimezone(BXL).date()
    rows = _rows("SELECT * FROM findings WHERE day_to >= %s ORDER BY every_days DESC", (since,))
    covered = _rows("SELECT min(day_from) AS d FROM findings")[0]["d"]
    out = {}
    for level, base in CHANGE_CUT.items():
        passing = []
        for f in rows:
            if f["detector"] in muted:
                continue
            rel = _relevance(f, follow, mb, moves, names)
            if rel is None or f["every_days"] < base * rel[0]:
                continue
            passing.append((f, rel[0], ""))
        # Counted like the inbox: one alert per story (changes sharing a graph on overlapping days).
        stories = _stories(passing)
        leads = [max(g, key=_lead_key)[0] for g in stories]
        out[level] = {"count": len(stories), "examples": [{"title": f["title"], "every_days": f["every_days"],
                                                            "detector": f["detector"]} for f in leads[:4]]}
    return {"days": days, "covered_from": covered, "levels": out}


# ---------------------------------------------------------------- run

def run_profile(profile_id: str) -> int:
    p = profiles.get(profile_id)
    if p is None:
        return 0
    now = datetime.now(UTC)
    return run_watches(p, now) + run_events(p, now) + run_changes(p, now) + run_news(p, now)


def run() -> tuple[int, list[str]]:
    total, errors = 0, []
    for r in _rows("SELECT id FROM profiles ORDER BY created_at"):
        try:
            total += run_profile(str(r["id"]))
        except Exception as e:
            log.exception("alerts for profile %s failed", r["id"])
            errors.append(f"profile {r['id']}: {type(e).__name__}: {e}")
    return total, errors
