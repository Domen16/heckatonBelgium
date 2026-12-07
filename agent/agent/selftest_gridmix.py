"""Self-check for the Grid mix agent, on 3 real days of ENTSO-E data for Belgium (fixtures/entsoe_be_3days.json).
No model, $0, nothing stored: the views of migration 41 are rebuilt as TEMPORARY views over temporary tables
holding the fixture (temporary objects come first on the search path and vanish when the connection closes).
Each number from the views is checked against an independent computation in Python.
Run: docker compose run --rm --entrypoint python agent -m agent.selftest_gridmix
"""
import datetime as dt
import json
import os
import pathlib
from collections import defaultdict

import psycopg

from . import cards, gridmix as gm, router, tools

FIX = json.loads((pathlib.Path(__file__).parent / "fixtures" / "entsoe_be_3days.json").read_text(encoding="utf-8"))
VIEWS = ("market_daily_stats", "grid_mix_daily", "grid_latest", "grid_day")
results = []


def check(name: str, ok: bool, got=None):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"   got: {got}"))


conn = psycopg.connect(os.environ["DATABASE_URL"])
defs = {v: conn.execute("SELECT pg_get_viewdef(%s::regclass, true)", (v,)).fetchone()[0] for v in VIEWS}
conn.execute("""CREATE TEMP TABLE approved_claims (id bigserial, predicate text, happened_at timestamptz,
                value_num numeric, source_id bigint, learned_at timestamptz DEFAULT now())""")
conn.execute("""CREATE TEMP TABLE market_series (key text, predicate text, unit text, frequency text, status text)""")
# as in scripts/propose_generation_sources.sql: generation per fuel hourly, load quarter-hourly
fuel_freq = {k: ("quarter_hour" if k.startswith("entsoe_be_load_") else "hour") for k in {c["predicate"] for c in FIX["claims"]}}
for k, f in fuel_freq.items():
    conn.execute("INSERT INTO market_series VALUES (%s, %s, 'MW', %s, 'active')", (k, k, f))
with conn.cursor() as cur:
    cur.executemany("INSERT INTO approved_claims (predicate, happened_at, value_num, source_id) VALUES (%s, %s, %s, %s)",
                    [(c["predicate"], c["happened_at"], c["value_num"],
                      900000 + int(c["happened_at"][8:10])) for c in FIX["claims"]])
for v in VIEWS:
    conn.execute(f"CREATE TEMP VIEW {v} AS {defs[v]}")

# independent computation
pts = defaultdict(lambda: defaultdict(dict))        # day -> predicate -> {time: value}
for c in FIX["claims"]:
    t = dt.datetime.fromisoformat(c["happened_at"])
    pts[t.date()][c["predicate"]][t] = c["value_num"]
REN = {"wind_onshore", "wind_offshore", "solar", "biomass", "hydro_run_of_river", "other_renewable"}

got = gm.days(conn, 10)
check("3 UTC days, all complete", [str(d["day"]) for d in got] == ["2026-12-06", "2026-12-05", "2026-12-04"]
      and all(d["complete"] for d in got), [(d["day"], d["complete"]) for d in got])
check("the fixture has 24 hourly nuclear values and 96 quarter-hourly load values per day",
      all(len(pts[x]["entsoe_be_gen_nuclear"]) == 24 and len(pts[x]["entsoe_be_load_actual"]) == 96 for x in pts))
for d in got:
    day, p = d["day"], pts[d["day"]]
    energy = {k.removeprefix("entsoe_be_gen_"): sum(v.values()) * (0.25 if fuel_freq[k] == "quarter_hour" else 1)
              for k, v in p.items() if k.startswith("entsoe_be_gen_")}
    total = sum(energy.values())
    fs = gm.fuels(conn, day)
    check(f"{day}: each fuel's energy = sum of its hourly MW",
          all(abs(f["energy_mwh"] - energy[f["fuel"]]) < 0.2 for f in fs) and len(fs) == len(energy),
          [(f["fuel"], f["energy_mwh"], round(energy.get(f["fuel"], -1), 1)) for f in fs])
    check(f"{day}: shares add up to 100%", abs(sum(f["share_pct"] for f in fs) - 100) < 0.3,
          sum(f["share_pct"] for f in fs))
    ren = sum(e for f, e in energy.items() if f in REN)
    check(f"{day}: renewable share = (wind + solar + biomass + hydro) / total",
          abs(d["renewable_share_pct"] - round(100 * ren / total, 1)) < 0.11, (d["renewable_share_pct"], 100 * ren / total))
    check(f"{day}: low-carbon = renewable + nuclear",
          abs(d["low_carbon_share_pct"] - round(100 * (ren + energy["nuclear"]) / total, 1)) < 0.11)
    load, fc = p["entsoe_be_load_actual"], p["entsoe_be_load_forecast_da"]
    mape = sum(abs(fc[t] - v) / v for t, v in load.items() if t in fc) / sum(1 for t in load if t in fc) * 100
    check(f"{day}: load = sum of quarter-hours x 0.25, peak = highest quarter-hour",
          abs(d["load_mwh"] - sum(load.values()) * 0.25) < 0.2 and d["load_peak_mw"] == max(load.values()))
    check(f"{day}: forecast error (mean absolute %) matches", abs(d["forecast_mape_pct"] - mape) < 0.01,
          (d["forecast_mape_pct"], mape))
    hourly = defaultdict(list)
    for t, v in load.items():
        hourly[t.replace(minute=0)].append(v)
    res = [sum(h) / 4 - sum(p[k][t] for k in ("entsoe_be_gen_wind_onshore", "entsoe_be_gen_wind_offshore",
                                              "entsoe_be_gen_solar"))
           for t, h in hourly.items() if len(h) == 4 and all(t in p[k] for k in (
               "entsoe_be_gen_wind_onshore", "entsoe_be_gen_wind_offshore", "entsoe_be_gen_solar"))]
    check(f"{day}: residual load peak = max(hourly load - wind - solar)",
          abs(d["residual_peak_mw"] - max(res)) < 0.11, (d["residual_peak_mw"], max(res)))
    pumping = sum(p.get("entsoe_be_cons_hydro_pumped_storage", {}).values())
    check(f"{day}: pumping ({pumping:,.0f} MWh) is not counted as generation",
          all("cons" not in f["fuel"] for f in fs) and abs(d["gen_mwh"] - total) < 0.5, (d["gen_mwh"], total))

d = gm.summary(conn)
check("summary() picks the latest complete day", d and str(d["day"]) == "2026-12-06", d and d["day"])
print("      ", gm.headline(d))
check("the headline states low-carbon, peak and forecast error",
      "low-carbon" in gm.headline(d) and "MW" in gm.headline(d) and "%" in gm.headline(d))

# an incomplete day is never 'complete'
conn.execute("""INSERT INTO approved_claims (predicate, happened_at, value_num, source_id)
                SELECT predicate, happened_at + interval '3 days', value_num, 1 FROM approved_claims
                WHERE predicate = 'entsoe_be_load_actual' AND happened_at < '2026-12-06T12:00Z'
                  AND happened_at >= '2026-12-06T00:00Z'""")
check("a day with half its load data is incomplete",
      [x["complete"] for x in gm.days(conn, 10) if str(x["day"]) == "2026-12-09"] == [False])

# Ask tool, routing, cards
with conn.cursor() as cur:
    rows = [dict(zip([c.name for c in cur.description], r))
            for r in tools.RUNNERS["generation_mix"](cur, {"date_from": "2026-12-04", "date_to": "2026-12-06"})]
check("the Ask tool returns the 3 days with their fuels", len(rows) == 3 and all("nuclear" in r["fuels"] for r in rows),
      [r["day"] for r in rows])
ev = tools._meaning("generation_mix", {}, rows[-1])
check("its evidence cites a source and says the net position is an estimate",
      ev and ev[0][0].startswith("source:") and "ESTIMATE" in ev[0][1], ev[:1])
for q, want in [("What was Belgium's generation mix yesterday?", True), ("How much wind was produced on Friday?", True),
                ("How good was the load forecast last week?", True),
                ("What was the imbalance price at 14:00 yesterday?", False)]:
    intents, _ = router.by_rules(q, [], [])
    check(f"'{q}' {'routes' if want else 'does not route'} to gridmix", ("gridmix" in intents) == want, intents)
cs = cards.gridmix(conn, 7)
check("one card per complete day, each with its sources", len(cs) == 3 and all(c["headline"].endswith("low-carbon")
                                                                                 for c in cs), [c["headline"] for c in cs])

print(f"\n{sum(results)}/{len(results)} passed")
conn.close()
raise SystemExit(0 if all(results) else 1)
