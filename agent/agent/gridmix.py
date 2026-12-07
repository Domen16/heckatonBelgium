"""The Grid mix agent: what produced Belgium's electricity, how much was used, and how good the forecast was.
Plain code, no model, $0.

  python -m agent gridmix [DAY]          one UTC day (default: the latest complete day)
  python -m agent gridmix --days 7       a line per day

Data: ENTSO-E Transparency Platform for Belgium (source 'ENTSO-E generation per fuel and total load (BE)'):
actual generation per fuel (A75, hourly), actual total load and the day-ahead load forecast (A65, quarter-hourly).
The values are ENTSO-E's own. Everything per day is computed in the database views of migration 41, so the alerts
(collector), cards, Ask and the API all show the same numbers:
  grid_mix_daily   per day and fuel: energy (MWh = mean MW x hours covered), mean / max MW
  grid_day         per day: demand, peak, forecast error (mean absolute % and bias), renewable / low-carbon / fossil
                   shares, residual load (load - wind - solar, hourly), generation minus load (an ESTIMATE of the
                   net position, not a measured cross-border flow), complete or not
Shares are of total generation in Belgium. Waste, other, pumped storage and batteries count in the total but in none
of the renewable / low-carbon / fossil groups.
"""
from __future__ import annotations

import datetime as dt
import sys

FUEL_NAMES = {"nuclear": "Nuclear", "fossil_gas": "Gas", "wind_onshore": "Wind onshore",
              "wind_offshore": "Wind offshore", "solar": "Solar", "biomass": "Biomass", "waste": "Waste",
              "hydro_run_of_river": "Hydro run-of-river", "hydro_pumped_storage": "Pumped storage",
              "energy_storage": "Batteries", "other_renewable": "Other renewable", "other": "Other",
              "hard_coal": "Coal", "fossil_oil": "Oil"}
DAY_COLS = ("day", "load_points", "load_mwh", "load_mean_mw", "load_peak_mw", "load_peak_at", "load_min_mw",
            "forecast_points", "forecast_mape_pct", "forecast_bias_mw", "gen_mwh", "renewable_mwh", "low_carbon_mwh",
            "fossil_mwh", "renewable_share_pct", "low_carbon_share_pct", "fossil_share_pct", "residual_peak_mw",
            "residual_min_mw", "residual_hours", "gen_minus_load_mwh", "complete", "source_ids")


def _num(x):
    return None if x is None else float(x)


def fuels(conn, day: dt.date) -> list[dict]:
    """Each fuel's energy and share of total generation on one UTC day, largest first."""
    rows = conn.execute("""SELECT fuel, energy_mwh, mean_mw, max_mw, points, source_ids FROM grid_mix_daily
                           WHERE day = %s ORDER BY energy_mwh DESC""", (day,)).fetchall()
    total = sum(float(r[1] or 0) for r in rows)
    return [{"fuel": f, "name": FUEL_NAMES.get(f, f), "energy_mwh": _num(e), "mean_mw": _num(m), "max_mw": _num(x),
             "points": p, "share_pct": round(100 * float(e) / total, 1) if total and e is not None else None,
             "source_ids": list(s or [])} for f, e, m, x, p, s in rows]


def days(conn, n: int = 7, complete_only: bool = False, day: dt.date | None = None) -> list[dict]:
    rows = conn.execute(f"""SELECT {', '.join(DAY_COLS)} FROM grid_day
                            WHERE (%(d)s::date IS NULL OR day = %(d)s) AND (NOT %(c)s OR complete)
                            ORDER BY day DESC LIMIT %(n)s""", {"d": day, "c": complete_only, "n": n}).fetchall()
    out = []
    for r in rows:
        d = dict(zip(DAY_COLS, r))
        for k, v in d.items():
            if k not in ("day", "load_peak_at", "complete", "source_ids", "load_points", "forecast_points",
                         "residual_hours"):
                d[k] = _num(v)
        d["source_ids"] = list(d["source_ids"] or [])
        out.append(d)
    return out


def summary(conn, day: dt.date | None = None) -> dict | None:
    """One day (default: the latest complete one) with its fuels."""
    got = days(conn, 1, complete_only=day is None, day=day)
    if not got:
        return None
    d = got[0]
    d["fuels"] = fuels(conn, d["day"])
    return d


def headline(d: dict) -> str:
    top = [f for f in d.get("fuels", []) if f["share_pct"]][:3]
    mix = ", ".join(f"{f['name'].lower()} {f['share_pct']:g}%" for f in top)
    return (f"Belgium {d['day']} (UTC): low-carbon {d['low_carbon_share_pct']:g}% of generation ({mix}); "
            f"load peak {d['load_peak_mw']:,.0f} MW; day-ahead forecast off by {d['forecast_mape_pct']:g}% on average"
            if d.get("low_carbon_share_pct") is not None and d.get("load_peak_mw") is not None
            and d.get("forecast_mape_pct") is not None else f"Belgium {d['day']}: incomplete data")


def main(argv: list[str]) -> int:
    import argparse
    import os

    import psycopg
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="agent gridmix")
    ap.add_argument("day", nargs="?", type=dt.date.fromisoformat)
    ap.add_argument("--days", type=int)
    a = ap.parse_args(argv)
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        if a.days:
            for d in days(conn, a.days):
                print(f"{d['day']}  load {d['load_mwh'] or 0:>9,.0f} MWh  peak {d['load_peak_mw'] or 0:>7,.0f} MW  "
                      f"gen {d['gen_mwh'] or 0:>9,.0f} MWh  low-carbon {d['low_carbon_share_pct'] or 0:5.1f}%  "
                      f"renewable {d['renewable_share_pct'] or 0:5.1f}%  forecast error "
                      f"{d['forecast_mape_pct'] or 0:4.1f}%  {'complete' if d['complete'] else 'INCOMPLETE'}")
            return 0
        d = summary(conn, a.day)
        if not d:
            print("no generation / load data yet (is the ENTSO-E generation source approved and collected?)")
            return 0
        print(headline(d))
        for f in d["fuels"]:
            print(f"  {f['name']:20} {f['energy_mwh']:>9,.0f} MWh  {f['share_pct'] or 0:5.1f}%  "
                  f"mean {f['mean_mw']:,.0f} MW  max {f['max_mw']:,.0f} MW")
        print(f"  residual load (load - wind - solar): {d['residual_min_mw']} to {d['residual_peak_mw']} MW; "
              f"generation minus load: {d['gen_minus_load_mwh']} MWh (estimate, not a measured flow)")
        return 0
