"""Tools the model may call. Each one is a fixed, parameterised SQL query:
the model chooses WHICH tool and the arguments, never writes SQL itself.

Every row carries claim_id and/or source_id so the answer can be traced.
Only approved data: every query reads the approved_* views (migration 08), and the agent's
database login (market_agent) cannot read anything else.
Revisions: we always use the latest-learned claim per quarter-hour.
All times are UTC.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal

MAX_ROWS = 20
ELIA_PREDICATES = ["imbalance_price", "system_imbalance",
                   "marginal_incremental_price", "marginal_decremental_price"]


def _market_catalogue() -> dict[str, str]:
    """Active intraday market series, predicate -> "name (unit)", read once when the module loads (restart the api
    after a new series goes live). gi_* series come from Grid Intel. Falls back to the 4 Elia metrics."""
    try:
        import os

        import psycopg
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as conn:
            rows = conn.execute("""SELECT predicate, name, unit FROM market_series
                                   WHERE status = 'active' AND frequency <> 'month' AND predicate IS NOT NULL
                                   ORDER BY provider = 'gridintel', key""").fetchall()
        return {p: f"{n} ({u})" for p, n, u in rows}
    except Exception:
        return {}


CATALOGUE = _market_catalogue()
PREDICATES = list(dict.fromkeys(ELIA_PREDICATES + list(CATALOGUE)))
PREDICATE_HELP = "metric id, exactly as listed under METRICS in your instructions"
METRICS_TEXT = ("METRICS (use these exact ids as predicate / series):\n"
                "  imbalance_price, system_imbalance, marginal_incremental_price, marginal_decremental_price = Belgian "
                "imbalance data from Elia (quarter-hour)\n"
                "  gi_* = from Grid Intel; the day-ahead price is gi_be_price_da (BE), gi_nl_price_da, gi_fr_price_da, "
                "gi_de_lu_price_da. Neighbours' generation and unavailable capacity are hourly, FCR in 4-hour blocks:\n"
                + "\n".join(f"  {p} = {d}" for p, d in CATALOGUE.items() if p.startswith("gi_")))

# Latest-known version of each (subject, predicate, quarter-hour).
LATEST = """
  SELECT DISTINCT ON (subject, predicate, happened_at) *
  FROM approved_claims
  WHERE predicate = %(predicate)s
    AND happened_at >= %(start)s::date AND happened_at < %(end)s::date + 1
  ORDER BY subject, predicate, happened_at, learned_at DESC, id DESC
"""


def _date_args(a: dict) -> dict:
    start = a["start_date"]
    end = a.get("end_date") or start
    return {"predicate": a["predicate"], "start": start, "end": end}


def latest_values(cur, a: dict):
    as_of = a.get("as_of") or dt.datetime.now(dt.timezone.utc).isoformat()
    preds = [p for p in (a.get("predicates") or []) if p in PREDICATES] or ELIA_PREDICATES
    cur.execute("""SELECT id AS claim_id, source_id, subject, predicate, value_num AS value, unit,
                          happened_at, published_at, learned_at,
                          qualifiers->>'quality_status' AS quality
                   FROM claims_as_of_approved(%s) WHERE predicate = ANY(%s) ORDER BY predicate""", (as_of, preds))
    return cur


def daily_stats(cur, a: dict):
    cur.execute(f"""
      WITH c AS ({LATEST})
      SELECT (happened_at AT TIME ZONE 'UTC')::date AS day_utc, count(*) AS quarter_hours,
             round(avg(value_num), 2) AS avg, min(unit) AS unit,
             min(value_num) AS min, (array_agg(id ORDER BY value_num ASC, happened_at))[1] AS min_claim_id,
             (array_agg(happened_at ORDER BY value_num ASC, happened_at))[1] AS min_at,
             max(value_num) AS max, (array_agg(id ORDER BY value_num DESC, happened_at))[1] AS max_claim_id,
             (array_agg(happened_at ORDER BY value_num DESC, happened_at))[1] AS max_at,
             array_agg(DISTINCT source_id) AS source_ids
      FROM c GROUP BY 1 ORDER BY 1 LIMIT {MAX_ROWS}""", _date_args(a))
    return cur


def top_values(cur, a: dict):
    if a.get("order") not in ("highest", "lowest"):
        # No silent default: a missing order once made the model call the 5th-HIGHEST value the lowest.
        raise ValueError("say order='highest' or order='lowest'")
    order = "ASC" if a["order"] == "lowest" else "DESC"
    limit = max(1, min(int(a.get("limit", 5)), MAX_ROWS))
    cur.execute(f"""
      WITH c AS ({LATEST})
      SELECT row_number() OVER (ORDER BY value_num {order}, happened_at) || ' of the {a["order"]}' AS rank,
             id AS claim_id, source_id, predicate, value_num AS value, unit, happened_at,
             qualifiers->>'quality_status' AS quality
      FROM c ORDER BY value_num {order}, happened_at LIMIT {limit}""", _date_args(a))
    return cur


def get_sources(cur, a: dict):
    ids = [int(i) for i in a.get("source_ids", [])][:MAX_ROWS]
    cur.execute("""SELECT id AS source_id, publisher, url, fetched_at
                   FROM approved_sources WHERE id = ANY(%s) ORDER BY id""", (ids,))
    return cur


DOC_LIMIT = 5
DOC_CHARS = 700
STOPWORDS = set("""the and for with what which why how was were are has have had did does about from this that
these those into over under than then there their recent recently latest new any all its been being will would
could should can may also creg acer elia les des une pour dans het een van voor met""".split())


def search_documents(cur, a: dict):
    """Hybrid search over document chunks.

    Two rankings, merged with Reciprocal Rank Fusion (score = sum of 1/(60 + rank)):
      - meaning:  cosine distance between the question's embedding and each chunk's (HNSW index)
      - keywords: Postgres full-text match on the words of the question (GIN index)
    Meaning search finds paraphrases ("balancing reserves" ~ "aFRR capacity"); keyword search
    finds exact names and codes ("Z3300", "MOG II") that embeddings blur.
    """
    import re

    from common import embeddings

    query = a["query"]
    qvec = embeddings.to_pgvector(embeddings.embed_query(query))
    # Keyword half: drop filler words and publisher names, which match almost every chunk.
    words = [w for w in re.findall(r"\w{3,}", query.lower()) if w not in STOPWORDS][:12]
    # Other names of things named in the question, from the resolver's alias list:
    # "BSP" also searches "balancing service provider", "CREG" also its French and Dutch names.
    from common.names import names_in, norm
    for _name, others in names_in(cur, query):
        for o in others:
            parts = [w for w in norm(o).split() if w not in STOPWORDS]
            if parts and len(words) < 24:
                words.append(" <-> ".join(parts) if len(parts) > 1 else parts[0])
    words = list(dict.fromkeys(words))
    tsq = " | ".join(f"({w})" for w in words) or "nothing"
    limit = max(1, min(int(a.get("limit", DOC_LIMIT)), DOC_LIMIT))
    cur.execute(f"""
      WITH v AS (
        SELECT c.id, row_number() OVER (ORDER BY c.embedding <=> %(q)s::vector) AS r,
               1 - (c.embedding <=> %(q)s::vector) AS similarity
        FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
        WHERE c.embedding IS NOT NULL
          AND (%(publisher)s::text IS NULL OR s.publisher = %(publisher)s)
          AND (%(since)s::date IS NULL OR s.published_at >= %(since)s::date)
        ORDER BY c.embedding <=> %(q)s::vector LIMIT 30),
      k AS (
        SELECT c.id, row_number() OVER (ORDER BY ts_rank(c.tsv, to_tsquery('simple', %(tsq)s)) DESC) AS r
        FROM approved_chunks c JOIN approved_sources s ON s.id = c.source_id
        WHERE c.tsv @@ to_tsquery('simple', %(tsq)s)
          AND (%(publisher)s::text IS NULL OR s.publisher = %(publisher)s)
          AND (%(since)s::date IS NULL OR s.published_at >= %(since)s::date)
        LIMIT 30),
      fused AS (
        SELECT id, sum(1.0 / (60 + r)) AS score FROM (SELECT id, r FROM v UNION ALL SELECT id, r FROM k) x
        GROUP BY id ORDER BY score DESC LIMIT {limit})
      SELECT c.id AS chunk_id, s.id AS source_id, s.publisher, s.title, s.kind,
             s.published_at::date AS published, c.learned_at::date AS learned, s.url,
             round(v.similarity::numeric, 3) AS similarity, left(c.text, {DOC_CHARS}) AS text
      FROM fused f JOIN approved_chunks c ON c.id = f.id JOIN approved_sources s ON s.id = c.source_id
      LEFT JOIN v ON v.id = f.id
      ORDER BY f.score DESC""",
      {"q": qvec, "tsq": tsq, "publisher": a.get("publisher"), "since": a.get("since")})
    return cur


def value_at(cur, a: dict):
    """The latest-known value for the quarter-hour that contains `at` (UTC)."""
    cur.execute("""
      SELECT DISTINCT ON (subject) id AS claim_id, source_id, subject, predicate, value_num AS value, unit,
             happened_at, published_at, qualifiers->>'quality_status' AS quality
      FROM approved_claims
      WHERE predicate = %(p)s
        AND happened_at = to_timestamp(floor(extract(epoch FROM %(at)s::timestamptz) / 900) * 900)
      ORDER BY subject, learned_at DESC, id DESC""", {"p": a["predicate"], "at": a["at"]})
    return cur


GRAPH_PREDICATES = ["publishes", "decides_on", "approves", "consults_on", "fines", "applies_to", "concerns",
                    "about_product", "mentions"]


def graph_lookup(cur, a: dict):
    """Verified facts from the knowledge graph about one thing (an organisation, product, regulation...).

    Only lines the verifier marked supported, from approved sources, with names merged by the resolver
    (graph_lines). Each row is one fact with the exact quote it was read from and the document part
    to cite, so the normal citation and verifier checks apply to anything said from it.
    depth 2 also returns the facts of the things directly connected to it.
    """
    from common.names import norm
    name = norm(a["entity"])
    cur.execute("""
        SELECT DISTINCT canonical_entity(entity_id) FROM entity_aliases WHERE alias_norm = %(n)s
        UNION
        SELECT canonical_entity(entity_id) FROM entity_aliases
        WHERE NOT EXISTS (SELECT 1 FROM entity_aliases WHERE alias_norm = %(n)s)
          AND length(%(n)s) >= 4 AND alias_norm LIKE '%%' || %(n)s || '%%'
        LIMIT 5""", {"n": name})
    ids = [r[0] for r in cur.fetchall()]
    # a fact type given ("who fines, about REMIT?") looks one step further: the fine line is E-Control -> BSP,
    # REMIT is a neighbour of it, not one of its ends. The type filter keeps that small.
    depth = 2 if a.get("predicate") or int(a.get("depth", 1) or 1) >= 2 else 1
    cur.execute(f"""
      WITH start AS (SELECT unnest(%(ids)s::bigint[]) AS id),
      near AS (
        SELECT id FROM start
        UNION
        SELECT CASE WHEN g.subject_cid = s.id THEN g.object_cid ELSE g.subject_cid END
        FROM graph_lines g JOIN start s ON s.id IN (g.subject_cid, g.object_cid)
        WHERE %(depth)s = 2 AND g.predicate <> 'mentions')
      SELECT g.chunk_id, g.source_id, se.name AS subject, g.predicate, oe.name AS object, g.detail, g.quote,
             src.publisher, src.title, coalesce(g.published_at, src.published_at)::date AS published,
             g.learned_at::date AS learned, src.url
      FROM graph_lines g
      JOIN entities se ON se.id = g.subject_cid JOIN entities oe ON oe.id = g.object_cid
      JOIN approved_sources src ON src.id = g.source_id
      WHERE g.chunk_id IS NOT NULL AND g.verdict IN ('supported', 'by_code')
        AND (g.subject_cid IN (SELECT id FROM near) OR g.object_cid IN (SELECT id FROM near))
        AND (%(p)s::text IS NULL OR g.predicate = %(p)s)
      ORDER BY (g.subject_cid = ANY(%(ids)s) OR g.object_cid = ANY(%(ids)s)) DESC,
               g.predicate = 'mentions', published DESC NULLS LAST, g.id
      LIMIT {MAX_ROWS}""", {"ids": ids, "depth": depth, "p": a.get("predicate")})
    return cur


def topic_timeline(cur, a: dict):
    """Verified dated events (decisions, consultations, deadlines, dates of effect) for one topic, oldest first."""
    cur.execute("""
      WITH k AS (SELECT key FROM topics WHERE lower(key) = lower(%(t)s) OR lower(name) = lower(%(t)s)
                 OR %(t)s ILIKE ANY (keywords) LIMIT 1)
      SELECT e.event_date, e.event_type, e.topic, e.title, e.quote, e.chunk_id, e.source_id, e.publisher,
             e.document AS title_of_document, e.url, e.published_at
      FROM approved_topic_events e
      WHERE (e.topic_key IN (SELECT key FROM k) OR e.topic_key IN (SELECT t.key FROM topics t, k WHERE t.parent = k.key)
             OR %(t)s = 'all')
        AND (%(f)s::date IS NULL OR e.event_date >= %(f)s::date) AND (%(to)s::date IS NULL OR e.event_date <= %(to)s::date)
      ORDER BY e.event_date LIMIT 15""",
                {"t": a.get("topic") or "all", "f": a.get("from_date"), "to": a.get("to_date")})
    return cur


def company_positions(cur, a: dict):
    """Verified positions, statements, proposals and consultation answers of one company (newest first)."""
    cur.execute("""
      WITH c AS (SELECT c.id FROM companies c WHERE lower(c.name) = lower(%(c)s)
                 UNION SELECT canonical_entity(x.entity_id) FROM entity_aliases x WHERE lower(x.alias) = lower(%(c)s)
                 UNION SELECT c.id FROM companies c WHERE c.name ILIKE %(like)s LIMIT 1)
      SELECT p.company, p.kind, p.topic_name AS topic, p.stance, p.statement, p.quote, p.chunk_id, p.source_id,
             p.publisher, p.title, p.url, p.published_at, p.own_source
      FROM approved_company_positions p
      WHERE p.company_id IN (SELECT id FROM c)
        AND (%(t)s::text IS NULL OR p.topic_key = lower(%(t)s) OR p.topic_name ILIKE %(tl)s OR p.topic ILIKE %(tl)s)
      ORDER BY p.published_at DESC NULLS LAST LIMIT 15""",
                {"c": a.get("company", ""), "like": f"%{a.get('company', '')}%", "t": a.get("topic"),
                 "tl": f"%{a.get('topic') or ''}%"})
    return cur


def market_stats(cur, a: dict):
    """Daily statistics with percentiles for a tracked series, plus the Markets agent's flags for each day."""
    cur.execute("""
      SELECT s.series, s.day AS day_utc, s.unit, s.points, s.min, s.min_at, s.min_claim_id, s.max, s.max_at,
             s.max_claim_id, s.mean, s.stddev, s.p05, s.p25, s.p50, s.p75, s.p95, s.source_ids,
             (SELECT coalesce(jsonb_agg(jsonb_build_object('flag', f.flag, 'severity', f.severity, 'reason', f.reason,
                                                           'context', f.context)), '[]')
              FROM current_market_flags f WHERE f.series = s.series AND f.day = s.day) AS flags
      FROM market_daily_stats s
      WHERE s.series = %(s)s AND s.day >= %(f)s::date AND s.day <= coalesce(%(t)s::date, %(f)s::date)
      ORDER BY s.day LIMIT 31""", {"s": a.get("series", "imbalance_price"), "f": a.get("start_date"),
                                   "t": a.get("end_date")})
    return cur


def outages_active(cur, a: dict):
    """Outages (latest version of each message) active at some moment of a UTC day, or at one time, in a zone."""
    day = a.get("date")
    cur.execute("""
      SELECT id AS outage_id, asset_name, asset_type, asset_detail, fuel, bidding_zone, border, installed_mw,
             unavailable_mw, starts_at, ends_at, planned, reason, version, publisher, url, published_at, source_id
      FROM current_outages
      WHERE state <> 'cancelled' AND bidding_zone = upper(coalesce(%(z)s, 'BE'))
        AND (%(u)s::boolean IS NOT TRUE OR NOT planned)
        AND (%(n)s::text IS NULL OR asset_name ILIKE '%%' || %(n)s || '%%')
        AND (starts_at <= %(at)s::timestamptz                     -- an outage starting at that very moment counts
             OR %(at)s::timestamptz IS NULL AND starts_at < coalesce(%(d)s::date + 1, now()))
        AND (ends_at IS NULL OR ends_at > coalesce(%(at)s::timestamptz, %(d)s::date::timestamptz, now()))
      ORDER BY planned, unavailable_mw DESC NULLS LAST LIMIT 20""",
                {"z": a.get("zone"), "u": a.get("unplanned_only"), "at": a.get("at"), "d": day,
                 "n": (a.get("asset") or "").strip() or None})
    return cur


def outages_upcoming(cur, a: dict):
    """Outages (latest version of each message) that START in the next N days in a zone, largest first."""
    cur.execute("""
      SELECT id AS outage_id, asset_name, asset_type, asset_detail, fuel, bidding_zone, border, installed_mw,
             unavailable_mw, starts_at, ends_at, planned, reason, version, publisher, url, published_at, source_id
      FROM current_outages
      WHERE state <> 'cancelled' AND bidding_zone = upper(coalesce(%(z)s, 'BE'))
        AND starts_at > now() AND starts_at < now() + make_interval(days => %(n)s)
      ORDER BY unavailable_mw DESC NULLS LAST, starts_at LIMIT 20""",
                {"z": a.get("zone"), "n": max(1, min(int(a.get("days") or 14), 60))})
    return cur


def news_stories(cur, a: dict):
    """The week's top news stories for Elia with their verified one-line brief (stories without one are left out)."""
    cur.execute("""
      SELECT n.rank, n.score, n.reasons, n.publishers, n.headline, n.what, n.quote, n.chunk_id, n.lead_source_id,
             n.lead_publisher, n.lead_title, n.lead_url, n.lead_published, n.topics, n.regions
      FROM approved_news n
      WHERE n.brief_id IS NOT NULL AND n.chunk_id IS NOT NULL
        AND (%(t)s::text IS NULL OR %(t)s = ANY(n.topics)) AND (%(r)s::text IS NULL OR %(r)s = ANY(n.regions))
      ORDER BY n.rank LIMIT %(n)s""", {"t": a.get("topic"), "r": a.get("region"),
                                       "n": max(1, min(int(a.get("limit") or 10), 20))})
    return cur


def gridintel_analyses(cur, a: dict):
    """Grid Intel's specialist agents' conclusions (latest per subject): why a market series changed unusually, or
    whether a news item shows in the data. Model-written, every number checked against their evidence."""
    cur.execute("""
      SELECT * FROM (
      SELECT DISTINCT ON (c.subject) c.id AS claim_id, c.source_id, c.qualifiers->>'kind' AS kind,
             c.happened_at::date AS day, c.qualifiers->>'series_name' AS series, c.qualifiers->>'gridintel_series' AS series_id,
             c.qualifiers->>'detector' AS detector, c.value_num AS every_days, (c.qualifiers->>'beyond')::boolean AS beyond,
             c.qualifiers->>'day_from' AS day_from, c.qualifiers->>'day_to' AS day_to,
             c.qualifiers->>'news_title' AS news_title, c.qualifiers->>'impact' AS impact,
             c.qualifiers->>'impact_detail' AS impact_detail,
             c.object_value AS headline, c.qualifiers->>'what_happened' AS what_happened, c.qualifiers->'causes' AS causes,
             c.qualifiers->>'not_explained' AS not_explained, c.qualifiers->'watch_next' AS watch_next,
             c.qualifiers->>'confidence' AS confidence, c.qualifiers->'agents' AS agents, c.qualifiers->>'model' AS model,
             c.qualifiers->>'link' AS link, c.learned_at
      FROM approved_claims c
      WHERE c.predicate = 'gridintel_analysis'
        AND (%(k)s::text IS NULL OR c.qualifiers->>'kind' = %(k)s)
        AND (%(s)s::text IS NULL OR c.qualifiers->>'series_name' ILIKE '%%' || %(s)s || '%%'
             OR c.qualifiers->>'gridintel_series' ILIKE '%%' || %(s)s || '%%'
             OR c.qualifiers->>'news_title' ILIKE '%%' || %(s)s || '%%')
        AND (%(f)s::date IS NULL OR c.happened_at >= %(f)s::date)
        AND (%(t)s::date IS NULL OR c.happened_at < %(t)s::date + 1)
      ORDER BY c.subject, c.learned_at DESC, c.id DESC) x
      ORDER BY day DESC, claim_id DESC LIMIT %(n)s""",
                {"k": a.get("kind") if a.get("kind") in ("change", "news") else None,
                 "s": (a.get("series") or "").strip() or None, "f": a.get("from_date"), "t": a.get("to_date"),
                 "n": max(1, min(int(a.get("limit") or 8), 20))})
    return cur


def generation_mix(cur, a: dict):
    """Belgium per UTC day (ENTSO-E): demand, forecast error, each fuel's energy and share, residual load."""
    cur.execute("""
      SELECT d.day, d.complete, d.load_mwh, d.load_peak_mw, d.load_peak_at, d.load_min_mw, d.forecast_mape_pct,
             d.forecast_bias_mw, d.gen_mwh, d.renewable_share_pct, d.low_carbon_share_pct, d.fossil_share_pct,
             d.residual_peak_mw, d.residual_min_mw, d.gen_minus_load_mwh, d.source_ids,
             (SELECT string_agg(m.fuel || ' ' || round(m.energy_mwh) || ' MWh (' ||
                                round(100 * m.energy_mwh / nullif(d.gen_mwh, 0), 1) || '%%), mean ' ||
                                round(m.mean_mw) || ' MW, max ' || round(m.max_mw) || ' MW', '; '
                                ORDER BY m.energy_mwh DESC)
              FROM grid_mix_daily m WHERE m.day = d.day) AS fuels
      FROM grid_day d
      WHERE d.day BETWEEN coalesce(%(f)s::date, (SELECT max(day) FROM grid_day WHERE complete) - 6)
                      AND coalesce(%(t)s::date, %(f)s::date, (SELECT max(day) FROM grid_day))
      ORDER BY d.day LIMIT 14""", {"f": a.get("date_from") or a.get("day"), "t": a.get("date_to") or a.get("day")})
    return cur


def company_financials(cur, a: dict):
    """Verified company financial facts (results, guidance, plans, capital increases, bonds, ratings), newest first."""
    cur.execute("""
      SELECT f.company, f.metric, f.status, trim_scale(f.value)::text AS value, f.unit, f.value_text, f.period,
             f.title, f.quote, f.chunk_id, f.source_id, f.publisher, f.document AS title_of_document, f.url,
             f.published_at
      FROM approved_fin_facts f
      WHERE f.chunk_id IS NOT NULL
        AND (coalesce(%(c)s, '') = '' OR f.company ILIKE '%%' || %(c)s || '%%'
             OR f.company_id IN (SELECT c.id FROM companies c WHERE c.name ILIKE %(c)s
                                 UNION SELECT canonical_entity(x.entity_id) FROM entity_aliases x WHERE x.alias ILIKE %(c)s))
        AND (%(m)s::text IS NULL OR f.metric = %(m)s)
        AND (%(p)s::text IS NULL OR f.period ILIKE '%%' || %(p)s || '%%')
      ORDER BY coalesce(f.published_at, f.learned_at) DESC, f.id LIMIT 15""",
                {"c": (a.get("company") or "").strip(), "m": a.get("metric"), "p": a.get("period")})
    return cur


def technology_signals(cur, a: dict):
    from . import technology
    """Verified technology signals (milestones, capacities, costs, policies, innovations), newest document first."""
    cur.execute("""
      WITH k AS (SELECT key FROM topics WHERE parent = 'technology' AND (lower(key) = lower(%(t)s)
                 OR lower(name) = lower(%(t)s) OR %(t)s ILIKE ANY (keywords)) LIMIT 1)
      SELECT g.technology, g.kind, g.stage, g.project, g.title, trim_scale(g.value)::text AS value, g.unit,
             g.event_date, g.date_precision,
             g.regions, g.quote, g.chunk_id, g.source_id, g.publisher, g.document AS title_of_document, g.url,
             g.published_at
      FROM approved_tech_signals g
      WHERE g.chunk_id IS NOT NULL
        AND (lower(coalesce(%(t)s, 'all')) IN ('all', 'technology', 'technologies') OR g.tech_key IN (SELECT key FROM k))
        AND (%(r)s::text IS NULL OR upper(%(r)s) = ANY(g.regions))
        AND (%(kd)s::text IS NULL OR g.kind = %(kd)s)
      ORDER BY ('BE' = ANY(g.regions)) DESC, (g.value IS NOT NULL) DESC, coalesce(g.published_at, g.learned_at) DESC,
               g.id LIMIT 15""",
                {"t": technology.alias(a.get("technology")) or "all", "r": a.get("region"), "kd": a.get("kind")})
    return cur


def geopolitical_signals(cur, a: dict):
    from . import geopolitics
    """Verified geopolitical signals (events, measures, agreements, supply figures, risks), Belgium first."""
    sql = """
      WITH k AS (SELECT key FROM topics WHERE parent = 'geopolitics' AND (lower(key) = lower(%(t)s)
                 OR lower(name) = lower(%(t)s) OR %(t)s ILIKE ANY (keywords)) LIMIT 1)
      SELECT g.theme, g.theme_key, g.kind, g.title, trim_scale(g.value)::text AS value, g.unit,
             g.event_date, g.date_precision,
             g.regions, g.quote, g.chunk_id, g.source_id, g.publisher, g.document AS title_of_document, g.url,
             g.published_at
      FROM approved_geo_signals g
      WHERE g.chunk_id IS NOT NULL
        AND (lower(coalesce(%(t)s, 'all')) IN ('all', 'geopolitics', 'geopolitical') OR g.theme_key IN (SELECT key FROM k))
        AND (%(r)s::text IS NULL OR upper(%(r)s) = ANY(g.regions))
        AND (%(kd)s::text IS NULL OR g.kind = %(kd)s)
      ORDER BY ('BE' = ANY(g.regions)) DESC, coalesce(g.published_at, g.learned_at) DESC, g.id LIMIT 15"""
    args = {"t": geopolitics.alias(a.get("theme")) or "all", "r": a.get("country"), "kd": a.get("kind")}
    cur.execute(sql, args)
    # The model often guesses a kind or country too narrowly: when that finds nothing, the optional filters are
    # dropped (the theme stays), so the answer rests on the theme's verified signals instead of "no data".
    if cur.rowcount == 0 and (args["r"] or args["kd"]):
        cur.execute(sql, {**args, "r": None, "kd": None})
    return cur


def consultations(cur, a: dict):
    """Public consultations (CREG, ACER) with status and deadline; open ones first, nearest deadline first."""
    status = (a.get("status") or "open").lower()
    cur.execute("""
      SELECT c.id AS consultation_id, c.publisher, c.code, c.title, c.status,
             to_char(c.opened_at, 'DD FMMonth YYYY') AS opened,      -- the date form the document header uses,
             to_char(c.deadline, 'DD FMMonth YYYY') AS deadline,     -- so the citation check finds it
             c.policy_area, c.url, c.source_id,
             (SELECT min(ch.id) FROM approved_chunks ch WHERE ch.source_id = c.source_id) AS chunk_id
      FROM approved_consultations c
      WHERE (%(s)s = 'all' OR c.status = %(s)s)
        AND (%(p)s::text IS NULL OR c.publisher = upper(%(p)s))
        AND (%(k)s::text IS NULL OR c.title ILIKE '%%' || %(k)s || '%%' OR c.policy_area ILIKE '%%' || %(k)s || '%%'
             OR c.code ILIKE '%%' || %(k)s || '%%')
        AND (%(f)s::date IS NULL OR c.deadline >= %(f)s::date)
      ORDER BY c.status = 'open' DESC,
               CASE WHEN c.status = 'open' THEN c.deadline END ASC NULLS LAST, c.deadline DESC NULLS LAST
      LIMIT 20""",
                {"s": status if status in ("open", "closed", "all") else "open", "p": a.get("publisher"),
                 "k": (a.get("keyword") or "").strip() or None, "f": a.get("deadline_from")})
    return cur


RUNNERS = {"latest_values": latest_values, "daily_stats": daily_stats,
           "top_values": top_values, "get_sources": get_sources,
           "search_documents": search_documents, "value_at": value_at, "graph_lookup": graph_lookup,
           "topic_timeline": topic_timeline, "company_positions": company_positions, "market_stats": market_stats,
           "outages_active": outages_active, "outages_upcoming": outages_upcoming,
           "technology_signals": technology_signals,
           "geopolitical_signals": geopolitical_signals,
           "consultations": consultations, "company_financials": company_financials,
           "generation_mix": generation_mix, "news_stories": news_stories,
           "gridintel_analyses": gridintel_analyses}

_range = {
    "predicate": {"type": "string", "enum": PREDICATES, "description": PREDICATE_HELP},
    "start_date": {"type": "string", "description": "YYYY-MM-DD (UTC day)"},
    "end_date": {"type": "string", "description": "YYYY-MM-DD inclusive; omit for one day"},
}
SCHEMAS = [
    {"type": "function", "function": {
        "name": "latest_values",
        "description": ("Most recent known value of chosen metrics (default: the 4 Belgian imbalance metrics), "
                        "optionally as known at a past moment."),
        "parameters": {"type": "object", "properties": {
            "predicates": {"type": "array", "items": {"type": "string", "enum": PREDICATES}, "maxItems": 10,
                           "description": "metrics to return; omit for the 4 Belgian imbalance metrics"},
            "as_of": {"type": "string", "description": "ISO timestamp; omit for now"}}}}},
    {"type": "function", "function": {
        "name": "daily_stats",
        "description": "Per UTC day: count, avg, min and max (with the claim_id and time of min/max) for one metric.",
        "parameters": {"type": "object", "properties": _range,
                       "required": ["predicate", "start_date"]}}},
    {"type": "function", "function": {
        "name": "value_at",
        "description": "The value of one metric at one specific quarter-hour (UTC), e.g. 'the price at 07:45 on 3 Dec'.",
        "parameters": {"type": "object", "properties": {
            "predicate": _range["predicate"],
            "at": {"type": "string", "description": "ISO timestamp in UTC, e.g. 2026-12-03T07:45:00Z"}},
            "required": ["predicate", "at"]}}},
    {"type": "function", "function": {
        "name": "top_values",
        "description": "Highest or lowest quarter-hours for one metric in a date range.",
        "parameters": {"type": "object", "properties": {
            **_range,
            "order": {"type": "string", "enum": ["highest", "lowest"],
                      "description": "REQUIRED: 'lowest' for minimum/most negative, 'highest' for maximum"},
            "limit": {"type": "integer", "description": f"1-{MAX_ROWS}, default 5"}},
            "required": ["predicate", "start_date", "order"]}}},
    {"type": "function", "function": {
        "name": "search_documents",
        "description": ("Search regulator publications and news (CREG publications, ACER news) by meaning and "
                        "keywords. Returns up to 5 text chunks with title, publisher, dates, URL and similarity. "
                        "Similarity is compressed: ~0.75 unrelated, 0.80-0.85 same broad topic, 0.87+ strong match. "
                        "A chunk only explains something if its text is about the same subject AND period. "
                        "Use for 'why', 'what changed', 'what was decided'."),
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "what to look for, in plain words"},
            "publisher": {"type": "string", "enum": ["CREG", "ACER"]},
            "since": {"type": "string", "description": "YYYY-MM-DD, only documents published on/after"},
            "limit": {"type": "integer", "description": "1-5"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "graph_lookup",
        "description": ("Verified facts about one named thing from the knowledge graph: who fines, decides on, "
                        "approves or consults on what, which documents concern a product, who publishes what. "
                        "Knows other names (BSP = balancing service provider, CREG in French/Dutch). Each row is "
                        "one fact with its exact quote and a ready [doc:ID] citation. Use for 'who', 'which', "
                        "'how is X connected to Y' questions about organisations, products and regulations; "
                        "use search_documents for longer explanations."),
        "parameters": {"type": "object", "properties": {
            "entity": {"type": "string", "description": "the thing, e.g. 'E-Control', 'aFRR', 'REMIT', 'CREG'"},
            "predicate": {"type": "string", "enum": GRAPH_PREDICATES, "description": "only this kind of fact"},
            "depth": {"type": "integer", "description": "1 (default) = its own facts; 2 = also facts of things "
                                                        "directly connected to it"}},
            "required": ["entity"]}}},
    {"type": "function", "function": {
        "name": "topic_timeline",
        "description": ("Dated events for a topic from regulator and EU documents, each checked against its source: "
                        "decisions, consultations (closing dates), deadlines, dates from which rules apply. Use for "
                        "'what is coming up on X', 'deadlines', 'when does Y close/apply'. Each row has a ready "
                        "[doc:ID] citation and the exact quote holding the date. For 'coming up', set from_date to "
                        "today."),
        "parameters": {"type": "object", "properties": {
            "topic": {"type": "string", "description": "aFRR, mFRR, FCR, balancing, REMIT, tariffs, network codes, "
                                                       "CRM, congestion, flexibility, or 'all'"},
            "from_date": {"type": "string", "description": "YYYY-MM-DD, events on/after"},
            "to_date": {"type": "string", "description": "YYYY-MM-DD, events on/before"}},
            "required": ["topic"]}}},
    {"type": "function", "function": {
        "name": "outages_active",
        "description": ("Outages of generation units (MW unavailable) and grid elements that were active on a UTC day "
                        "(or at one time) in a bidding zone, from the publisher's own outage messages (latest "
                        "version): planned or forced, start, end, reason if stated. Each row has a ready [source:ID] "
                        "citation. Use for 'which outages are/were active in Belgium on X', 'forced outages', "
                        "'unavailable capacity'. An outage on the same day as a price move is context, not a cause."),
        "parameters": {"type": "object", "properties": {
            "zone": {"type": "string", "description": "BE (default), FR, NL, DE"},
            "date": {"type": "string", "description": "YYYY-MM-DD (UTC day); omit for now"},
            "at": {"type": "string", "description": "one moment, ISO time; overrides date"},
            "unplanned_only": {"type": "boolean", "description": "only forced (unplanned) outages"},
            "asset": {"type": "string", "description": "part of a unit or grid element name, when the question "
                                                      "names one (e.g. 'Marcinelle', 'Doel')"}}}}},
    {"type": "function", "function": {
        "name": "outages_upcoming",
        "description": ("Outages of generation units and grid elements that START in the next N days (default 14) "
                        "in a bidding zone, largest unavailable MW first, from the publisher's own outage messages "
                        "(latest version): planned or forced, start, end, reason if stated. Each row has a ready "
                        "[source:ID] citation. Use for 'what outages are coming', 'planned maintenance next week'."),
        "parameters": {"type": "object", "properties": {
            "zone": {"type": "string", "description": "BE (default), FR, NL, DE"},
            "days": {"type": "integer", "description": "look-ahead in days, default 14"}}}}},
    {"type": "function", "function": {
        "name": "market_stats",
        "description": ("Per UTC day for one market series: min, max, mean, spread (stddev), percentiles p05/p25/"
                        "p50 (median)/p75/p95, and the Markets agent's flags (unusually high/low day, volatile, "
                        "calm, long/short) with their reason. A flag's context lists news of the same day: it is "
                        "context only, never say it caused the move. Use for percentiles, medians, 'was it an "
                        "unusual day', 'how volatile'."),
        "parameters": {"type": "object", "properties": {
            "series": {"type": "string", "enum": PREDICATES, "description": PREDICATE_HELP},
            "start_date": {"type": "string", "description": "YYYY-MM-DD (UTC day)"},
            "end_date": {"type": "string", "description": "YYYY-MM-DD inclusive; omit for one day"}},
            "required": ["series", "start_date"]}}},
    {"type": "function", "function": {
        "name": "company_positions",
        "description": ("What a company itself wants, proposes, supports, opposes or answered in a consultation, "
                        "each checked against its source: from its own pages, or from regulator / EU documents "
                        "that report it (own_source false: say 'according to <publisher>'). Companies only. Each "
                        "row has a ready [doc:ID] citation and the exact quote."),
        "parameters": {"type": "object", "properties": {
            "company": {"type": "string", "description": "company name, e.g. Eustream, Elia, Fluxys Belgium"},
            "topic": {"type": "string", "description": "optional: tariffs, aFRR, balancing, REMIT, flexibility ..."}},
            "required": ["company"]}}},
    {"type": "function", "function": {
        "name": "news_stories",
        "description": ("This week's top energy news for Elia, from approved news feeds: stories ranked by rules "
                        "(Belgium / neighbours named, tracked companies, grid topics, regulator publisher, number of "
                        "publishers), each with a verified headline, one 'what happened' sentence and its quote. "
                        "Cite each story as its [doc:ID]. The 'reasons' say why a story ranks high; they are rules, "
                        "not analysis."),
        "parameters": {"type": "object", "properties": {
            "topic": {"type": "string", "description": "optional topic key, e.g. storage, offshore_hvdc, tariffs"},
            "region": {"type": "string", "enum": ["BE", "NL", "FR", "DE", "LU", "GB", "EU"]},
            "limit": {"type": "integer", "description": "default 10"}}, "required": []}}},
    {"type": "function", "function": {
        "name": "gridintel_analyses",
        "description": ("Grid Intel's specialist agents' conclusions: WHY a market series (prices, load, wind, solar, "
                        "flows, generation, outages, in Belgium and its neighbours) changed unusually, with likely "
                        "causes and their confidence, what is not explained and what to watch; or whether a news item "
                        "already shows in the data. Each row is one conclusion with a ready [claim:ID] citation. "
                        "These are model-written explanations (the 'model' and 'agents' fields say whose), with every "
                        "number checked against their evidence: present them as 'Grid Intel's agents conclude ...', "
                        "never as measured fact, and keep the stated confidence."),
        "parameters": {"type": "object", "properties": {
            "series": {"type": "string", "description": "part of a series or news title, e.g. 'day-ahead', 'wind', "
                                                       "'BE', 'imbalance'"},
            "kind": {"type": "string", "enum": ["change", "news"]},
            "from_date": {"type": "string", "description": "YYYY-MM-DD"},
            "to_date": {"type": "string", "description": "YYYY-MM-DD"},
            "limit": {"type": "integer", "description": "default 8"}}, "required": []}}},
    {"type": "function", "function": {
        "name": "generation_mix",
        "description": ("Belgium's electricity per UTC day, from ENTSO-E: what produced it (energy in MWh and share "
                        "of each fuel: nuclear, gas, wind onshore / offshore, solar, biomass, ...), the renewable, "
                        "low-carbon and fossil shares, total load (energy, peak and when), the day-ahead load "
                        "forecast error (mean absolute % and bias), residual load (load - wind - solar). "
                        "gen_minus_load_mwh is an ESTIMATE of the net position, not a measured flow: say so. "
                        "Cite each day as its [source:ID]. Default: the last 7 days."),
        "parameters": {"type": "object", "properties": {
            "day": {"type": "string", "description": "one UTC day, YYYY-MM-DD"},
            "date_from": {"type": "string", "description": "YYYY-MM-DD"},
            "date_to": {"type": "string", "description": "YYYY-MM-DD"}}, "required": []}}},
    {"type": "function", "function": {
        "name": "company_financials",
        "description": ("Verified company financial facts from approved company releases and news: revenue, EBITDA, "
                        "EBIT, net profit, capex, investment programme, regulated asset base, net debt, dividend, "
                        "capital increase, bond issue, loan, credit rating, acquisition, regulated return; status "
                        "reported / guidance / plan / transaction. Each row has a ready [doc:ID] citation and the "
                        "exact quote holding the value and period. Companies only."),
        "parameters": {"type": "object", "properties": {
            "company": {"type": "string", "description": "e.g. Elia, Elia Group, 50Hertz, TenneT, Fluxys; empty = all"},
            "metric": {"type": "string", "enum": ["revenue", "ebitda", "ebit", "net_profit", "capex",
                       "investment_programme", "rab", "net_debt", "dividend", "capital_increase", "bond_issue",
                       "loan", "credit_rating", "acquisition", "regulated_return"]},
            "period": {"type": "string", "description": "optional, e.g. 2025, Q3 2026, H1 2026"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "technology_signals",
        "description": ("Verified technology developments from approved news and regulator documents: milestones "
                        "(projects announced, approved, commissioned, delayed), capacities (MW, GWh), costs, "
                        "policy targets and innovations, for storage, hydrogen, offshore wind and HVDC, solar, "
                        "electrification (EVs, heat pumps), grid technology and nuclear. Each row has a ready "
                        "[doc:ID] citation and the exact quote holding its number and date. Use for 'what is new in "
                        "batteries / hydrogen ...', 'which projects ...', 'technology trends'."),
        "parameters": {"type": "object", "properties": {
            "technology": {"type": "string", "description": "storage, hydrogen, offshore wind / HVDC, solar, "
                                                            "electrification, grid technology, nuclear, or 'all'"},
            "region": {"type": "string", "description": "optional: BE, NL, FR, DE, LU, GB or EU"},
            "kind": {"type": "string", "enum": ["milestone", "capacity", "cost", "policy", "innovation"]}},
            "required": ["technology"]}}},
    {"type": "function", "function": {
        "name": "geopolitical_signals",
        "description": ("Verified geopolitical developments that reach energy, from approved news and policy "
                        "documents: events (attacks, sabotage, supply cuts), measures (sanctions, tariffs, export "
                        "controls, emergency rules), agreements (energy deals between countries), supply figures "
                        "(import shares, volumes, storage levels) and official risk warnings. Themes: gas supply and "
                        "LNG, sanctions and trade, critical materials and supply chains, infrastructure security, "
                        "wars and conflicts, energy security and EU policy. Each row has a ready [doc:ID] citation, "
                        "the exact quote, the countries named (set by code) and a fixed note on why the theme "
                        "matters to a TSO. Use for 'how does Russia / China / the war / sanctions affect ...', "
                        "'any sabotage of subsea cables', 'geopolitical risks'."),
        "parameters": {"type": "object", "properties": {
            "theme": {"type": "string", "description": "gas supply, sanctions, supply chain, infrastructure security, "
                                                       "conflict, energy security, or 'all'"},
            "country": {"type": "string", "description": "optional: BE, NL, FR, DE, LU, GB, NO, EU, RU, UA, CN, US, "
                                                         "QA or MIDEAST"},
            "kind": {"type": "string", "enum": ["event", "measure", "agreement", "supply", "risk"]}},
            "required": ["theme"]}}},
    {"type": "function", "function": {
        "name": "consultations",
        "description": ("Public consultations of CREG (Belgium, titles in French) and ACER (EU): code, title, status "
                        "(open / closed), opening date, deadline, policy area, link. Open ones first, nearest "
                        "deadline first. Each row has a ready [doc:ID] citation. Use for 'which consultations are "
                        "open', 'what is the deadline of ...', 'what did ACER / CREG consult on about X'."),
        "parameters": {"type": "object", "properties": {
            "status": {"type": "string", "enum": ["open", "closed", "all"], "description": "default open"},
            "publisher": {"type": "string", "enum": ["CREG", "ACER"]},
            "keyword": {"type": "string", "description": "a word in the title or policy area, e.g. tarif, "
                                                        "balancing, flexibility, REMIT (CREG titles are French)"},
            "deadline_from": {"type": "string", "description": "YYYY-MM-DD: only deadlines on/after"}}}}},
    {"type": "function", "function": {
        "name": "get_sources",
        "description": ("URL, publisher and fetch time of data sources, by source_id. Rarely needed: code adds the "
                        "full source list to every answer. Never call it after search_documents (its rows already "
                        "hold url, publisher and dates) and never pass chunk_ids."),
        "parameters": {"type": "object", "properties": {
            "source_ids": {"type": "array", "items": {"type": "integer"}}},
            "required": ["source_ids"]}}},
]


def _jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    return v


@dataclass
class Seen:
    """Everything tool results showed the model during one run: the only things it may cite."""
    claims: set = field(default_factory=set)
    sources: set = field(default_factory=set)
    values: set = field(default_factory=set)
    chunks: set = field(default_factory=set)
    # What each cited item MEANS, as the tool showed it: "claim:617" -> ["MAXIMUM imbalance_price ..."].
    # The citation checker only knows that 780.8 belongs to claim 617; the verifier also needs to know
    # that 617 was the MAXIMUM of 3 December, so it can catch "780.8 was the LOWEST" or "on 2 December".
    context: dict = field(default_factory=dict)
    # Daily statistics shown (mean, median, percentiles, spread): value -> the citation of the row holding it.
    stat_cites: dict = field(default_factory=dict)
    # Days the Markets agent flagged (market_stats rows with flags): their min / max and citations, for the
    # code check that an answer about an unusual day does not leave out the flagged extreme.
    flagged_days: list = field(default_factory=list)

    def __ior__(self, other: "Seen") -> "Seen":
        self.stat_cites.update(other.stat_cites)
        self.flagged_days += [d for d in other.flagged_days if d not in self.flagged_days]
        self.claims |= other.claims
        self.sources |= other.sources
        self.values |= other.values
        self.chunks |= other.chunks
        for k, v in other.context.items():
            self.context.setdefault(k, [])
            self.context[k] += [x for x in v if x not in self.context[k]]
        return self


def _hm(ts) -> str:
    """'2026-12-03T14:15:00+00:00' -> '2026-12-03 14:15 UTC'."""
    return str(ts)[:16].replace("T", " ") + " UTC" if ts else "?"


def _meaning(name: str, args: dict, r: dict) -> list[tuple[str, str]]:
    """(item, meaning) pairs for one result row, in plain words."""
    pred = r.get("predicate") or args.get("predicate", "?")
    unit = r.get("unit") or ""
    q = f", quality {r['quality']}" if r.get("quality") else ""
    if name == "daily_stats":
        day, n = r["day_utc"], r["quarter_hours"]
        out = [(f"claim:{r['min_claim_id']}",
                f"MINIMUM (lowest) {pred} on UTC day {day}: {r['min']} {unit} at {_hm(r['min_at'])}, "
                f"the lowest of {n} quarter-hours that day"),
               (f"claim:{r['max_claim_id']}",
                f"MAXIMUM (highest) {pred} on UTC day {day}: {r['max']} {unit} at {_hm(r['max_at'])}, "
                f"the highest of {n} quarter-hours that day")]
        out += [(f"source:{s}", f"AVERAGE {pred} on UTC day {day}: {r['avg']} {unit} over {n} quarter-hours "
                                f"(computed from this source)") for s in r.get("source_ids") or []]
        return out
    if name == "top_values":
        period = f"{args.get('start_date')}..{args.get('end_date') or args.get('start_date')}"
        return [(f"claim:{r['claim_id']}", f"{pred} = {r['value']} {unit} at {_hm(r['happened_at'])}; "
                                           f"rank {r['rank']} in the period {period} (UTC days){q}")]
    if name in ("value_at", "latest_values"):
        return [(f"claim:{r['claim_id']}", f"{pred} = {r['value']} {unit} at {_hm(r['happened_at'])}{q}"),
                (f"source:{r['source_id']}", f"source of the {pred} value at {_hm(r['happened_at'])}")]
    if name == "search_documents":
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} {r['kind']} '{r['title']}', published {r['published']}"),
                (f"source:{r['source_id']}", f"{r['publisher']} '{r['title']}', published {r['published']}")]
    if name == "graph_lookup":
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} '{r['title']}', published {r['published']}; graph fact: "
                                         f"{r['subject']} {r['predicate']} {r['object']}")]
    if name == "topic_timeline":
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} '{r['title_of_document']}', published {r['published_at']}; "
                                         f"{r['event_type']} on {r['event_date']}: {r['title']}. Quote: {r['quote']}")]
    if name == "news_stories":
        return [(f"doc:{r['chunk_id']}", f"Top story #{r['rank']} (score {r['score']}: {'; '.join(r['reasons'])}); "
                                         f"{r['lead_publisher']} '{r['lead_title']}', published {r['lead_published']}"
                                         f"{'; also carried by ' + ', '.join(p for p in r['publishers'] if p != r['lead_publisher']) if len(r['publishers']) > 1 else ''}"
                                         f". {r['headline']}: {r['what']} Quote: {r['quote']}")]
    if name == "generation_mix":
        txt = (f"Belgium UTC day {r['day']} ({'complete' if r['complete'] else 'INCOMPLETE data'}), ENTSO-E: "
               f"total load {r['load_mwh']} MWh, peak {r['load_peak_mw']} MW at {_hm(r['load_peak_at'])}, "
               f"minimum {r['load_min_mw']} MW; day-ahead forecast mean absolute error {r['forecast_mape_pct']}%, "
               f"bias {r['forecast_bias_mw']} MW (positive = forecast too high); generation {r['gen_mwh']} MWh: "
               f"renewable {r['renewable_share_pct']}%, low-carbon {r['low_carbon_share_pct']}%, fossil "
               f"{r['fossil_share_pct']}%; per fuel: {r['fuels']}; residual load (load - wind - solar) "
               f"{r['residual_min_mw']} to {r['residual_peak_mw']} MW; generation minus load "
               f"{r['gen_minus_load_mwh']} MWh (ESTIMATE of the net position, not a measured flow)")
        return [(f"source:{s}", txt) for s in (r["source_ids"] or [])[:3]]
    if name == "company_financials":
        val = r.get("value") or r.get("value_text") or ""
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} '{r['title_of_document']}', published {r['published_at']}; "
                                         f"{r['company']} {r['metric']} ({r['status']}) {val} {r['unit'] or ''} for "
                                         f"{r['period']}: {r['title']}. Quote: {r['quote']}")]
    if name == "technology_signals":
        val = f"; value {r['value']} {r['unit'] or ''}".rstrip() if r.get("value") is not None else ""
        when = f"; date {r['event_date']} ({r['date_precision']})" if r.get("event_date") else ""
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} '{r['title_of_document']}', published {r['published_at']}; "
                                         f"{r['technology']} {r['kind']}"
                                         + (f" ({r['stage'].replace('_', ' ')})" if r.get("stage") else "")
                                         + (f", project {r['project']}" if r.get("project") else "")
                                         + f": {r['title']}{val}{when}; regions {', '.join(r['regions']) or 'none'}. "
                                           f"Quote: {r['quote']}")]
    if name == "geopolitical_signals":
        from .geopolitics import WHY
        val = f"; value {r['value']} {r['unit'] or ''}".rstrip() if r.get("value") is not None else ""
        when = f"; date {r['event_date']} ({r['date_precision']})" if r.get("event_date") else ""
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} '{r['title_of_document']}', published {r['published_at']}; "
                                         f"{r['theme']} {r['kind']}: {r['title']}{val}{when}; countries "
                                         f"{', '.join(r['regions']) or 'none'}. Quote: {r['quote']}. (Fixed note, "
                                         f"not from the document: {WHY.get(r['theme_key'], '')})")]
    if name == "market_stats":
        day, ser, u = r["day_utc"], r["series"], r["unit"] or ""
        flags = "; ".join(f"{f['flag']} ({f['severity']}): {f['reason']}" for f in r.get("flags") or []) or "no flags"
        out = [(f"claim:{r['min_claim_id']}", f"MINIMUM {ser} on UTC day {day}: {r['min']} {u} at {_hm(r['min_at'])}"),
               (f"claim:{r['max_claim_id']}", f"MAXIMUM {ser} on UTC day {day}: {r['max']} {u} at {_hm(r['max_at'])}")]
        out += [(f"source:{s_}", f"{ser} on UTC day {day} over {r['points']} quarter-hours (computed from this "
                                 f"source): mean {r['mean']}, stddev {r['stddev']}, p05 {r['p05']}, p25 {r['p25']}, "
                                 f"median p50 {r['p50']}, p75 {r['p75']}, p95 {r['p95']} {u}; Markets agent flags: "
                                 f"{flags}") for s_ in r.get("source_ids") or []]
        return out
    if name == "company_positions":
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} '{r['title']}', published {r['published_at']}; "
                                         f"{r['company']} {r['kind']} on {r['topic']} ({r['stance']}"
                                         f"{'' if r['own_source'] else ', as reported by ' + r['publisher']}): "
                                         f"{r['statement']}. Quote: {r['quote']}")]
    if name in ("outages_active", "outages_upcoming"):
        mw = f"{r['unavailable_mw']} MW unavailable of {r['installed_mw']} MW" if r.get("unavailable_mw") is not None \
            else (r.get("asset_detail") or "grid element")
        return [(f"source:{r['source_id']}", f"{r['publisher']} outage message (version {r['version']}, updated "
                                             f"{r['published_at']}): {'planned' if r['planned'] else 'forced'} outage of "
                                             f"{r['asset_name']}" + (f" ({r['fuel']})" if r.get("fuel") else "")
                                             + (f", {r['asset_type']}" if r.get("asset_type") else "")
                                             + (f", border {r['border']}" if r.get("border") else "")
                                             + f" in {r['bidding_zone']}, {mw}, from {r['starts_at']} to "
                                             f"{r['ends_at'] or 'open end'}" + (f"; reason: {r['reason']}" if r.get('reason') else ""))]
    if name == "get_sources":
        return [(f"source:{r['source_id']}", f"{r['publisher']} {r['url']}, fetched {_hm(r['fetched_at'])}")]
    if name == "gridintel_analyses":
        about = (f"{r['series'] or r['series_id']} ({r['detector']}, {r['day_from']}..{r['day_to']}, about 1 in "
                 f"{r['every_days']} days)" if r["kind"] == "change" else f"news '{r['news_title']}' (impact: {r['impact']})")
        causes = "; ".join(f"{c.get('cause')} ({c.get('confidence')})" for c in r.get("causes") or [])
        return [(f"claim:{r['claim_id']}", f"Grid Intel's specialist agents' conclusion ({r['model']}, "
                                           f"{r['confidence']} confidence) about {about}: {r['headline']} "
                                           f"{r['what_happened'] or ''} Causes: {causes or 'none stated'}. "
                                           f"Not explained: {r['not_explained']}. Model-written explanation with its "
                                           f"numbers checked against the agents' evidence, not a measurement.")]
    if name == "consultations":
        return [(f"doc:{r['chunk_id']}", f"{r['publisher']} public consultation {r['code']} '{r['title']}': status "
                                         f"{r['status']}, opened {r['opened'] or 'not stated'}, deadline "
                                         f"{r['deadline'] or 'not stated'}"
                                         + (f", policy area {r['policy_area']}" if r.get("policy_area") else ""))]
    return []


def run(conn, name: str, args_json: str) -> tuple[str, Seen]:
    """Execute a tool. Returns (compact JSON for the model, what it showed)."""
    try:
        args = json.loads(args_json or "{}")
        with conn.cursor() as cur:
            RUNNERS[name](cur, args)
            cols = [d.name for d in cur.description]
            rows = [{c: _jsonable(v) for c, v in zip(cols, r)} for r in cur.fetchmany(MAX_ROWS)]
        conn.rollback()  # read-only: never keep anything open
    except Exception as e:  # bad arguments etc. go back to the model as an error
        conn.rollback()
        return json.dumps({"error": f"{type(e).__name__}: {e}"[:300]}), Seen()

    # Tell the model exactly what to cite for each value (small models need it spelled out).
    for r in rows:
        if "chunk_id" in r:
            r["cite"] = f"[doc:{r['chunk_id']}]"
        if "claim_id" in r:
            r["cite"] = f"[claim:{r['claim_id']}]"
        if "min_claim_id" in r:
            r["min_cite"] = f"[claim:{r['min_claim_id']}]"
            r["max_cite"] = f"[claim:{r['max_claim_id']}]"
            r["avg_cite"] = " ".join(f"[source:{s}]" for s in r.get("source_ids") or [])
        if "outage_id" in r:        # outages_active: the outage message's fetch is the source
            r["cite"] = f"[source:{r['source_id']}]"
        if "p50" in r:              # market_stats: mean, spread and percentiles are computed from the sources
            r["stats_cite"] = r["avg_cite"]
        if name == "gridintel_analyses":   # the numbers the agents wrote are part of what this row shows
            text = " ".join(str(r.get(k) or "") for k in ("headline", "what_happened", "impact_detail", "not_explained",
                                                          "causes", "watch_next"))
            r["_numbers"] = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", ""))]

    claim_ids, source_ids, values = set(), set(), set()
    chunk_ids = {int(r["chunk_id"]) for r in rows if r.get("chunk_id") is not None}
    for r in rows:
        values.update(r.pop("_numbers", []))
        values.update(float(v) for k, v in r.items()
                      if isinstance(v, (int, float)) and not k.endswith("id")
                      and k not in ("quarter_hours", "similarity"))
        for f in r.get("flags") or [] if isinstance(r.get("flags"), list) else []:   # market_stats flag reasons
            values.update(float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", str(f.get("reason", ""))))
        for k in ("claim_id", "min_claim_id", "max_claim_id"):
            if r.get(k) is not None:
                claim_ids.add(int(r[k]))
        if r.get("source_id") is not None:
            source_ids.add(int(r["source_id"]))
        source_ids.update(int(s) for s in r.get("source_ids") or [])
    stat_cites = {}
    for r in rows:
        if r.get("avg_cite"):
            for k in ("avg", "mean", "stddev", "p05", "p25", "p50", "p75", "p95"):
                if isinstance(r.get(k), (int, float)):
                    stat_cites[round(float(r[k]), 2)] = r["avg_cite"]
    context: dict = {}
    for r in rows:
        try:
            for item, meaning in _meaning(name, args, r):
                context.setdefault(item, [])
                if meaning not in context[item]:
                    context[item].append(meaning)
        except (KeyError, TypeError):  # a meaning is a help for the verifier, never a reason to fail
            pass
    flagged = [{"series": r["series"], "day": str(r["day_utc"]), "unit": r.get("unit"),
                "flags": [f.get("flag") for f in r["flags"]], "min": r["min"], "min_at": r.get("min_at"),
                "min_claim_id": r.get("min_claim_id"), "max": r["max"], "max_at": r.get("max_at"),
                "max_claim_id": r.get("max_claim_id")}
               for r in rows if name == "market_stats" and isinstance(r.get("flags"), list) and r["flags"]
               and r.get("min_claim_id") and r.get("max_claim_id")]
    return (json.dumps({"rows": rows}, separators=(",", ":"), ensure_ascii=False),
            Seen(claim_ids, source_ids, values, chunk_ids, context, stat_cites, flagged))
