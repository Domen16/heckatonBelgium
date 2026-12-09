"""Postgres access: connection pool, schema, upserts, sync state and run logging."""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Iterable

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import catalog, config

log = logging.getLogger(__name__)

pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=12, open=False, kwargs={"autocommit": False})

_known_series: set[str] = set()
_known_lock = threading.Lock()


def open_pool() -> None:
    pool.open(wait=True, timeout=120)


def init_schema() -> None:
    sql = (Path(__file__).parent / "schema.sql").read_text()
    with pool.connection() as conn:
        conn.execute("SELECT pg_advisory_lock(424242)")
        try:
            conn.execute(sql)
        finally:
            conn.execute("SELECT pg_advisory_unlock(424242)")


# ---------------------------------------------------------------- series + observations

def ensure_series(ids: Iterable[str]) -> None:
    with _known_lock:
        missing = [i for i in set(ids) if i not in _known_series]
    if not missing:
        return
    defs = []
    for sid in missing:
        d = catalog.definition(sid)
        if d is None:
            raise ValueError(f"unknown series id {sid!r}: add it to catalog.py")
        defs.append(d)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO series (id, name, unit, category, source, source_url, license, resolution, description, sort_order)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    name = EXCLUDED.name, unit = EXCLUDED.unit, category = EXCLUDED.category,
                    source = EXCLUDED.source, source_url = EXCLUDED.source_url, license = EXCLUDED.license,
                    resolution = EXCLUDED.resolution, description = EXCLUDED.description,
                    sort_order = EXCLUDED.sort_order, updated_at = now()
                """,
                [(d.id, d.name, d.unit, d.category, d.source, d.source_url, d.license, d.resolution, d.description, d.sort_order)
                 for d in defs],
            )
    with _known_lock:
        _known_series.update(d.id for d in defs)


def upsert_observations(rows: Iterable[tuple]) -> int:
    """rows: (series_id, ts, value, quality). Returns the number of rows inserted or changed."""
    rows = [r for r in rows if r[2] is not None]
    if not rows:
        return 0
    ensure_series(r[0] for r in rows)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE TEMP TABLE IF NOT EXISTS _obs_in "
                "(series_id TEXT, ts TIMESTAMPTZ, value DOUBLE PRECISION, quality TEXT) ON COMMIT DELETE ROWS"
            )
            with cur.copy("COPY _obs_in (series_id, ts, value, quality) FROM STDIN") as copy:
                for r in rows:
                    copy.write_row(r)
            cur.execute(
                """
                INSERT INTO observations (series_id, ts, value, quality, fetched_at)
                SELECT DISTINCT ON (series_id, ts) series_id, ts, value, quality, now()
                FROM _obs_in ORDER BY series_id, ts
                ON CONFLICT (series_id, ts) DO UPDATE
                    SET value = EXCLUDED.value, quality = EXCLUDED.quality, fetched_at = EXCLUDED.fetched_at
                    WHERE observations.value IS DISTINCT FROM EXCLUDED.value
                       OR observations.quality IS DISTINCT FROM EXCLUDED.quality
                """
            )
            return cur.rowcount


# ---------------------------------------------------------------- news

def upsert_news(items: list[dict]) -> int:
    if not items:
        return 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO news_items (source, guid, url, title, summary, language, scope, published_at)
                VALUES (%(source)s, %(guid)s, %(url)s, %(title)s, %(summary)s, %(language)s, %(scope)s, %(published_at)s)
                ON CONFLICT (source, guid) DO UPDATE SET
                    url = EXCLUDED.url, title = EXCLUDED.title, summary = EXCLUDED.summary,
                    published_at = COALESCE(EXCLUDED.published_at, news_items.published_at)
                WHERE news_items.title IS DISTINCT FROM EXCLUDED.title
                   OR news_items.summary IS DISTINCT FROM EXCLUDED.summary
                   OR news_items.url IS DISTINCT FROM EXCLUDED.url
                """,
                items,
            )
            return max(cur.rowcount, 0)


# ---------------------------------------------------------------- sync state

def get_state(key: str) -> dict | None:
    with pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM sync_state WHERE key = %s", (key,))
            return cur.fetchone()


def set_state(key: str, oldest: datetime | None = None, target: datetime | None = None,
              done: bool = False, info: str | None = None) -> None:
    with pool.connection() as conn:
        conn.execute(
            """
            INSERT INTO sync_state (key, oldest, target, done, info, updated_at)
            VALUES (%s, %s, %s, %s, %s, now())
            ON CONFLICT (key) DO UPDATE SET oldest = EXCLUDED.oldest, target = EXCLUDED.target,
                done = EXCLUDED.done, info = EXCLUDED.info, updated_at = now()
            """,
            (key, oldest, target, done, info),
        )


# ---------------------------------------------------------------- collector runs

def run_started(job: str) -> int:
    with pool.connection() as conn:
        return conn.execute("INSERT INTO collector_runs (job) VALUES (%s) RETURNING id", (job,)).fetchone()[0]


def run_finished(run_id: int, status: str, n_rows: int | None, message: str | None) -> None:
    with pool.connection() as conn:
        conn.execute(
            "UPDATE collector_runs SET finished_at = now(), status = %s, n_rows = %s, message = %s WHERE id = %s",
            (status, n_rows, (message or "")[:2000] or None, run_id),
        )


def prune_runs(days: int = 14) -> int:
    with pool.connection() as conn:
        cur = conn.execute("DELETE FROM collector_runs WHERE started_at < now() - make_interval(days => %s)", (days,))
        return cur.rowcount


def mark_interrupted() -> None:
    """Runs left 'running' by a previous collector process that was stopped mid-run."""
    with pool.connection() as conn:
        conn.execute("UPDATE collector_runs SET status = 'error', finished_at = now(), "
                     "message = 'interrupted (collector restarted)' WHERE status = 'running'")
