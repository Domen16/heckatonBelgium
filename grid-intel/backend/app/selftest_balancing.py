"""Self-test of the balancing calculations and data-quality checks (pure functions, no database, no network).

    python -m app.selftest_balancing
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import anomalies, balancing as b, catalog, quality
from .sources import entsoe

UTC = timezone.utc
T0 = datetime(2026, 12, 8, 17, 0, tzinfo=UTC)          # a Tuesday, 18:00 in Brussels
M = timedelta(minutes=1)
failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def close(a: float | None, x: float, tol: float = 0.05) -> bool:
    return a is not None and abs(a - x) <= tol


# ---- projection: mean of the last 15 minutes (the backtest's best)
pts = [(T0 + i * M, -100.0 - 10 * i) for i in range(15)]          # −100 … −240
proj = b.projection(pts)
check("projection = mean of the last 15 minutes", close(proj, -170), f"got {proj}")
check("projection needs 10 of 15 minutes", b.projection(pts[:5]) is None)

# ---- reserves: short system, need beyond 1.25x the aFRR offered
r = b.reserves(si_proj=-500, afrr_up=280, afrr_down=0, off_afrr_up=300, off_afrr_down=250, off_mfrr_up=400, off_mfrr_down=300)
check("upward margin = offered aFRR + mFRR − need", close(r.margin_up, 200), f"{r.margin_up}")
check("upward reserves left %", close(r.left_up_pct, 100 * 200 / 700), f"{r.left_up_pct}")
check("downward margin untouched when short", close(r.margin_down, 550), f"{r.margin_down}")
check("aFRR use %", close(r.use_up_pct, 100 * 280 / 300), f"{r.use_up_pct}")
check("mFRR advised upward (need 500 > 1.25 × 300)", r.advice == 1, f"{r.advice}")
r = b.reserves(si_proj=-350, afrr_up=290, afrr_down=0, off_afrr_up=300, off_afrr_down=250, off_mfrr_up=400, off_mfrr_down=300)
check("aFRR busy but need within 1.25x: no advice", r.advice == 0, f"{r.advice}")
r = b.reserves(si_proj=-100, afrr_up=50, afrr_down=0, off_afrr_up=300, off_afrr_down=250, off_mfrr_up=400, off_mfrr_down=300)
check("no mFRR advice in a calm quarter-hour", r.advice == 0, f"{r.advice}")
r = b.reserves(si_proj=400, afrr_up=0, afrr_down=100, off_afrr_up=300, off_afrr_down=250, off_mfrr_up=400, off_mfrr_down=50)
check("mFRR advised downward (need 400 > 1.25 × 250)", r.advice == -1, f"{r.advice}")
check("downward reserves cannot cover: negative %", r.left_down_pct is not None and r.left_down_pct < 0, f"{r.left_down_pct}")
r = b.reserves(si_proj=None, afrr_up=50, afrr_down=0, off_afrr_up=None, off_afrr_down=None, off_mfrr_up=None, off_mfrr_down=None)
check("no projection, no offers: nothing estimated", r.margin_up is None and r.advice is None and r.use_up_pct is None)

# ---- minute rows: NRV and the SI = ACE − NRV split
d = {sid: {} for sid in (b.SI1, b.ACE1, b.AFRR_UP, b.AFRR_DOWN, b.IGCC_UP, b.IGCC_DOWN, *b.OFFERED.values())}
for i in range(15):
    t = T0 + i * M
    d[b.SI1][t], d[b.ACE1][t] = -300.0, -50.0
    d[b.AFRR_UP][t], d[b.AFRR_DOWN][t], d[b.IGCC_UP][t], d[b.IGCC_DOWN][t] = 150.0, 0.0, 60.0, 10.0
for sid, v in zip(b.OFFERED.values(), (300.0, 250.0, 400.0, 300.0)):
    d[sid][T0] = v
rows = {(s, t): v for s, t, v, _ in b.minute_rows(d, T0)}
last = T0 + 14 * M
check("partial NRV = aFRR up − down + IGCC up − down", rows.get(("be.calc.nrv_partial_1m", last)) == 200)
check("other regulation = (ACE − SI) − partial NRV", rows.get(("be.calc.nrv_other_1m", last)) == 50)
check("flat SI projects flat", rows.get(("be.calc.si_proj15_1m", last)) == -300)
check("quarter-hour offer used for every minute", rows.get(("be.calc.reserve_margin_up_1m", last)) == 400)

# ---- imbalance price: Elia's rule with the previous quarter-hour's MIP / MDP
table = {0: 0.0, 3: 8.0, 6: 90.0}
check("short: MIP + α", close(b.price_estimate(-650, -620, 200.0, 40.0, table), 290.0))
check("long: MDP − α", close(b.price_estimate(80, 20, 200.0, 40.0, table), 40.0))
check("α from the nearest band with history", close(b.alpha_for(table, 420), 8.0))
si = {T0 + i * b.QH: (-700.0 if i % 2 else 650.0) for i in range(40)}
alpha = {t: (90.0 if abs(v) > 600 else 0.0) for t, v in si.items()}
check("α table: median per |SI| band", b.alpha_table(si, alpha).get(6) == 90.0, f"{b.alpha_table(si, alpha)}")

# ---- forecast error: constant miss of +100 MW
meas = {T0 + i * b.QH: 1100.0 for i in range(100)}
fc = {t: 1000.0 for t in meas}
fr = {(s, t): v for s, t, v, _ in b.forecast_rows("wind", meas, fc, T0)}
t_last = T0 + 99 * b.QH
check("rolling MAE 24 h", fr.get(("be.calc.fc_err.wind.mae_24h", t_last)) == 100)
check("rolling bias 24 h", fr.get(("be.calc.fc_err.wind.bias_24h", t_last)) == 100)
check("7-day MAE waits for enough history", ("be.calc.fc_err.wind.mae_7d", t_last) not in fr)

# ---- typical day: 8 weeks of Tuesdays around 18:00 at ~100 MW, today −900 MW
def tuesdays(t0: datetime) -> dict:
    s = {}
    for w in range(1, 9):
        for dq in (-1, 0, 1):
            s[t0 - timedelta(weeks=w) + dq * b.QH] = 100.0 + 10 * w + dq
    s[t0] = -900.0
    return s


T_WINTER = datetime(2026, 3, 17, 17, 0, tzinfo=UTC)    # a Tuesday; the 8 weeks before are all CET
ty = {(s, t): v for s, t, v, _ in b.typical_rows("si", tuesdays(T_WINTER), T_WINTER, 50.0)}
score = ty.get(("be.calc.typical.si.score", T_WINTER))
check("unusual for a Tuesday evening: big negative score", score is not None and score < -1.5, f"{score}")
check("typical median over 8 weeks (145 MW)", close(ty.get(("be.calc.typical.si.p50", T_WINTER)), 145, 1),
      f"{ty.get(('be.calc.typical.si.p50', T_WINTER))}")
# Across the clock change (25 Oct 2026) the same UTC time is another local hour: those weeks are not "the same time".
ty = {(s, t): v for s, t, v, _ in b.typical_rows("si", tuesdays(T0), T0, 50.0)}
check("Brussels time: weeks before the clock change are left out (median of 6 weeks, 135 MW)",
      close(ty.get(("be.calc.typical.si.p50", T0)), 135, 1), f"{ty.get(('be.calc.typical.si.p50', T0))}")

# ---- ENTSO-E offered bids: A03 curve carried forward, standard + specific products summed
xml = b"""<?xml version="1.0"?><Balancing_MarketDocument xmlns="urn:x">
<TimeSeries><flowDirection.direction>A01</flowDirection.direction><Period><timeInterval><start>2026-12-10T05:00Z</start>
<end>2026-12-10T06:00Z</end></timeInterval><resolution>PT15M</resolution>
<Point><position>1</position><quantity>300</quantity></Point><Point><position>3</position><quantity>320</quantity></Point>
</Period></TimeSeries>
<TimeSeries><flowDirection.direction>A01</flowDirection.direction><Period><timeInterval><start>2026-12-10T05:00Z</start>
<end>2026-12-10T05:30Z</end></timeInterval><resolution>PT15M</resolution>
<Point><position>1</position><quantity>10</quantity></Point></Period></TimeSeries>
<TimeSeries><flowDirection.direction>A02</flowDirection.direction><Period><timeInterval><start>2026-12-10T05:00Z</start>
<end>2026-12-10T05:15Z</end></timeInterval><resolution>PT15M</resolution>
<Point><position>1</position><quantity>200</quantity></Point></Period></TimeSeries></Balancing_MarketDocument>"""
bids = {(s, t.strftime("%H:%M")): v for s, t, v, _ in entsoe.parse_bids(xml, "afrr")}
check("bids: carried forward to the end of the period (4 quarter-hours up)",
      [bids.get(("be.reserve.afrr_offered_up", h)) for h in ("05:00", "05:15", "05:30", "05:45")] == [310, 310, 320, 320],
      f"{bids}")
check("bids: downward separate", bids.get(("be.reserve.afrr_offered_down", "05:00")) == 200)

# ---- data quality
now = T0 + 30 * M
chk = quality.CHECKS[0]
fresh = [(T0 + i * M, float(-100 - i)) for i in range(29)]
check("fresh, varying data: no problem", quality.find_problems(chk, fresh, now) == [])
late = [(T0 + i * M, float(-100 - i)) for i in range(10)]
check("late data: dq_missing", [p.rule for p in quality.find_problems(chk, late, now)] == ["dq_missing"])
frozen = [(T0 + i * M, -123.0) for i in range(29)]
check("frozen data: dq_frozen", [p.rule for p in quality.find_problems(chk, frozen, now)] == ["dq_frozen"])
zeros = [(T0 + i * M, 0.0) for i in range(29)]
check("zeros are not 'frozen' (no activation is normal)",
      quality.find_problems(quality.CHECKS[2], zeros, now) == [])
spike = fresh[:-1] + [(T0 + 28 * M, 9999.0)]
check("out-of-range: dq_range", [p.rule for p in quality.find_problems(chk, spike, now)] == ["dq_range"])

# ---- catalogue and rules are consistent
calc_ids = [r.series_id for r in anomalies.rules() if r.series_id.startswith("be.calc.")]
check("every new rule watches a catalogued series", all(catalog.definition(s) for s in calc_ids), f"{calc_ids}")
check("every derived series is catalogued",
      all(catalog.definition(s) for s, *_ in b.minute_rows(d, T0)) and all(catalog.definition(s) for s, *_ in fr))

print()
print(f"{len(failures)} failure(s)" if failures else "all checks passed")
raise SystemExit(1 if failures else 0)
