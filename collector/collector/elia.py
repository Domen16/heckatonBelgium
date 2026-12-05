"""Elia Open Data client (Opendatasoft Explore API v2.1, no key needed).

Knows two things: how to fetch one UTC day of a dataset, and how to turn one
record of dataset ods134 into claims.
"""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlencode

from . import web

BASE = "https://opendata.elia.be/api/explore/v2.1/catalog/datasets"
PUBLISHER = "Elia"
TIMEOUT = 30
PAGE = 100  # API maximum per request

# Which ods134 fields become claims, and how. Everything else stays in the raw JSON.
#   field name in the API -> (predicate, unit)
ODS134_FIELDS = {
    "imbalanceprice": ("imbalance_price", "EUR/MWh"),
    "systemimbalance": ("system_imbalance", "MW"),
    "marginalincrementalprice": ("marginal_incremental_price", "EUR/MWh"),
    "marginaldecrementalprice": ("marginal_decremental_price", "EUR/MWh"),
}
ODS134_SUBJECT = "BE imbalance"


def dataset_meta(dataset: str, src: dict) -> dict:
    """Dataset metadata. `data_processed` = when Elia last refreshed the data."""
    r = web.get(f"{BASE}/{dataset}", allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"])
    return r.json()["metas"]["default"]


def fetch_day(dataset: str, day: dt.date, src: dict) -> tuple[str, list[dict]]:
    """All records whose `datetime` falls in one UTC day, oldest first.

    Returns (url, records). The url (first page) is what we store as the source.
    """
    start = dt.datetime.combine(day, dt.time(), dt.timezone.utc)
    end = start + dt.timedelta(days=1)
    params = {
        "where": f"datetime >= '{start.isoformat()}' AND datetime < '{end.isoformat()}'",
        "order_by": "datetime",
        "limit": PAGE,
    }
    url = f"{BASE}/{dataset}/records?{urlencode(params)}"
    records: list[dict] = []
    offset = 0
    while True:
        r = web.get(f"{BASE}/{dataset}/records", params={**params, "offset": offset},
                    allowed_domains=src["allowed_domains"], min_interval=src["min_interval_s"])
        page = r.json()["results"]
        records.extend(page)
        if len(page) < PAGE:
            return url, records
        offset += PAGE


def ods134_claims(record: dict) -> list[dict]:
    """One quarter-hour record -> up to 4 claims (null values are skipped)."""
    happened_at = dt.datetime.fromisoformat(record["datetime"])
    qualifiers = {
        "quality_status": record.get("qualitystatus"),
        "resolution": record.get("resolutioncode"),
        "dataset": "ods134",
    }
    out = []
    for field, (predicate, unit) in ODS134_FIELDS.items():
        value = record.get(field)
        if value is None:
            continue
        out.append({
            "subject": ODS134_SUBJECT,
            "predicate": predicate,
            "object_value": f"{value} {unit}",
            "value_num": value,
            "unit": unit,
            "happened_at": happened_at,
            "qualifiers": qualifiers,
        })
    return out
