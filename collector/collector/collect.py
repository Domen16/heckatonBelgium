"""The only way data comes in: `collect <id|all>`.

For each registry row:
  1. not approved        -> refused, and the refusal is recorded in collector_runs
  2. approved            -> run the collector for its type, fenced to its allowed_domains
  3. every run is logged in collector_runs (ok / error / refused, counts)
"""
from __future__ import annotations

import datetime as dt
import time

from psycopg.rows import dict_row

from . import chunking, docs, elia, store, web


def _start_run(conn, source_id: int, status: str = "running", error: str | None = None) -> int:
    with conn.transaction():
        return conn.execute(
            """INSERT INTO collector_runs (source_id, status, error, finished_at)
               VALUES (%s, %s, %s, CASE WHEN %s <> 'running' THEN now() END) RETURNING id""",
            (source_id, status, error, status)).fetchone()[0]


def _finish_run(conn, run_id: int, status: str, new: int, unchanged: int, error: str | None = None):
    with conn.transaction():
        conn.execute("""UPDATE collector_runs SET finished_at = now(), status = %s,
                        items_new = %s, items_unchanged = %s, error = %s WHERE id = %s""",
                     (status, new, unchanged, error, run_id))


def _documents(conn, src: dict, reader=None) -> tuple[int, int]:
    from common import embeddings

    new = unchanged = 0
    for doc in (reader or docs.TYPES[src["type"]])(src):
        h = store.sha256(doc.text)
        if store.known_hash(conn, h):
            unchanged += 1
            continue
        pieces = chunking.chunk(f"{doc.title}\n{doc.text}")
        vectors = [embeddings.to_pgvector(v) for v in embeddings.embed_passages(pieces)]
        store.save_document(conn, doc, h, pieces, vectors, registry_id=src["id"])
        new += 1
        date = doc.published_at.date() if doc.published_at else "no date"
        print(f"    +  {date}  {doc.title[:70]}  ({len(pieces)} chunks)")
    return new, unchanged


def _elia_ods134(conn, src: dict) -> tuple[int, int]:
    cfg = src["config"]
    dataset = cfg.get("dataset", "ods134")
    yesterday = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    days = [yesterday - dt.timedelta(days=i) for i in reversed(range(int(cfg.get("days", 3))))]
    published_at = elia.dataset_meta(dataset, src).get("data_processed")
    new = unchanged = 0
    for day in days:
        url, records = elia.fetch_day(dataset, day, src)
        if not records:
            continue
        claims = [c for rec in records for c in elia.ods134_claims(rec)]
        res = store.save_fetch(conn, url=url, publisher=src["publisher"], raw=store.canonical(records),
                               published_at=published_at, claims=claims, registry_id=src["id"])
        print(f"    {day}  {len(records)} records -> {res['status']}, {res['claims_new']} new claims")
        if res["status"] == "unchanged":
            unchanged += 1
        else:
            new += 1
    return new, unchanged


def _dataset_table(conn, src: dict) -> tuple[int, int]:
    from . import datasets
    return datasets.collect(conn, src)


def _ted_search(conn, src: dict) -> tuple[int, int]:
    from . import ted
    return ted.collect(conn, src)


def _elia_outages(conn, src: dict) -> tuple[int, int]:
    from . import outages
    return outages.collect(conn, src)


def _grid_intel(conn, src: dict) -> tuple[int, int]:
    from . import gridintel
    return gridintel.collect(conn, src)


def _grid_intel_agents(conn, src: dict) -> tuple[int, int]:
    from . import gridintel
    return gridintel.collect_analyses(conn, src)


def _json_series(conn, src: dict) -> tuple[int, int]:
    from . import json_series
    return json_series.collect(conn, src)


def _entsoe(conn, src: dict) -> tuple[int, int]:
    from . import entsoe
    return entsoe.collect(conn, src)


def _consultations(conn, src: dict) -> tuple[int, int]:
    from . import consultations
    return consultations.collect(conn, src)


def _document_list(conn, src: dict) -> tuple[int, int]:
    return _documents(conn, src, docs.document_list)


CUSTOM = {"document_list": _document_list, "elia_ods134": _elia_ods134, "dataset_table": _dataset_table, "ted_search": _ted_search,
          "elia_outages": _elia_outages, "grid_intel": _grid_intel, "grid_intel_agents": _grid_intel_agents,
          "json_series": _json_series, "consultations": _consultations, "entsoe": _entsoe}


def collect_one(conn, src: dict) -> str:
    print(f"[{src['id']}] {src['name']}  ({src['type']}, {src['status']})")
    if src["status"] != "approved":
        _start_run(conn, src["id"], "refused", f"status is {src['status']}, not approved")
        print(f"    REFUSED: status is {src['status']}; only approved sources are collected")
        return "refused"

    run_id = _start_run(conn, src["id"])
    web.set_robots_exempt(src["config"].get("robots_exempt_reason"))
    try:
        if src["type"] in docs.TYPES:
            new, unchanged = _documents(conn, src)
        elif src["type"] == "custom" and src["config"].get("adapter") in CUSTOM:
            new, unchanged = CUSTOM[src["config"]["adapter"]](conn, src)
        else:
            raise NotImplementedError(f"no collector yet for type {src['type']!r}")
    except Exception as e:
        conn.rollback()
        _finish_run(conn, run_id, "error", 0, 0, f"{type(e).__name__}: {e}"[:500])
        print(f"    ERROR: {type(e).__name__}: {e}")
        return "error"
    finally:
        web.set_robots_exempt(None)
    _finish_run(conn, run_id, "ok", new, unchanged)
    print(f"    ok: {new} new, {unchanged} unchanged")
    return "ok"


def run(args) -> int:
    t0 = time.monotonic()
    with store.connect() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if args.target == "all":
                cur.execute("SELECT * FROM source_registry ORDER BY id")
            else:
                cur.execute("SELECT * FROM source_registry WHERE id = %s", (int(args.target),))
            sources = cur.fetchall()
        conn.rollback()
        if not sources:
            print(f"no source {args.target}")
            return 1
        results = [collect_one(conn, s) for s in sources]
    print(f"done in {time.monotonic() - t0:.0f}s: "
          + ", ".join(f"{r}={results.count(r)}" for r in ("ok", "refused", "error") if r in results))
    return 0 if "error" not in results else 1
