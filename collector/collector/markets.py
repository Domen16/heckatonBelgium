"""The Markets agent: tracked series, daily statistics, anomaly and regime flags. Plain code, no model, $0.

  python -m collector markets run [--quiet]     flag every complete day of every active series (idempotent)
  python -m collector markets list              the series registry, with what is live and what is waiting
  python -m collector markets stats SERIES [--days 14]

How a day is judged, against the series' own recent days (the trailing window, up to 14 days before it):
  high_anomaly / low_anomaly   the day's highest (lowest) quarter-hour is far outside the window: more than K
                               robust deviations from the window's median (median absolute deviation x 1.4826)
                               AND beyond the window's own most extreme value. Notable; major when 2K or more.
  volatile / calm              the day's spread (standard deviation) is at least 2x (at most 0.5x) the median
                               daily spread of the window. Info.
  long / short                 system imbalance only: the day's average is above +X MW or below -X MW. Info.
Monthly series (World Bank Pink Sheet) are judged per month by judge_month: high / low anomaly against the 24
months before, and big_move for a change of 20% or more vs the month before (major from 40%).
Only complete past days are judged (at least 90 of 96 quarter-hours, 22 of 24 hours, 6 of 6 four-hour blocks). A day needs at least 2 earlier days.
A re-computation that gives a different value adds a correction row; nothing is overwritten.
Same-day topic events and documents are attached as CONTEXT: they happened on the same day, which does not
mean they caused anything.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics
import sys

import psycopg
from psycopg.types.json import Jsonb

PARAMS = {"window_days": 14, "min_days": 2, "k": 6.0, "volatile_ratio": 2.0, "calm_ratio": 0.5,
          "min_points": 90, "imbalance_mw": 100.0}
CONTEXT_NOTE = "same day; context only, not a cause"
# a complete day: at least 90 of 96 quarter-hours, 22 of 24 hours, or all 6 four-hour blocks (FCR auctions)
MIN_POINTS = {"quarter_hour": 90, "half_hour": 45, "hour": 22, "four_hour": 6}


def _points(conn, predicate: str) -> dict[dt.date, list[tuple]]:
    """Latest version of each quarter-hour value: day -> [(at, value, claim_id, source_id)]."""
    days: dict = {}
    for at, v, cid, sid in conn.execute("""
            SELECT DISTINCT ON (happened_at) happened_at, value_num, id, source_id FROM approved_claims
            WHERE predicate = %s AND value_num IS NOT NULL
            ORDER BY happened_at, learned_at DESC, id DESC""", (predicate,)):
        days.setdefault(at.astimezone(dt.timezone.utc).date(), []).append((at, float(v), cid, sid))
    return days


def robust(values: list[float]) -> tuple[float, float]:
    """(median, robust spread): median absolute deviation x 1.4826, never below 1% of |median| or 1.0."""
    med = statistics.median(values)
    mad = statistics.median(abs(v - med) for v in values) * 1.4826
    return med, max(mad, abs(med) * 0.01, 1.0)


def judge_day(day_pts: list[tuple], window: list[list[tuple]], series: str, p: dict = PARAMS) -> list[dict]:
    """Flags for one day, given the earlier days of the window (each a list of points). Pure: easy to test."""
    vals = [v for _, v, *_ in day_pts]
    pool = [v for d in window for _, v, *_ in d]
    med, spread = robust(pool)
    hi = max(day_pts, key=lambda x: x[1])
    lo = min(day_pts, key=lambda x: x[1])
    base = {"window_days": len(window), "window_points": len(pool), "median": round(med, 2),
            "robust_spread": round(spread, 2), "window_max": max(pool), "window_min": min(pool), "k": p["k"]}
    out = []
    for flag, pt, z, beyond in (("high_anomaly", hi, (hi[1] - med) / spread, hi[1] > max(pool)),
                                ("low_anomaly", lo, (med - lo[1]) / spread, lo[1] < min(pool))):
        if z >= p["k"] and beyond:
            word = "highest" if flag == "high_anomaly" else "lowest"
            out.append({"flag": flag, "severity": "major" if z >= 2 * p["k"] else "notable", "value": pt[1],
                        "claim_ids": [pt[2]], "source_ids": [pt[3]], "baseline": {**base, "deviations": round(z, 1)},
                        "reason": f"{word} value {pt[1]:g} at {pt[0]:%H:%M} UTC is {z:.1f} robust deviations from the "
                                  f"median {med:g} of the {len(window)} days before, and beyond their "
                                  f"{'maximum' if flag == 'high_anomaly' else 'minimum'} "
                                  f"{max(pool) if flag == 'high_anomaly' else min(pool):g}"})
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    sds = [statistics.stdev([v for _, v, *_ in d]) for d in window if len(d) > 1]
    if sds:
        ref = statistics.median(sds)
        ratio = sd / ref if ref else 0.0
        b = {**base, "day_stddev": round(sd, 2), "window_median_stddev": round(ref, 2), "ratio": round(ratio, 2)}
        if ratio >= p["volatile_ratio"]:
            out.append({"flag": "volatile", "severity": "info", "value": round(sd, 2), "claim_ids": [hi[2], lo[2]],
                        "source_ids": sorted({x[3] for x in day_pts}), "baseline": b,
                        "reason": f"spread {sd:.1f} is {ratio:.1f}x the usual daily spread {ref:.1f} of the "
                                  f"{len(window)} days before"})
        elif ref and ratio <= p["calm_ratio"]:
            out.append({"flag": "calm", "severity": "info", "value": round(sd, 2), "claim_ids": [],
                        "source_ids": sorted({x[3] for x in day_pts}), "baseline": b,
                        "reason": f"spread {sd:.1f} is only {ratio:.1f}x the usual daily spread {ref:.1f}"})
    if series == "system_imbalance":
        mean = statistics.fmean(vals)
        if abs(mean) >= p["imbalance_mw"]:
            out.append({"flag": "long" if mean > 0 else "short", "severity": "info", "value": round(mean, 2),
                        "claim_ids": [], "source_ids": sorted({x[3] for x in day_pts}),
                        "baseline": {"threshold_mw": p["imbalance_mw"]},
                        "reason": f"average system imbalance {mean:+.1f} MW over the day "
                                  f"({'long / surplus' if mean > 0 else 'short / deficit'})"})
    return out


def context(conn, day: dt.date) -> list[dict]:
    """Topic events dated that day and documents published that day. Labelled: context, not cause."""
    out = [{"type": "topic_event", "topic": t, "what": f"{et} {d}: {title}", "publisher": pub, "url": url,
            "ref": f"doc:{ch}", "note": CONTEXT_NOTE}
           for t, et, d, title, pub, url, ch in conn.execute("""
               SELECT topic, event_type, event_date, title, publisher, url, chunk_id FROM approved_topic_events
               WHERE event_date = %s ORDER BY id""", (day,))]
    out += [{"type": "document", "what": title, "publisher": pub, "url": url, "ref": f"source:{sid}",
             "note": CONTEXT_NOTE}
            for sid, title, pub, url in conn.execute("""
               SELECT id, title, publisher, url FROM approved_sources
               WHERE publisher <> 'Elia' AND (published_at AT TIME ZONE 'UTC')::date = %s
                 AND id IN (SELECT id FROM current_document_sources) ORDER BY id""", (day,))]
    out += outage_context(conn, day)
    return out[:10]


def outage_context(conn, day: dt.date, min_mw: float = 100.0) -> list[dict]:
    """Forced (unplanned) outages of min_mw or more in BE or a neighbour that were active during the UTC day.
    Context only: an outage on the same day does not mean it caused a price move."""
    t0 = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
    try:
        rows = conn.execute("""
            SELECT id, asset_name, bidding_zone, unavailable_mw, starts_at, ends_at, publisher, url, source_id
            FROM current_outages WHERE state <> 'cancelled' AND NOT planned AND unavailable_mw >= %s
              AND bidding_zone IN ('BE', 'FR', 'NL', 'DE', 'LU')
              AND starts_at < %s AND (ends_at IS NULL OR ends_at > %s)
            ORDER BY unavailable_mw DESC LIMIT 5""", (min_mw, t0 + dt.timedelta(days=1), t0)).fetchall()
    except Exception:                       # the outage tables come with migration 34
        conn.rollback()
        return []
    return [{"type": "outage", "what": f"forced outage {name} ({zone}), {float(mw):,.0f} MW unavailable, "
                                       f"{s:%d %b %H:%M} to {e:%d %b %H:%M} UTC" if e else
                                       f"forced outage {name} ({zone}), {float(mw):,.0f} MW unavailable from "
                                       f"{s:%d %b %H:%M} UTC",
             "publisher": pub, "url": url, "ref": f"source:{sid}", "outage_id": oid, "note": CONTEXT_NOTE}
            for oid, name, zone, mw, s, e, pub, url, sid in rows]


def _save(conn, series: str, day: dt.date, f: dict, ctx: list) -> str:
    base = f"{series}:{day}:{f['flag']}"
    cur = conn.execute("""SELECT id, value, dedup_key FROM current_market_flags
                          WHERE split_part(dedup_key, '#', 1) = %s ORDER BY id DESC LIMIT 1""", (base,)).fetchone()
    if cur and cur[1] is not None and round(float(cur[1]), 2) == round(float(f["value"]), 2):
        return "unchanged"
    n = conn.execute("SELECT count(*) FROM market_flags WHERE split_part(dedup_key, '#', 1) = %s", (base,)).fetchone()[0]
    conn.execute("""INSERT INTO market_flags (series, day, flag, severity, value, baseline, reason, claim_ids, source_ids,
                                              context, dedup_key, supersedes, correction_reason)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                 (series, day, f["flag"], f["severity"], f["value"], Jsonb(f["baseline"]), f["reason"], f["claim_ids"],
                  f["source_ids"], Jsonb(ctx), base if n == 0 else f"{base}#{n + 1}", cur[0] if cur else None,
                  f"recomputed: value {cur[1]} -> {f['value']}" if cur else None))
    return "corrected" if cur else "new"


MONTHLY = {"window_months": 24, "min_months": 12, "k": 4.0, "move_pct": 20.0, "major_move_pct": 40.0,
           "min_spread_pct": 3.0}   # monthly averages drift slowly: a spread below 3% of the median is not "usual"


def judge_month(month: dt.date, value: float, claim_id, source_id, before: list[float], p: dict = MONTHLY) -> list[dict]:
    """Flags for one month of a monthly series, given the earlier months (oldest first). Pure: easy to test.
      high_anomaly / low_anomaly  more than K robust deviations from the median of the window AND beyond its range
      big_move                    at least move_pct % up or down vs the month before (major from major_move_pct %)"""
    out = []
    window = before[-p["window_months"]:]
    if len(window) >= p["min_months"]:
        med, spread = robust(window)
        spread = max(spread, abs(med) * p["min_spread_pct"] / 100)
        base = {"window_months": len(window), "median": round(med, 2), "robust_spread": round(spread, 2),
                "window_max": max(window), "window_min": min(window), "k": p["k"]}
        for flag, z, beyond in (("high_anomaly", (value - med) / spread, value > max(window)),
                                ("low_anomaly", (med - value) / spread, value < min(window))):
            if z >= p["k"] and beyond:
                out.append({"flag": flag, "severity": "major" if z >= 2 * p["k"] else "notable", "value": value,
                            "claim_ids": [claim_id], "source_ids": [source_id],
                            "baseline": {**base, "deviations": round(z, 1)},
                            "reason": f"{month:%B %Y} value {value:g} is {z:.1f} robust deviations from the median "
                                      f"{med:g} of the {len(window)} months before, and "
                                      f"{'above their maximum' if flag == 'high_anomaly' else 'below their minimum'} "
                                      f"{max(window) if flag == 'high_anomaly' else min(window):g}"})
    if before and before[-1]:
        pct = 100 * (value - before[-1]) / abs(before[-1])
        if abs(pct) >= p["move_pct"]:
            out.append({"flag": "big_move", "severity": "major" if abs(pct) >= p["major_move_pct"] else "notable",
                        "value": value, "claim_ids": [claim_id], "source_ids": [source_id],
                        "baseline": {"previous": before[-1], "change_pct": round(pct, 1), "threshold_pct": p["move_pct"]},
                        "reason": f"{month:%B %Y} value {value:g} is {pct:+.1f}% vs the month before ({before[-1]:g})"})
    return out


def run_monthly(conn, quiet: bool = False, p: dict = MONTHLY) -> dict:
    tot = {"series": 0, "months": 0, "new": 0, "corrected": 0, "unchanged": 0}
    for (key,) in conn.execute("""SELECT key FROM market_series WHERE status = 'active' AND frequency = 'month'
                                  ORDER BY key""").fetchall():
        tot["series"] += 1
        rows = conn.execute("""SELECT month, value, claim_id, source_id FROM market_monthly_stats
                               WHERE series = %s ORDER BY month""", (key,)).fetchall()
        for i, (month, value, cid, sid) in enumerate(rows):
            if i == 0:
                continue
            tot["months"] += 1
            for f in judge_month(month, float(value), cid, sid, [float(r[1]) for r in rows[:i]], p):
                r = _save(conn, key, month, f, [])
                tot[r] += 1
                if not quiet and r != "unchanged":
                    print(f"  {key} {month:%Y-%m} {f['flag']:12} [{f['severity']}] {f['reason']}")
    print("markets monthly:", json.dumps(tot))
    return tot


def run(conn, quiet: bool = False, p: dict = PARAMS) -> dict:
    today = dt.datetime.now(dt.timezone.utc).date()
    tot = {"series": 0, "days": 0, "new": 0, "corrected": 0, "unchanged": 0}
    for key, predicate, freq in conn.execute("""SELECT key, predicate, frequency FROM market_series
                                                WHERE status = 'active' AND frequency <> 'month' ORDER BY key""").fetchall():
        tot["series"] += 1
        days = _points(conn, predicate)
        need = MIN_POINTS.get(freq, p["min_points"])
        full = sorted(d for d, pts in days.items() if len(pts) >= need and d < today)
        for i, day in enumerate(full):
            window = [days[d] for d in full[:i] if (day - d).days <= p["window_days"]]
            if len(window) < p["min_days"]:
                continue
            tot["days"] += 1
            for f in judge_day(days[day], window, key, p):
                r = _save(conn, key, day, f, context(conn, day))
                tot[r] += 1
                if not quiet and r != "unchanged":
                    print(f"  {key} {day} {f['flag']:12} [{f['severity']}] {f['reason']}")
    print("markets:", json.dumps(tot))
    return tot


def add_parser(sub) -> None:
    m = sub.add_parser("markets", help="Markets agent: series registry, daily stats, anomaly and regime flags ($0)")
    m.add_argument("mcmd", choices=["run", "list", "stats"])
    m.add_argument("series", nargs="?")
    m.add_argument("--days", type=int, default=14)
    m.add_argument("--quiet", action="store_true")
    m.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    a.cmd = a.mcmd
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.cmd == "run":
            run(conn, a.quiet)
            run_monthly(conn, a.quiet)
            return 0
        if a.cmd == "list":
            for k, name, prov, status, note in conn.execute(
                    "SELECT key, name, provider, status, status_note FROM market_series ORDER BY status, key"):
                print(f"{k:30} {prov:7} {status:18} {name}" + (f"\n{'':57}{note}" if note else ""))
            return 0
        for r in conn.execute("""SELECT day, points, min, max, mean, p05, p50, p95 FROM market_daily_stats
                                 WHERE series = %s ORDER BY day DESC LIMIT %s""", (a.series or "imbalance_price", a.days)):
            print("  ".join(str(x) for x in r))
        return 0
