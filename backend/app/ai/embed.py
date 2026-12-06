"""Text embeddings (Gemini) with a database cache.

Used for: matching a profile description to graphs and news topics, ranking news for a profile, and
spotting the same story in several languages. Embeddings are cheap and fast, but they measure
"talks about the same thing", not "matters": importance still comes from the classifier labels.

Vectors are L2-normalised, so a dot product is the cosine similarity.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import deque

import numpy as np

from .. import config, db

log = logging.getLogger(__name__)
BATCH = 100          # texts per request (Gemini's batch limit)
# Each text counts as one request against the per-minute quota (free tier: 100 a minute, also a daily cap).
MAX_CHARS = 6000     # gemini-embedding-001 reads up to 2,048 tokens

_client = None
_lock = threading.Lock()


class EmbedError(RuntimeError):
    pass


def available() -> bool:
    return bool(config.GEMINI_API_KEY)


def _get_client():
    global _client
    with _lock:
        if _client is None:
            from google import genai
            from google.genai import types
            _client = genai.Client(api_key=config.GEMINI_API_KEY,
                                   http_options=types.HttpOptions(timeout=60_000, retry_options=types.HttpRetryOptions(
                                       attempts=3, initial_delay=2.0, max_delay=10.0, http_status_codes=[500, 502, 503, 504])))
        return _client


def _norm(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(a))
    return a / n if n else a


_sent: deque = deque()   # (time, number of texts) in the last minute
_pace_lock = threading.Lock()


def _pace(n: int, max_wait: float) -> None:
    """Keep under EMBED_PER_MIN texts per rolling minute; wait up to max_wait seconds for room."""
    deadline = time.monotonic() + max_wait
    while True:
        with _pace_lock:
            now = time.monotonic()
            while _sent and now - _sent[0][0] > 60:
                _sent.popleft()
            used = sum(k for _, k in _sent)
            if used + n <= config.EMBED_PER_MIN or not _sent:
                _sent.append((now, n))
                return
            wait = 60 - (now - _sent[0][0]) + 0.5
        if time.monotonic() + wait > deadline:
            raise EmbedError("embedding quota busy (background job running); try again in a minute")
        time.sleep(min(wait, 5.0))


def embed(texts: list[str], max_wait: float = 600.0) -> list[np.ndarray]:
    """Embed texts (no task type: one symmetric space for news, options and descriptions)."""
    if not available():
        raise EmbedError("no GEMINI_API_KEY: embeddings are off")
    from google.genai import types
    out: list[np.ndarray] = []
    size = max(1, min(BATCH, config.EMBED_PER_MIN))
    for i in range(0, len(texts), size):
        chunk = [(t or " ")[:MAX_CHARS] for t in texts[i:i + size]]
        _pace(len(chunk), max_wait)
        try:
            resp = _get_client().models.embed_content(
                model=config.EMBED_MODEL, contents=chunk,
                config=types.EmbedContentConfig(output_dimensionality=config.EMBED_DIM))
        except Exception as e:
            raise EmbedError(f"Gemini embeddings: {type(e).__name__}: {str(e)[:200]}") from None
        out.extend(_norm(e.values) for e in resp.embeddings)
    return out


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def load(kind: str, keys: list[str] | None = None) -> dict[str, np.ndarray]:
    with db.pool.connection() as conn:
        if keys is None:
            rows = conn.execute("SELECT key, vec FROM embeddings WHERE kind = %s AND model = %s",
                                (kind, config.EMBED_MODEL)).fetchall()
        else:
            rows = conn.execute("SELECT key, vec FROM embeddings WHERE kind = %s AND model = %s AND key = ANY(%s)",
                                (kind, config.EMBED_MODEL, keys)).fetchall()
    return {k: np.asarray(v, dtype=np.float32) for k, v in rows}


def ensure(kind: str, items: list[tuple[str, str]], max_wait: float = 600.0) -> dict[str, np.ndarray]:
    """Vectors for (key, text) pairs: cached when the text is unchanged, embedded (and stored) otherwise."""
    if not items:
        return {}
    keys = [k for k, _ in items]
    with db.pool.connection() as conn:
        have = {k: (h, np.asarray(v, dtype=np.float32)) for k, h, v in conn.execute(
            "SELECT key, text_hash, vec FROM embeddings WHERE kind = %s AND model = %s AND key = ANY(%s)",
            (kind, config.EMBED_MODEL, keys)).fetchall()}
    out, todo = {}, []
    for k, text in items:
        h = _hash(text)
        if k in have and have[k][0] == h:
            out[k] = have[k][1]
        else:
            todo.append((k, text, h))
    if todo:
        vecs = embed([t for _, t, _ in todo], max_wait)
        with db.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO embeddings (kind, key, model, text_hash, vec) VALUES (%s, %s, %s, %s, %s)
                       ON CONFLICT (kind, key, model) DO UPDATE SET text_hash = EXCLUDED.text_hash, vec = EXCLUDED.vec,
                           created_at = now()""",
                    [(kind, k, config.EMBED_MODEL, h, v.tolist()) for (k, _, h), v in zip(todo, vecs)])
        out.update({k: v for (k, _, _), v in zip(todo, vecs)})
    return out


def news_text(row: dict) -> str:
    return f"{row['title']}\n{(row.get('summary') or '').strip()}"[:MAX_CHARS]


def news_job(limit: int = 300) -> tuple[int, list[str]]:
    """Collector job: embed the options catalogue (when changed), then news items without a vector (newest first)."""
    if not available():
        return 0, []
    from psycopg.rows import dict_row
    from . import options
    try:
        ensure("option", [(options.option_key(o), o["text"]) for o in options.all_options()])
    except EmbedError as e:
        return 0, [str(e)]
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT n.id, n.title, n.summary FROM news_items n
                           WHERE NOT EXISTS (SELECT 1 FROM embeddings e WHERE e.kind = 'news' AND e.key = n.id::text
                                             AND e.model = %s)
                           ORDER BY n.published_at DESC NULLS LAST LIMIT %s""", (config.EMBED_MODEL, limit))
            rows = cur.fetchall()
    if not rows:
        return 0, []
    t0, done = time.monotonic(), 0
    step = max(1, min(BATCH, config.EMBED_PER_MIN))
    for i in range(0, len(rows), step):   # store each batch, so a restart keeps what is done
        try:
            ensure("news", [(str(r["id"]), news_text(r)) for r in rows[i:i + step]])
        except EmbedError as e:
            return done, [str(e)]
        done += len(rows[i:i + step])
    log.info("embedded %d news items in %.1fs", done, time.monotonic() - t0)
    return done, []
