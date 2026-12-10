"""The only way data comes in: `collect <target>`.

  collect due                      approved sources whose schedule is due (hourly / daily / weekly; never manual)
  collect market|regulation|companies|news    the due sources of one group (collect_group, migration 55)
  collect all                      every source, due or not (non-approved ones are refused and logged, as before)
  collect 5 12 74                  these sources, due or not
  options: --force (ignore the schedule for due / a group), --full (re-read pages already stored),
           --workers N (parallel sites, default 6; 1 = one after another)

For each registry row:
  1. not approved        -> refused, and the refusal is recorded in collector_runs
  2. config invalid      -> refused with the reasons (validate.py), before any fetch
  3. approved            -> run the collector for its type, fenced to its allowed_domains
  4. every run is logged in collector_runs (ok / error / refused, counts)

Parallel: sources are grouped by website (first allowed domain); different websites run at the same time, the sources
of one website one after another. web.py also keeps one request at a time per host, spaced by min_interval_s, so a
site sees exactly the traffic it saw before. Each worker has its own database connection, and each source's printed
lines are kept together (printed when that source is done).
"""
from __future__ import annotations

import datetime as dt
import io
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from psycopg.rows import dict_row

from . import chunking, docs, elia, store, validate, web

GROUPS = validate.GROUPS
DUE_AFTER = {"hourly": dt.timedelta(minutes=55), "daily": dt.timedelta(hours=20), "weekly": dt.timedelta(days=6, hours=12)}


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
    if not src.get("_full"):                    # pages this source already stored are not downloaded again
        rows = conn.execute("SELECT url FROM sources WHERE registry_id = %s", (src["id"],)).fetchall()
        conn.rollback()
        src["_known_urls"] = {r[0] for r in rows}
    src["_stats"] = {"known": 0}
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
    known = src["_stats"]["known"]
    if known:
        print(f"    {known} already stored, not downloaded again (--full re-reads them)")
    return new, unchanged + known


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


def _capacity_bids(conn, src: dict) -> tuple[int, int]:
    from . import capacity
    return capacity.collect(conn, src)


def _consultations(conn, src: dict) -> tuple[int, int]:
    from . import consultations
    return consultations.collect(conn, src)


def _document_list(conn, src: dict) -> tuple[int, int]:
    return _documents(conn, src, docs.document_list)


CUSTOM = {"document_list": _document_list, "elia_ods134": _elia_ods134, "dataset_table": _dataset_table, "ted_search": _ted_search,
          "elia_outages": _elia_outages, "grid_intel": _grid_intel, "grid_intel_agents": _grid_intel_agents,
          "json_series": _json_series, "consultations": _consultations, "entsoe": _entsoe,
          "elia_capacity_bids": _capacity_bids}


def collect_one(conn, src: dict) -> str:
    print(f"[{src['id']}] {src['name']}  ({src['type']}, {src['status']})")
    if src["status"] != "approved":
        _start_run(conn, src["id"], "refused", f"status is {src['status']}, not approved")
        print(f"    REFUSED: status is {src['status']}; only approved sources are collected")
        return "refused"
    bad = validate.problems(src)
    if bad:
        _start_run(conn, src["id"], "refused", ("config invalid: " + "; ".join(bad))[:500])
        print("    REFUSED: config invalid (python -m collector validate " + str(src["id"]) + ")")
        for line in bad:
            print(f"      - {line}")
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


class _ThreadOut(io.TextIOBase):
    """sys.stdout while workers run: a worker's lines go to its own buffer, everything else straight through."""

    def __init__(self, real):
        self.real, self.local, self.lock = real, threading.local(), threading.Lock()

    def write(self, text):
        buf = getattr(self.local, "buf", None)
        if buf is not None:
            return buf.write(text)
        with self.lock:
            return self.real.write(text)

    def flush(self):
        self.real.flush()

    def emit(self, text: str):
        with self.lock:
            self.real.write(text)
            self.real.flush()


def _due(conn, sources: list[dict]) -> list[dict]:
    """Sources whose schedule says they should run now: no successful run within the schedule's interval."""
    last = dict(conn.execute("""SELECT source_id, max(started_at) FROM collector_runs
                                WHERE status = 'ok' AND source_id = ANY(%s) GROUP BY source_id""",
                             ([s["id"] for s in sources],)).fetchall())
    conn.rollback()
    now = dt.datetime.now(dt.timezone.utc)
    return [s for s in sources if s["schedule"] in DUE_AFTER
            and (last.get(s["id"]) is None or now - last[s["id"]] >= DUE_AFTER[s["schedule"]])]


def _select(conn, args) -> list[dict]:
    targets = [t.lower() for t in args.target]
    with conn.cursor(row_factory=dict_row) as cur:
        if targets == ["all"]:
            cur.execute("SELECT * FROM source_registry ORDER BY id")
            rows = cur.fetchall()
        elif all(t.isdigit() for t in targets):
            cur.execute("SELECT * FROM source_registry WHERE id = ANY(%s) ORDER BY id", ([int(t) for t in targets],))
            rows = cur.fetchall()
        elif len(targets) == 1 and (targets[0] == "due" or targets[0] in GROUPS):
            grp = None if targets[0] == "due" else targets[0]
            cur.execute("""SELECT * FROM source_registry WHERE status = 'approved'
                           AND (%(g)s::text IS NULL OR collect_group = %(g)s) ORDER BY id""", {"g": grp})
            rows = cur.fetchall()
        else:
            raise SystemExit(f"unknown target {' '.join(args.target)!r}: use due, all, "
                             f"{', '.join(GROUPS)} or registry ids")
    conn.rollback()
    if len(targets) == 1 and (targets[0] == "due" or targets[0] in GROUPS) and not args.force:
        rows = _due(conn, rows)
    return rows


def _site(src: dict) -> str:
    return (src.get("allowed_domains") or [src["start_url"]])[0]


def run(args) -> int:
    t0 = time.monotonic()
    args.target = args.target if isinstance(args.target, list) else [args.target]
    for k, v in (("force", False), ("full", False), ("workers", 6)):
        if not hasattr(args, k):
            setattr(args, k, v)
    with store.connect() as conn:
        sources = _select(conn, args)
    if not sources:
        by_id = all(t.isdigit() for t in args.target)
        hint = "" if by_id or args.force or args.target == ["all"] else " (none is due; --force collects them anyway)"
        print(f"nothing to collect for {' '.join(args.target)}{hint}")
        return 1 if by_id else 0
    for s in sources:
        s["_full"] = args.full
    workers = min(max(1, int(args.workers or 1)), len({_site(s) for s in sources}))
    print(f"collecting {len(sources)} source(s) from {len({_site(s) for s in sources})} site(s), "
          f"{workers} at a time{' (full re-read)' if args.full else ''}")
    if workers == 1:
        with store.connect() as conn:
            results = [collect_one(conn, s) for s in sources]
    else:
        results = _parallel(sources, workers)
    print(f"done in {time.monotonic() - t0:.0f}s: "
          + ", ".join(f"{r}={results.count(r)}" for r in ("ok", "refused", "error") if r in results))
    return 0 if "error" not in results else 1


def _parallel(sources: list[dict], workers: int) -> list[str]:
    by_site: dict[str, list[dict]] = {}
    for s in sources:
        by_site.setdefault(_site(s), []).append(s)
    out = _ThreadOut(sys.stdout)
    real, sys.stdout = sys.stdout, out

    def one_site(batch: list[dict]) -> list[str]:
        res = []
        with store.connect() as conn:
            for s in batch:
                out.local.buf = io.StringIO()
                t = time.monotonic()
                try:
                    r = collect_one(conn, s)
                except Exception as e:          # a crash outside collect_one's own handling: keep the other sites going
                    conn.rollback()
                    print(f"    ERROR (worker): {type(e).__name__}: {e}")
                    r = "error"
                text, out.local.buf = out.local.buf.getvalue(), None
                out.emit(text.rstrip("\n") + f"   [{time.monotonic() - t:.0f}s]\n")
                res.append(r)
        return res

    try:
        batches = sorted(by_site.values(), key=len, reverse=True)   # sites with most sources first
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return [r for rs in pool.map(one_site, batches) for r in rs]
    finally:
        sys.stdout = real
