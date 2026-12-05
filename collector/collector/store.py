"""Writes one fetch into Postgres: one `sources` row + only the claims that are new.

Idempotency in two layers:
  1. Same bytes as a fetch we already have (same sha256) -> skip everything.
  2. Bytes differ (Elia revised something) -> keep the new source, but insert a claim
     only where value or quality status differs from what we last knew.
All of it runs in one transaction: either the whole fetch lands, or none of it.
"""
from __future__ import annotations

import hashlib
import json
import os
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"])


def canonical(records: list[dict]) -> str:
    """Stable JSON text: same data -> same string -> same hash, whatever the key order."""
    return json.dumps(records, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def known_hash(conn: psycopg.Connection, content_hash: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM sources WHERE content_hash = %s", (content_hash,))
        found = cur.fetchone() is not None
    conn.rollback()
    return found


def save_document(conn: psycopg.Connection, doc, content_hash: str,
                  chunks: list[str], vectors: list[str], registry_id: int | None = None) -> dict:
    """One document -> 1 sources row + N chunks (+ 1 'published_document' claim the first time
    we see this URL). Caller checks known_hash first, so unchanged docs never get embedded."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT 1 FROM sources WHERE url = %s", (doc.url,))
        first_time = cur.fetchone() is None
        cur.execute(
            """INSERT INTO sources (url, publisher, content_hash, raw_text, title, published_at, kind, registry_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (doc.url, doc.publisher, content_hash, doc.text, doc.title, doc.published_at, doc.kind, registry_id),
        )
        source_id = cur.fetchone()[0]
        cur.executemany(
            """INSERT INTO chunks (source_id, chunk_index, text, embedding, published_at)
               VALUES (%s, %s, %s, %s::vector, %s)""",
            [(source_id, i, t, v, doc.published_at) for i, (t, v) in enumerate(zip(chunks, vectors))],
        )
        if first_time and doc.published_at:
            cur.execute(
                """INSERT INTO claims (subject, predicate, object_value, source_id,
                                       happened_at, published_at, qualifiers)
                   VALUES (%s, 'published_document', %s, %s, %s, %s, %s)""",
                (doc.publisher, doc.title, source_id, doc.published_at, doc.published_at,
                 Jsonb({"kind": doc.kind, "url": doc.url})),
            )
        return {"status": "new" if first_time else "updated", "source_id": source_id,
                "chunks": len(chunks)}


def _same(known: tuple | None, claim: dict) -> bool:
    if known is None:
        return False
    value_num, quality = known
    return (value_num == Decimal(str(claim["value_num"]))
            and quality == claim["qualifiers"].get("quality_status"))


def save_fetch(conn: psycopg.Connection, *, url: str, publisher: str, raw: str,
               published_at, claims: list[dict], registry_id: int | None = None) -> dict:
    content_hash = sha256(raw)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT id FROM sources WHERE content_hash = %s", (content_hash,))
        if cur.fetchone():
            return {"status": "unchanged", "claims_new": 0, "claims_seen": len(claims)}

        cur.execute(
            """INSERT INTO sources (url, publisher, content_hash, raw_text, kind, registry_id)
               VALUES (%s, %s, %s, %s, 'data', %s) RETURNING id""",
            (url, publisher, content_hash, raw, registry_id),
        )
        source_id = cur.fetchone()[0]

        # What do we currently believe for these exact (subject, predicate, quarter-hour)s?
        known: dict[tuple, tuple] = {}
        if claims:
            times = [c["happened_at"] for c in claims]
            cur.execute(
                """SELECT DISTINCT ON (subject, predicate, happened_at)
                          subject, predicate, happened_at, value_num,
                          qualifiers->>'quality_status'
                   FROM claims
                   WHERE subject = ANY(%s) AND happened_at BETWEEN %s AND %s
                   ORDER BY subject, predicate, happened_at, learned_at DESC, id DESC""",
                (list({c["subject"] for c in claims}), min(times), max(times)),
            )
            for subj, pred, at, val, quality in cur:
                known[(subj, pred, at)] = (val, quality)

        new = [c for c in claims
               if not _same(known.get((c["subject"], c["predicate"], c["happened_at"])), c)]
        cur.executemany(
            """INSERT INTO claims (subject, predicate, object_value, value_num, unit,
                                   source_id, happened_at, published_at, qualifiers)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(c["subject"], c["predicate"], c["object_value"], c["value_num"], c["unit"],
              source_id, c["happened_at"], published_at, Jsonb(c["qualifiers"]))
             for c in new],
        )
        return {"status": "stored", "source_id": source_id,
                "claims_new": len(new), "claims_seen": len(claims)}
