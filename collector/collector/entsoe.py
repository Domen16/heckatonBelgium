"""ENTSO-E Transparency Platform adapter: balancing energy prices, installed capacity ... per country. No model, $0.

A registry source of type 'custom' with config {"adapter": "entsoe", ...}:
  days      complete past days to (re)read, plus today (default 7)
  queries   [{"params": {documentType, processType, controlArea_Domain | in_Domain ...},
              "window": "day" (default: one request per UTC day) | "year" (one request for the current year),
              "resample": "PT15M" (optional: time-weighted mean per quarter-hour, for 4-second aFRR prices),
              "series": [{"match": {"flowDirection": "A01", "businessType": ..., "psrType": ...},
                          "key", "predicate", "name", "unit", "products", "topic_key", "frequency"}]}]
            Each TimeSeries in ENTSO-E's answer goes to the first configured series whose 'match' fits it.

The security token is read from the environment (ENTSOE_TOKEN), sent with each request and NEVER stored: the
URL kept with every value is the same query without the token, so anyone with an ENTSO-E account can repeat it.
Values are ENTSO-E's own; the only computation is the optional quarter-hour mean of finer data (aFRR prices are
published every 4 seconds), and such claims say so in their qualifiers ("method": "time-weighted mean of N ...").
Curve type A03 (a point holds until the next one) is expanded before anything else.

  python -m collector entsoe dry-run <registry id>      what one run WOULD store (works for proposed sources)
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import sys
import zipfile
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

UTC = dt.timezone.utc
API = "https://web-api.tp.entsoe.eu/api"
LICENCE = "ENTSO-E Transparency Platform terms (attribution required: 'Source: ENTSO-E Transparency Platform')"
STEP = {"PT4S": dt.timedelta(seconds=4), "PT1M": dt.timedelta(minutes=1), "PT15M": dt.timedelta(minutes=15),
        "PT30M": dt.timedelta(minutes=30), "PT60M": dt.timedelta(hours=1), "P1D": dt.timedelta(days=1)}
FIELDS = ("businessType", "flowDirection.direction", "MktPSRType/psrType", "in_Domain.mRID", "out_Domain.mRID",
          "controlArea_Domain.mRID", "area_Domain.mRID", "inBiddingZone_Domain.mRID", "outBiddingZone_Domain.mRID")
MATCH_ALIAS = {"flowDirection": "flowDirection.direction", "psrType": "MktPSRType/psrType",
               "inBiddingZone": "inBiddingZone_Domain.mRID", "outBiddingZone": "outBiddingZone_Domain.mRID"}


class NoData(Exception):
    """ENTSO-E answered 'No matching data found' (an acknowledgement document, reason 999)."""


# ------------------------------------------------------------------ fetching (fenced, token never stored)
def _token() -> str:
    t = os.environ.get("ENTSOE_TOKEN", "").strip().strip('"')
    if not t:
        raise RuntimeError("ENTSOE_TOKEN is not set (TRANSPARENCY_ENTSOE_API_KEY in .env)")
    return t


def public_url(params: dict) -> str:
    """The query as it can be cited: everything but the token."""
    return API + "?" + urlencode({k: v for k, v in params.items() if k != "securityToken"})


def fetch(src: dict, params: dict) -> list[bytes]:
    """XML documents for one query (ENTSO-E zips some answers, e.g. imbalance and reserves)."""
    import requests
    from . import web
    try:
        # ENTSO-E's API often needs more than the default 30 s for a multi-day query (timed out 3 times on 9-10 Dec)
        r = web.get(API, params=dict(params, securityToken=_token()), allowed_domains=src["allowed_domains"],
                    min_interval=src["min_interval_s"], timeout=120)
    except requests.HTTPError as e:   # never show the request URL: it holds the token
        body = e.response.text if e.response is not None else ""
        raise RuntimeError(f"ENTSO-E {e.response.status_code if e.response is not None else '?'}: "
                           f"{' '.join(re.sub(r'<[^>]+>', ' ', body).split())[-200:]}") from None
    body = r.content
    if body[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            return [z.read(n) for n in z.namelist() if n.lower().endswith(".xml")]
    if b"Acknowledgement_MarketDocument" in body[:400]:
        raise NoData(" ".join(re.sub(r"<[^>]+>", " ", body.decode("utf-8", "replace")).split())[-120:])
    return [body]


# ------------------------------------------------------------------ parsing
def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        el.tag = el.tag.split("}", 1)[-1]
    return root


def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def parse(xml: bytes) -> list[dict]:
    """[{attrs: {businessType ...}, unit, points: [(start, end, value)]}] with curve type A03 expanded."""
    root = _strip_ns(ET.fromstring(xml))
    out = []
    for ts in root.iter("TimeSeries"):
        attrs = {f: (ts.findtext(f) or "").strip() for f in FIELDS if ts.findtext(f) is not None}
        unit = ts.findtext("price_Measure_Unit.name") or ts.findtext("quantity_Measure_Unit.name") or ""
        cur = ts.findtext("currency_Unit.name")
        curve = ts.findtext("curveType") or "A01"
        pts = []
        for per in ts.iter("Period"):
            start, end = _ts(per.findtext("timeInterval/start")), _ts(per.findtext("timeInterval/end"))
            res = per.findtext("resolution")
            if res not in STEP and res != "P1Y":
                raise ValueError(f"unsupported resolution {res!r}")
            raw = {}
            for p in per.iter("Point"):
                v = p.findtext("price.amount") or p.findtext("quantity") or p.findtext("activation_Price.amount")
                if v is not None:
                    raw[int(p.findtext("position"))] = float(v)
            if not raw:
                continue
            if res == "P1Y":       # installed capacity: one value per year
                pts += [(start, end, raw[k]) for k in sorted(raw)]
                continue
            step = STEP[res]
            n = int((end - start) / step)
            if curve == "A03":     # a point holds until the next one
                last = None
                for pos in range(1, n + 1):
                    last = raw.get(pos, last)
                    if last is not None:
                        pts.append((start + (pos - 1) * step, start + pos * step, last))
            else:
                pts += [(start + (pos - 1) * step, start + pos * step, v) for pos, v in sorted(raw.items()) if pos <= n]
        unit_txt = {"MWH": "MWh", "MAW": "MW"}.get(unit, unit)
        out.append({"attrs": attrs, "unit": f"{cur}/{unit_txt}" if cur else unit_txt, "points": pts})
    return out


def resample(points: list[tuple], step: dt.timedelta) -> list[tuple]:
    """Time-weighted mean per bucket of `step` (only for finer data): [(bucket_start, mean, n_values)]."""
    acc: dict = {}
    for s, e, v in points:
        b = s - dt.timedelta(seconds=(s - s.replace(minute=0, second=0, microsecond=0)).total_seconds()
                             % step.total_seconds())
        secs = (e - s).total_seconds()
        a = acc.setdefault(b, [0.0, 0.0, 0])
        a[0] += v * secs
        a[1] += secs
        a[2] += 1
    return [(b, round(a[0] / a[1], 2), a[2]) for b, a in sorted(acc.items()) if a[1]]


def _match(attrs: dict, match: dict) -> bool:
    return all(attrs.get(MATCH_ALIAS.get(k, k)) == v for k, v in match.items())


def claims_for(src: dict, q: dict, docs: list[bytes], url: str) -> tuple[list[dict], list[dict]]:
    """(claims, extracted rows) for one query's documents."""
    claims, rows = [], []
    step = STEP.get(q.get("resample", ""))
    for doc in docs:
        for ts in parse(doc):
            spec = next((s for s in q["series"] if _match(ts["attrs"], s.get("match", {}))), None)
            if not spec:
                continue
            unit = spec.get("unit") or ts["unit"]
            if step:
                vals = [(b, v, {"method": f"time-weighted mean of {n} values published by ENTSO-E "
                                          f"({q['resample']} bucket)"}) for b, v, n in resample(ts["points"], step)]
            else:
                vals = [(s, v, {}) for s, _, v in ts["points"]]
            for t, v, extra in vals:
                rows.append({"series": spec["key"], "t": t.isoformat(), "v": v})
                claims.append({"subject": spec["name"], "predicate": spec["predicate"], "object_value": f"{v:g} {unit}",
                               "value_num": v, "unit": unit, "happened_at": t,
                               "qualifiers": {"dataset": "entsoe", "document_type": q["params"].get("documentType"),
                                              "process_type": q["params"].get("processType"), **ts["attrs"],
                                              "origin": "ENTSO-E Transparency Platform", "origin_url": url,
                                              "licence": LICENCE, **extra}})
    return claims, rows


def _windows(q: dict, days: int) -> list[tuple[dt.datetime, dt.datetime]]:
    now = dt.datetime.now(UTC)
    if q.get("window") == "year":
        y = dt.datetime(now.year, 1, 1, tzinfo=UTC)
        return [(y, y.replace(year=now.year + 1))]
    today = dt.datetime.combine(now.date(), dt.time(), UTC)
    return [(today - dt.timedelta(days=i), today - dt.timedelta(days=i - 1)) for i in reversed(range(days + 1))]


def _params(q: dict, start: dt.datetime, end: dt.datetime) -> dict:
    return dict(q["params"], periodStart=start.strftime("%Y%m%d%H%M"), periodEnd=end.strftime("%Y%m%d%H%M"))


# ------------------------------------------------------------------ the collector (APPROVED sources only)
def _register_series(conn, src: dict) -> None:
    with conn.transaction():
        for q in src["config"]["queries"]:
            for s in q["series"]:
                if not s.get("frequency"):      # e.g. yearly installed capacity: claims only, no daily statistics
                    continue
                conn.execute("""
                    INSERT INTO market_series (key, name, description, provider, dataset, predicate, unit, registry_id,
                                               status, products, topic_key, frequency)
                    VALUES (%s, %s, %s, 'entsoe', %s, %s, %s, %s, 'active', %s, %s, %s)
                    ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
                        provider = 'entsoe', dataset = EXCLUDED.dataset, predicate = EXCLUDED.predicate,
                        unit = EXCLUDED.unit, registry_id = EXCLUDED.registry_id, status = 'active',
                        status_note = NULL, products = EXCLUDED.products, topic_key = EXCLUDED.topic_key,
                        frequency = EXCLUDED.frequency""",
                    (s["key"], s["name"], s.get("description") or f"{s['name']}. Source: ENTSO-E Transparency Platform.",
                     q["params"].get("documentType"), s["predicate"], s.get("unit"), src["id"], s.get("products", []),
                     s.get("topic_key"), s["frequency"]))


def collect(conn, src: dict) -> tuple[int, int]:
    from . import store
    cfg = src["config"]
    _register_series(conn, src)
    new = unchanged = 0
    for q in cfg["queries"]:
        for start, end in _windows(q, int(cfg.get("days", 7))):
            params = _params(q, start, end)
            url = public_url(params)
            try:
                docs = fetch(src, params)
            except NoData:
                print(f"    {q['params'].get('documentType')} {start:%Y-%m-%d}: no data published")
                continue
            claims, rows = claims_for(src, q, docs, url)
            if not claims:
                continue
            res = store.save_fetch(conn, url=url, publisher=src["publisher"], raw=store.canonical(rows),
                                   published_at=None, claims=claims, registry_id=src["id"])
            print(f"    {q['params'].get('documentType')}/{q['params'].get('processType', '-')} {start:%Y-%m-%d}: "
                  f"{len(claims)} values -> {res['status']}, {res['claims_new']} new claims")
            new, unchanged = (new, unchanged + 1) if res["status"] == "unchanged" else (new + 1, unchanged)
    return new, unchanged


# ------------------------------------------------------------------ command line
def add_parser(sub) -> None:
    g = sub.add_parser("entsoe", help="ENTSO-E source: dry-run without storing")
    g.add_argument("ecmd", choices=["dry-run"])
    g.add_argument("source", type=int)
    g.set_defaults(func=main)


def main(a: argparse.Namespace) -> int:
    import psycopg
    from psycopg.rows import dict_row
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn, conn.cursor(row_factory=dict_row) as cur:
        src = cur.execute("SELECT * FROM source_registry WHERE id = %s", (a.source,)).fetchone()
    if not src or src["config"].get("adapter") != "entsoe":
        raise SystemExit(f"source {a.source} is not an entsoe source")
    print(f"[{src['id']}] {src['name']}  status={src['status']}  (DRY RUN: nothing is stored)")
    total = 0
    for q in src["config"]["queries"]:
        start, end = _windows(q, 1)[0]
        params = _params(q, start, end)
        try:
            claims, _ = claims_for(src, q, fetch(src, params), public_url(params))
        except NoData as e:
            print(f"  {q['params']}: no data ({e})")
            continue
        total += len(claims)
        for s in q["series"]:
            vals = [c["value_num"] for c in claims if c["predicate"] == s["predicate"]]
            print(f"  {start:%Y-%m-%d} {s['key']:38} {len(vals):5} values"
                  + (f"  min {min(vals):g}  max {max(vals):g} {s.get('unit') or ''}" if vals else "  (none)"))
    print(json.dumps({"would_store": {"claims_first_window": total}}))
    return 0
