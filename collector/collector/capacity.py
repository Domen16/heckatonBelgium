"""Elia's aFRR and mFRR balancing CAPACITY auctions, from Elia Open Data (ods207 aFRR, ods206 mFRR). No model, $0.

Elia publishes every offered and awarded capacity bid (anonymous), per delivery day and 4-hour block:
  ods207  aFRR capacity bids, up and down, awarded "by the regional procurement platform" (Elia's dataset text)
  ods206  mFRR capacity bids, up only ("local balancing capacity auctions"; mFRR Flex ended 22/05/2024)
A bid for block "0-24" covers all six blocks of the day.

Per delivery block (claims at the block's start, UTC; series frequency four_hour):
  elia_be_{afrr|mfrr}_cap_{up|down}_offered     MW offered
  elia_be_{afrr|mfrr}_cap_{up|down}_awarded     MW awarded
  elia_be_{afrr|mfrr}_cap_{up|down}_price_avg   EUR/MW/h, volume-weighted over the awarded bids
  elia_be_{afrr|mfrr}_cap_{up|down}_price_max   EUR/MW/h, highest awarded bid
  elia_be_{afrr|mfrr}_cap_{up|down}_cost        EUR for the 4 hours: sum of awarded MW x bid price x 4 (pay-as-bid,
                                                as the published price is per bid)
And an ESTIMATE (quality "estimate"; a what-if, not a published value), upward only, for the question "what if one
auction could also use aFRR bids to cover the mFRR need?":
  elia_be_frr_cap_up_cost_separate_est   EUR: cheapest aFRR bids cover the awarded aFRR MW, cheapest mFRR bids the
                                         awarded mFRR MW (two separate merit orders)
  elia_be_frr_cap_up_cost_joint_est      EUR: the same aFRR MW from aFRR bids, then the mFRR MW from the cheapest of
                                         the remaining aFRR bids AND the mFRR bids (aFRR may cover mFRR, not the reverse)
  elia_be_frr_cap_up_saving_joint_est    EUR: separate minus joint
Assumptions (written into each estimate's qualifiers): same awarded volumes as the real auctions, bids divisible,
pay-as-bid, every bid independent. The datasets cannot show that one BSP offers the same MW in both auctions, so
the saving is an UPPER BOUND; Elia's real awards come from an optimiser with more constraints (the simulated
separate cost is computed the same simple way, so the two estimates compare like with like).

The dataset descriptions (Elia's own text) are also stored as documents, so Ask can cite what the fields mean.

  python -m collector capacity dry-run <registry id> [--day YYYY-MM-DD]     what one day WOULD store
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import sys
from collections import defaultdict

UTC = dt.timezone.utc
BASE = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
DATASETS = {"afrr": "ods207", "mfrr": "ods206"}
BLOCKS = ((0, 4), (4, 8), (8, 12), (12, 16), (16, 20), (20, 24))
SUBJECT = "BE balancing capacity (Elia)"
PROVIDER = "elia"                 # market_series.provider (allowed values: migration 38)
NAMES = {"offered": ("offered", "MW"), "awarded": ("awarded", "MW"),
         "price_avg": ("average awarded price, volume-weighted", "EUR/MW/h"),
         "price_max": ("highest awarded price", "EUR/MW/h"), "cost": ("cost of the 4-hour block", "EUR")}
ESTIMATES = {
    "cost_separate_est": "FRR upward capacity cost, two separate merit orders (estimate, simulated)",
    "cost_joint_est": "FRR upward capacity cost if aFRR bids may also cover the mFRR need (estimate, what-if)",
    "saving_joint_est": "FRR upward capacity saving of a joint auction, upper bound (estimate, what-if)",
}
ASSUMPTIONS = ("what-if on Elia's published bids: same awarded MW as the real auctions; bids divisible; pay-as-bid; "
               "bids independent (one BSP offering the same MW in both auctions is not visible, so the saving is an "
               "upper bound); not Elia's optimiser")


def series_defs() -> list[dict]:
    out = []
    for prod, dirs in (("afrr", ("up", "down")), ("mfrr", ("up",))):
        for d in dirs:
            for k, (what, unit) in NAMES.items():
                key = f"elia_be_{prod}_cap_{d}_{k}"
                out.append({"key": key, "name": f"{prod[0]}FRR capacity {'upward' if d == 'up' else 'downward'}, {what} "
                                                f"(Elia auction)", "unit": unit, "estimate": False})
    for k, name in ESTIMATES.items():
        out.append({"key": f"elia_be_frr_cap_up_{k}", "name": name, "unit": "EUR", "estimate": True})
    return out


def _block(period: str) -> list[tuple[int, int]]:
    m = re.match(r"\s*(\d+)\s*-\s*(\d+)", str(period or ""))
    if not m:
        return []
    a, b = int(m.group(1)), int(m.group(2))
    return [blk for blk in BLOCKS if blk[0] >= a and blk[1] <= b]


def bids(prod: str, records: list[dict]) -> dict:
    """{(block_start_utc, direction): [(price, offered, awarded)]}; a 0-24 bid counts in every block."""
    out: dict = defaultdict(list)
    for r in records:
        day = dt.datetime.fromisoformat(str(r["deliverydate"]).replace("Z", "+00:00"))   # local midnight, in UTC
        if prod == "afrr":
            price, offered, awarded = r.get("price"), r.get("afrrofferedvolume"), r.get("afrrawardedvolumemw")
        else:
            price = r.get("mfrrstdcapbidprice")
            offered = r.get("mfrrofferedvolume")
            awarded = (r.get("mfrrstdawardedvolume") or 0) + (r.get("mfrrflexawardedvolume") or 0)
            if r.get("mfrrflexawardedvolume") and r.get("mfrrflexcapbidprice") is not None:
                price = price if price is not None else r["mfrrflexcapbidprice"]
        if price is None or offered is None:
            continue
        direction = str(r.get("regulationdirection") or "").lower()
        for a, _ in _block(r.get("capacitybiddeliveryperiod")):
            out[(day + dt.timedelta(hours=a), direction)].append((float(price), float(offered), float(awarded or 0)))
    return out


def fill(bids_: list[tuple[float, float]], need: float) -> tuple[float, list[tuple[float, float]]]:
    """Pay-as-bid cost per hour of `need` MW from the cheapest bids; returns (cost, the unused rest of each bid)."""
    cost, left, rest = 0.0, need, []
    for price, mw in sorted(bids_):
        take = min(mw, max(left, 0.0))
        cost += take * price
        left -= take
        if mw - take > 1e-9:
            rest.append((price, mw - take))
    return cost, rest


def block_values(a: list, m: list) -> dict:
    """Published-bid statistics per product and the what-if for one upward block (a, m: [(price, offered, awarded)])."""
    out = {}
    for prod, bl in (("afrr", a), ("mfrr", m)):
        if not bl:
            continue
        aw = [(p, w) for p, _, w in bl if w > 0]
        vol = sum(w for _, w in aw)
        out[prod] = {"offered": round(sum(o for _, o, _ in bl), 3), "awarded": round(vol, 3),
                     "cost": round(sum(p * w for p, w in aw) * 4, 2)}
        if vol > 0:
            out[prod]["price_avg"] = round(sum(p * w for p, w in aw) / vol, 2)
            out[prod]["price_max"] = round(max(p for p, _ in aw), 2)
    if a and m:
        need_a, need_m = sum(w for _, _, w in a), sum(w for _, _, w in m)
        ca, rest_a = fill([(p, o) for p, o, _ in a], need_a)
        cm, _ = fill([(p, o) for p, o, _ in m], need_m)
        cj, _ = fill(rest_a + [(p, o) for p, o, _ in m], need_m)
        sep, joint = (ca + cm) * 4, (ca + cj) * 4
        out["est"] = {"cost_separate_est": round(sep, 2), "cost_joint_est": round(joint, 2),
                      "saving_joint_est": round(sep - joint, 2)}
    return out


def claims_for(by: dict, urls: dict, src: dict) -> list[dict]:
    def claim(key, v, unit, t, url, estimate=False):
        q = {"quality_status": "estimate" if estimate else None, "dataset": "elia_capacity_bids", "field": key,
             "endpoint": url.split("?")[0], "licence": (src.get("legal_notes") or "")[:200]}
        if estimate:
            q["assumptions"] = ASSUMPTIONS
        return {"subject": SUBJECT, "predicate": key, "object_value": f"{v:g} {unit}", "value_num": float(v),
                "unit": unit, "happened_at": t, "qualifiers": q}

    out = []
    times = sorted({t for (t, _) in by["afrr"]} | {t for (t, _) in by["mfrr"]})
    for t in times:
        for d in ("up", "down"):
            vals = block_values(by["afrr"].get((t, d), []), by["mfrr"].get((t, d), []) if d == "up" else [])
            for prod in ("afrr", "mfrr"):
                for k, v in (vals.get(prod) or {}).items():
                    out.append(claim(f"elia_be_{prod}_cap_{d}_{k}", v, NAMES[k][1], t, urls[prod]))
            for k, v in (vals.get("est") or {}).items():
                out.append(claim(f"elia_be_frr_cap_up_{k}", v, "EUR", t, urls["afrr"], estimate=True))
    return out


# ------------------------------------------------------------------ fetching
def _get(src: dict, url: str, params: dict | None = None):
    from . import web
    from urllib.parse import urlencode
    full = f"{url}?{urlencode(params)}" if params else url
    return web.get(full, allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"], timeout=90).json()


def day_url(prod: str, day: dt.date) -> tuple[str, dict]:
    """All bids of one delivery day (local day = from 23:00/22:00 UTC the evening before)."""
    lo = dt.datetime.combine(day, dt.time(), UTC) - dt.timedelta(hours=3)
    hi = lo + dt.timedelta(days=1)
    return (f"{BASE}/{DATASETS[prod]}/exports/json",
            {"where": f"deliverydate > '{lo:%Y-%m-%dT%H:%M:%SZ}' and deliverydate <= '{hi:%Y-%m-%dT%H:%M:%SZ}'"})


def fetch_day(src: dict, day: dt.date) -> tuple[dict, dict, dict]:
    recs, urls = {}, {}
    for prod in DATASETS:
        url, params = day_url(prod, day)
        recs[prod] = _get(src, url, params) or []
        urls[prod] = url
    return recs, urls, {prod: bids(prod, r) for prod, r in recs.items()}


def descriptions(src: dict) -> list:
    """Elia's own dataset descriptions (title, text, every field's label and description) as documents."""
    from . import docs
    out = []
    for prod, ds in DATASETS.items():
        m = _get(src, f"{BASE}/{ds}")
        meta = m["metas"]["default"]
        clean = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()
        fields = "\n".join(f"- {f.get('label') or f['name']}: {clean(f.get('description'))}" for f in m.get("fields", []))
        text = (f"{meta.get('title')}\n{clean(meta.get('description'))}\n\nFields:\n{fields}\n\n"
                f"Licence: {meta.get('license')}. Published by Elia on opendata.elia.be (dataset {ds}).")
        mod = meta.get("modified")
        out.append(docs.Doc(url=f"https://opendata.elia.be/explore/dataset/{ds}/information/",
                            title=f"Elia Open Data {ds}: {meta.get('title')}", publisher="Elia", kind="dataset_description",
                            published_at=dt.datetime.fromisoformat(mod.replace("Z", "+00:00")) if mod else None, text=text))
    return out


def register_series(conn, src: dict) -> None:
    with conn.transaction():
        for s in series_defs():
            desc = (f"{s['name']}. Computed from Elia's individual capacity bids (Open Data ods207 aFRR, ods206 mFRR) per "
                    f"4-hour delivery block." + (f" Estimate: {ASSUMPTIONS}." if s["estimate"] else ""))
            conn.execute("""
                INSERT INTO market_series (key, name, description, provider, dataset, predicate, unit, registry_id,
                                           status, products, topic_key, frequency)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'active', %s, 'balancing', 'four_hour')
                ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
                    provider = EXCLUDED.provider, dataset = EXCLUDED.dataset, predicate = EXCLUDED.predicate,
                    unit = EXCLUDED.unit, registry_id = EXCLUDED.registry_id, status = 'active', status_note = NULL,
                    products = EXCLUDED.products, topic_key = EXCLUDED.topic_key, frequency = EXCLUDED.frequency""",
                (s["key"], s["name"], desc, PROVIDER, "ods207+ods206", s["key"], s["unit"], src["id"],
                 ["aFRR", "mFRR"] if s["key"].startswith("elia_be_frr_") else [s["key"].split("_")[2][0] + "FRR"]))


def collect(conn, src: dict) -> tuple[int, int]:
    """The 'elia_capacity_bids' adapter for collect.py (runs only for APPROVED sources)."""
    from common import embeddings

    from . import chunking, store
    register_series(conn, src)
    new = unchanged = 0
    for doc in descriptions(src):
        h = store.sha256(doc.text)
        if store.known_hash(conn, h):
            unchanged += 1
            continue
        pieces = chunking.chunk(f"{doc.title}\n{doc.text}")
        store.save_document(conn, doc, h, pieces,
                            [embeddings.to_pgvector(v) for v in embeddings.embed_passages(pieces)], registry_id=src["id"])
        print(f"    +  {doc.title[:80]}  ({len(pieces)} chunks)")
        new += 1
    days = int(src["config"].get("days", 30))
    today = dt.datetime.now(UTC).date()
    for i in range(days, -2, -1):            # tomorrow's auction is published today
        day = today - dt.timedelta(days=i)
        recs, urls, by = fetch_day(src, day)
        if not any(recs.values()):
            continue
        claims = claims_for(by, urls, src)
        raw = store.canonical([{"product": p, **r} for p, rs in recs.items() for r in rs])
        res = store.save_fetch(conn, url=f"{urls['afrr']}#{day}", publisher=src["publisher"], raw=raw,
                               published_at=None, claims=claims, registry_id=src["id"])
        print(f"    {day}  {len(recs['afrr'])} aFRR + {len(recs['mfrr'])} mFRR bids -> {res['status']}, "
              f"{res['claims_new']} new claims")
        new, unchanged = (new, unchanged + 1) if res["status"] == "unchanged" else (new + 1, unchanged)
    return new, unchanged


# ------------------------------------------------------------------ command line
def add_parser(sub) -> None:
    p = sub.add_parser("capacity", help="Elia aFRR/mFRR capacity auctions (ods207, ods206): dry run of one day")
    p.add_argument("action", choices=["dry-run"])
    p.add_argument("source", type=int, help="registry id")
    p.add_argument("--day", help="YYYY-MM-DD delivery day (default yesterday)")
    p.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import os

    import psycopg
    from psycopg.rows import dict_row
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (a.source,)).fetchone()
    if not src or src["config"].get("adapter") != "elia_capacity_bids":
        raise SystemExit(f"source {a.source} is not an elia_capacity_bids source")
    from . import web
    if src["status"] != "approved":         # opendata.elia.be/robots.txt disallows /api/: only an APPROVED exemption
        raise SystemExit(f"source {a.source} is {src['status']}: its robots.txt exemption applies only once approved")
    web.set_robots_exempt(src["config"].get("robots_exempt_reason"))
    day = dt.date.fromisoformat(a.day) if a.day else dt.datetime.now(UTC).date() - dt.timedelta(days=1)
    recs, urls, by = fetch_day(src, day)
    claims = claims_for(by, urls, src)
    print(f"[{src['id']}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    print(f"{day}: {len(recs['afrr'])} aFRR bids, {len(recs['mfrr'])} mFRR bids -> {len(claims)} claims")
    show = ("elia_be_frr_cap_up_", "elia_be_afrr_cap_up_cost", "elia_be_mfrr_cap_up_cost", "elia_be_afrr_cap_up_price_max",
            "elia_be_mfrr_cap_up_price_max", "elia_be_afrr_cap_up_awarded", "elia_be_mfrr_cap_up_awarded")
    for c in claims:
        if c["predicate"].startswith(show):
            print(f"  {c['happened_at']:%Y-%m-%d %H:%M}Z  {c['predicate']:<40} {c['object_value']}")
    return 0
