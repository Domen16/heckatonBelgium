"""Client for the local classifier: any OpenAI-compatible server on this machine.

Works with Ollama (untrained baseline, e.g. llama3.1) and with mlx_lm.server serving the
fine-tuned LoRA adapter. Same prompt and label set as the teacher, see taxonomy.py.
"""
from __future__ import annotations

import logging
import time

import httpx
from psycopg.rows import dict_row

from .. import config, db
from . import taxonomy

log = logging.getLogger(__name__)


def enabled() -> bool:
    return bool(config.CLASSIFIER_URL)


def status() -> dict:
    out = {"enabled": enabled(), "url": config.CLASSIFIER_URL or None, "model": config.CLASSIFIER_MODEL if enabled() else None,
           "reachable": None}
    if enabled():
        try:
            r = httpx.get(f"{config.CLASSIFIER_URL}/models", timeout=3)
            out["reachable"] = r.status_code == 200
        except httpx.HTTPError:
            out["reachable"] = False
    return out


def classify(item: dict, *, url: str | None = None, model: str | None = None, timeout: float = 120) -> tuple[dict, int]:
    """Label one news item. Returns (label, latency in ms). Raises on transport or parse errors."""
    body = {
        "model": model or config.CLASSIFIER_MODEL,
        "messages": [{"role": "system", "content": taxonomy.SYSTEM_PROMPT},
                     {"role": "user", "content": taxonomy.item_text(item)}],
        "temperature": 0,
        "max_tokens": 400,
        "stream": False,
    }
    fmt = config.CLASSIFIER_RESPONSE_FORMAT
    if fmt == "json_schema":
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "label", "schema": taxonomy.SCHEMA, "strict": True}}
    elif fmt == "json_object":
        body["response_format"] = {"type": "json_object"}
    t0 = time.monotonic()
    r = httpx.post(f"{url or config.CLASSIFIER_URL}/chat/completions", json=body, timeout=timeout)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"] or ""
    return taxonomy.normalise(taxonomy.parse_json(text)), int((time.monotonic() - t0) * 1000)


def store(news_id: int, labeler: str, model: str | None, label: dict, reason: str | None = None,
          latency_ms: int | None = None) -> None:
    with db.pool.connection() as conn:
        conn.execute(
            """INSERT INTO news_labels (news_id, labeler, model, importance, products, item_type, markets, companies, stance,
                                        reason, latency_ms, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
               ON CONFLICT (news_id, labeler) DO UPDATE SET model = EXCLUDED.model, importance = EXCLUDED.importance,
                   products = EXCLUDED.products, item_type = EXCLUDED.item_type, markets = EXCLUDED.markets,
                   companies = EXCLUDED.companies, stance = EXCLUDED.stance, reason = EXCLUDED.reason,
                   latency_ms = EXCLUDED.latency_ms, created_at = now()""",
            (news_id, labeler, model, label["importance"], label["products"], label["item_type"], label["markets"],
             label["companies"], label["stance"], reason, latency_ms))


def run(limit: int | None = None) -> tuple[int, list[str]]:
    """Collector job: label the newest items the current local model has not labelled yet."""
    if not enabled():
        return 0, []
    with db.pool.connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("""SELECT n.id, n.source, n.title, n.summary, n.language, n.published_at
                           FROM news_items n LEFT JOIN news_labels l ON l.news_id = n.id AND l.labeler = 'local'
                           WHERE n.scope <> 'general' AND (l.news_id IS NULL OR l.model IS DISTINCT FROM %s)
                           ORDER BY (l.news_id IS NULL) DESC, n.published_at DESC NULLS LAST LIMIT %s""",
                        (config.CLASSIFIER_MODEL, limit or config.CLASSIFIER_BATCH))
            items = cur.fetchall()
    done, errors = 0, []
    for it in items:
        try:
            label, ms = classify(it)
        except (httpx.HTTPError, ValueError, KeyError) as e:
            errors.append(f"news {it['id']}: {type(e).__name__}: {str(e)[:160]}")
            if isinstance(e, httpx.ConnectError):
                break  # server down: stop this run
            continue
        store(it["id"], "local", config.CLASSIFIER_MODEL, label, latency_ms=ms)
        done += 1
    return done, errors[:5]
