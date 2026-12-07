"""Self-check for the Markets agent: the day judge (pure), the stats view, flags, context labels. $0, no writes.
Run: docker compose run --rm --entrypoint python collector -m collector.selftest_markets
"""
import datetime as dt
import os

import psycopg

from .markets import CONTEXT_NOTE, context, judge_day, robust

results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


def day(values, d=1):
    t0 = dt.datetime(2026, 1, d, tzinfo=dt.timezone.utc)
    return [(t0 + dt.timedelta(minutes=15 * i), float(v), 1000 + i, 7) for i, v in enumerate(values)]


calm = [day([100 + (i % 5) for i in range(96)], d) for d in (1, 2, 3)]
flags = lambda vals, s="imbalance_price": {f["flag"] for f in judge_day(day(vals, 4), calm, s)}

check("robust spread never 0", robust([5, 5, 5])[1] >= 1.0)
check("an ordinary day has no flags", flags([100 + (i % 5) for i in range(96)]) == set(),
      flags([100 + (i % 5) for i in range(96)]))
check("one quarter-hour at 900 -> high_anomaly", "high_anomaly" in flags([102] * 95 + [900]))
spike = [f for f in judge_day(day([102] * 95 + [900], 4), calm, "imbalance_price") if f["flag"] == "high_anomaly"][0]
check("the anomaly cites the claim of its peak and says how far it is",
      spike["claim_ids"] == [1095] and "robust deviations" in spike["reason"], spike)
check("-1000 -> low_anomaly, major", any(f["flag"] == "low_anomaly" and f["severity"] == "major"
                                         for f in judge_day(day([102] * 95 + [-1000], 4), calm, "imbalance_price")))
check("a value inside the window's range is no anomaly", "high_anomaly" not in flags([102] * 95 + [104]))
check("a wide swing all day -> volatile", "volatile" in flags([0 if i % 2 else 200 for i in range(96)]))
check("a flat day after normal days -> calm",
      "calm" in {f["flag"] for f in judge_day(day([150] * 96, 4),
                                              [day([100 + (i % 40) for i in range(96)], d) for d in (1, 2, 3)],
                                              "imbalance_price")})
check("system imbalance averaging +250 MW -> long", "long" in flags([250] * 96, "system_imbalance"))
check("long/short only for system imbalance", "long" not in flags([250] * 96, "imbalance_price"))

conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
r = conn.execute("""SELECT points, min, max, p50, p95, complete FROM market_daily_stats
                    WHERE series = 'imbalance_price' AND day = '2026-12-04'""").fetchone()
check("stats 4 Dec: 96 points, min -1000, max 500, median 311.1, p95 447.52",
      r and (r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), r[5]) == (96, -1000, 500, 311.1, 447.52, True), r)
# percentiles and mean are rounded to cents, min / max are not (Grid Intel capacities have 3+ decimals): 0.01 slack
bad = conn.execute("""SELECT count(*) FROM market_daily_stats WHERE NOT (min - 0.01 <= p05 AND p05 <= p25 AND p25 <= p50
                      AND p50 <= p75 AND p75 <= p95 AND p95 <= max + 0.01 AND min - 0.01 <= mean AND mean <= max + 0.01)""").fetchone()[0]
check("every day: min <= p05 <= ... <= p95 <= max, mean in range", bad == 0, bad)
f = conn.execute("""SELECT f.value, c.value_num FROM current_market_flags f JOIN claims c ON c.id = f.claim_ids[1]
                    WHERE f.flag IN ('high_anomaly', 'low_anomaly')""").fetchall()
check(f"{len(f)} anomaly flags, each value equal to the claim it cites",
      f and all(float(a) == float(b) for a, b in f), f)
dup = conn.execute("""SELECT count(*) FROM (SELECT series, day, flag FROM current_market_flags
                      GROUP BY 1, 2, 3 HAVING count(*) > 1) x""").fetchone()[0]
check("one current flag per series, day and kind (re-runs add nothing)", dup == 0, dup)
ctx = context(conn, dt.date(2026, 12, 1))
check(f"context for 1 Dec: {len(ctx)} item(s), each labelled context-not-cause",
      ctx and all(c["note"] == CONTEXT_NOTE and "not a cause" in c["note"] for c in ctx), ctx)
waiting = conn.execute("""SELECT key, status FROM market_series WHERE status <> 'active' AND provider <> 'worldbank'
                          ORDER BY key""").fetchall()
check("aFRR/mFRR volumes wait for a source, ENTSO-E slots wait for the token",
      {s for _, s in waiting} == {"needs_source", "waiting_for_token"} and len(waiting) == 4, waiting)
wb = conn.execute("SELECT key, status, registry_id FROM market_series WHERE provider = 'worldbank'").fetchall()
check("World Bank monthly series wait for Domen's approval of their source (not active before that)",
      len(wb) == 6 and all(s in ("waiting_for_approval", "active") and r for _, s, r in wb)
      and (all(s == "waiting_for_approval" for _, s, _ in wb) or conn.execute(
          "SELECT status = 'approved' FROM source_registry WHERE id = %s", (wb[0][2],)).fetchone()[0]), wb)

print(f"\n{sum(results)}/{len(results)} passed")
raise SystemExit(0 if all(results) else 1)
