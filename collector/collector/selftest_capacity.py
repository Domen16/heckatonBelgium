"""Selftest for capacity.py (Elia aFRR/mFRR capacity bids): fixed bids, no network, no database.

  docker compose run --rm --no-deps -T --entrypoint python collector -m collector.selftest_capacity
"""
from __future__ import annotations

import datetime as dt

from . import capacity as c

DAY = "2026-12-06T23:00:00+00:00"          # delivery day 7 Dec (local midnight, in UTC)
AFRR = [  # price, offered, awarded; direction Up unless said
    {"deliverydate": DAY, "capacitybiddeliveryperiod": "16-20", "regulationdirection": "Up", "price": 10, "afrrofferedvolume": 50, "afrrawardedvolumemw": 50},
    {"deliverydate": DAY, "capacitybiddeliveryperiod": "16-20", "regulationdirection": "Up", "price": 30, "afrrofferedvolume": 60, "afrrawardedvolumemw": 30},
    {"deliverydate": DAY, "capacitybiddeliveryperiod": "16-20", "regulationdirection": "Up", "price": 40, "afrrofferedvolume": 40, "afrrawardedvolumemw": 0},
    {"deliverydate": DAY, "capacitybiddeliveryperiod": "0-24", "regulationdirection": "Down", "price": 2, "afrrofferedvolume": 10, "afrrawardedvolumemw": 10},
]
MFRR = [
    {"deliverydate": DAY, "capacitybiddeliveryperiod": "16-20", "regulationdirection": "Up", "mfrrstdcapbidprice": 35, "mfrrofferedvolume": 100, "mfrrstdawardedvolume": 100},
    {"deliverydate": DAY, "capacitybiddeliveryperiod": "16-20", "regulationdirection": "Up", "mfrrstdcapbidprice": 50, "mfrrofferedvolume": 100, "mfrrstdawardedvolume": 50},
]


def run() -> None:
    a, m = c.bids("afrr", AFRR), c.bids("mfrr", MFRR)
    t = dt.datetime(2026, 12, 7, 15, tzinfo=dt.timezone.utc)       # 16-20 local = 15:00 UTC in winter
    assert (t, "up") in a and (t, "up") in m, sorted(a)
    downs = [k for k in a if k[1] == "down"]
    assert len(downs) == 6, "a 0-24 bid counts in all six blocks"

    v = c.block_values(a[(t, "up")], m[(t, "up")])
    # published statistics: awarded aFRR 80 MW, cost (50*10 + 30*30) * 4 h = 5600; avg 17.5; max 30
    assert v["afrr"] == {"offered": 150, "awarded": 80, "cost": 5600, "price_avg": 17.5, "price_max": 30}, v["afrr"]
    assert v["mfrr"]["awarded"] == 150 and v["mfrr"]["cost"] == (100 * 35 + 50 * 50) * 4, v["mfrr"]
    # separate: aFRR 80 MW from (10x50, 30x30) = 1400/h; mFRR 150 from (35x100, 50x50) = 6000/h -> 7400*4 = 29600
    # joint: aFRR bids left after the aFRR need: 30 MW @30 and 40 MW @40; the mFRR need of 150 MW then takes
    #        30 @30, 100 @35 (mFRR), 20 @40 = 900 + 3500 + 800 = 5200/h -> (1400 + 5200) * 4 = 26400; saving 3200
    assert v["est"] == {"cost_separate_est": 29600, "cost_joint_est": 26400, "saving_joint_est": 3200}, v["est"]

    claims = c.claims_for({"afrr": a, "mfrr": m}, {"afrr": "u/a", "mfrr": "u/m"}, {"legal_notes": "x"})
    est = [x for x in claims if x["predicate"].endswith("_est")]
    assert len(est) == 3 and all(x["qualifiers"]["quality_status"] == "estimate" for x in est)
    assert all("assumptions" in x["qualifiers"] for x in est)
    assert not any(x["qualifiers"]["quality_status"] for x in claims if not x["predicate"].endswith("_est"))
    keys = {s["key"] for s in c.series_defs()}
    assert {x["predicate"] for x in claims} <= keys, {x["predicate"] for x in claims} - keys
    assert c.fill([(5, 10)], 25)[0] == 50, "need above what is offered: takes all there is"
    print(f"selftest_capacity: OK ({len(claims)} claims, {len(keys)} series)")


if __name__ == "__main__":
    run()
