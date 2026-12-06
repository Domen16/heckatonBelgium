"""Personal alerts (the inbox): threshold crossings, anomaly events on tracked rules, and news that fits.

Runs in the collector every few minutes, and once right after a profile is saved. A new profile's inbox
is filled from the last ALERT_BACKFILL_DAYS days, so it is useful straight away.

News alerts use no LLM. An item qualifies when it names a tracked company, or when its score for the profile
is in the profile's own top 10% of the last 30 days and its label is at least the profile's minimum
importance (top 5% if it has no label yet). The score is embedding similarity plus small bonuses for
tracked products, markets, keywords and importance. The same story in another language (embedding
similarity >= 0.9 to an alert of the last 3 days) is not alerted twice.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import numpy as np
from psycopg.rows import dict_row

from .. import config, db
from . import embed, profile as profiles, thresholds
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
    if since is None:
        new = _rows(NEWS_SQL.format(where="n.published_at > %s"), (now - timedelta(days=config.ALERT_BACKFILL_DAYS),))
    else:
        new = _rows(NEWS_SQL.format(where="n.fetched_at > %s"), (since,))
    newest = max([r["fetched_at"] for r in new], default=since or now)
    if not new:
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


# ---------------------------------------------------------------- run

def run_profile(profile_id: str) -> int:
    p = profiles.get(profile_id)
    if p is None:
        return 0
    now = datetime.now(UTC)
    return run_watches(p, now) + run_events(p, now) + run_news(p, now)


def run() -> tuple[int, list[str]]:
    total, errors = 0, []
    for r in _rows("SELECT id FROM profiles ORDER BY created_at"):
        try:
            total += run_profile(str(r["id"]))
        except Exception as e:
            log.exception("alerts for profile %s failed", r["id"])
            errors.append(f"profile {r['id']}: {type(e).__name__}: {e}")
    return total, errors
