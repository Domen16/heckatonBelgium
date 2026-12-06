-- 27: the Topics agent (2 of 4: Sources, Topics, Companies, Markets).
-- A fixed list of energy topics; every document gets its topics (rules first, the small model only for what the
-- rules cannot place); and every document is read once for DATED events (decision, consultation, deadline,
-- effective date, publication) with an exact quote. Code checks the quote is in the text and the date is in the
-- quote; the verifier checks the meaning. Only verified events are visible; deadlines and decisions become alerts.

CREATE TABLE IF NOT EXISTS topics (
    key          text PRIMARY KEY,
    name         text NOT NULL,
    description  text NOT NULL,
    keywords     text[] NOT NULL DEFAULT '{}',   -- ALL-CAPS words match case-sensitively (aFRR, REMIT, CRM)
    parent       text REFERENCES topics(key),
    products     text[] NOT NULL DEFAULT '{}'    -- link to the products used by watches (aFRR, mFRR, ...)
);

INSERT INTO topics (key, name, description, keywords, parent, products) VALUES
 ('balancing', 'Imbalance and balancing', 'Imbalance prices, balancing markets, BRPs and BSPs, European balancing platforms',
  ARRAY['imbalance','balancing','balance responsible','BRP','BSP','balancing service provider','PICASSO','MARI',
        'TERRE','IGCC','imbalance price','imbalance settlement'], NULL, ARRAY['imbalance']),
 ('afrr', 'aFRR', 'Automatic frequency restoration reserve (secondary reserve, R2)',
  ARRAY['aFRR','automatic frequency restoration','secondary reserve','R2'], 'balancing', ARRAY['aFRR']),
 ('mfrr', 'mFRR', 'Manual frequency restoration reserve (tertiary reserve, R3)',
  ARRAY['mFRR','manual frequency restoration','tertiary reserve','R3'], 'balancing', ARRAY['mFRR']),
 ('fcr', 'FCR', 'Frequency containment reserve (primary reserve, R1)',
  ARRAY['FCR','frequency containment','primary reserve','R1'], 'balancing', ARRAY['FCR']),
 ('remit', 'REMIT and market integrity', 'Market manipulation, insider trading, inside information, REMIT reporting',
  ARRAY['REMIT','market manipulation','insider trading','inside information','market abuse','market integrity'],
  NULL, '{}'),
 ('tariffs', 'Network tariffs', 'Transmission and distribution tariffs, grid fees, tariff methodologies',
  ARRAY['tariff','tariffs','network tariff','grid fee','transmission tariff','tariff methodology'], NULL, '{}'),
 ('network_codes', 'Network codes (EB GL, SO GL ...)', 'European network codes and guidelines and their methodologies',
  ARRAY['network code','network codes','EB GL','EBGL','Electricity Balancing Guideline','SO GL','SOGL',
        'System Operation Guideline','CACM','FCA','guideline on electricity balancing'], NULL, '{}'),
 ('crm', 'Capacity mechanism (CRM)', 'Capacity remuneration mechanism, capacity auctions, adequacy',
  ARRAY['CRM','capacity remuneration','capacity mechanism','capacity market','capacity auction','adequacy'], NULL, '{}'),
 ('congestion', 'Congestion and redispatch', 'Congestion management, redispatch, countertrading, cross-zonal capacity',
  ARRAY['congestion','redispatch','re-dispatch','countertrading','cross-zonal','flow-based','interconnector'], NULL, '{}'),
 ('flexibility', 'Flexibility and demand response', 'Demand response, aggregators, storage and batteries, flexibility markets',
  ARRAY['flexibility','demand response','demand-side','demand side','aggregator','aggregators','battery',
        'batteries','energy storage','electricity storage','battery storage'], NULL, '{}'),
 ('other', 'Other', 'Documents about none of the topics above', '{}', NULL, '{}')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description,
    keywords = EXCLUDED.keywords, parent = EXCLUDED.parent, products = EXCLUDED.products;

-- Which topics a document is about (insert-only; a later row for the same document and topic simply adds).
CREATE TABLE IF NOT EXISTS document_topics (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id   bigint NOT NULL REFERENCES sources(id),
    topic_key   text NOT NULL REFERENCES topics(key),
    confidence  numeric NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    method      text NOT NULL CHECK (method IN ('rule', 'llm')),
    evidence    text,                           -- the words that matched, or the model's reason
    model       text,
    learned_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, topic_key, method)
);
DROP TRIGGER IF EXISTS document_topics_no_change ON document_topics;
CREATE TRIGGER document_topics_no_change BEFORE UPDATE OR DELETE ON document_topics
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE OR REPLACE VIEW approved_document_topics AS
    SELECT DISTINCT ON (d.source_id, d.topic_key) d.source_id, d.topic_key, d.confidence, d.method, d.evidence,
           d.learned_at, s.publisher, s.title, s.url, s.published_at
    FROM document_topics d JOIN approved_sources s ON s.id = d.source_id
    WHERE d.source_id IN (SELECT id FROM current_document_sources)
    ORDER BY d.source_id, d.topic_key, d.confidence DESC, d.id;

-- Dated events in documents. Corrections are new rows pointing to the row they replace (supersedes).
CREATE TABLE IF NOT EXISTS topic_events (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    topic_key         text NOT NULL REFERENCES topics(key),
    source_id         bigint NOT NULL REFERENCES sources(id),
    chunk_id          bigint,
    event_type        text NOT NULL CHECK (event_type IN ('decision', 'consultation', 'deadline', 'effective_date',
                                                          'publication')),
    event_date        date NOT NULL,
    title             text NOT NULL,             -- one plain line: "ACER consultation on ... closes"
    quote             text NOT NULL,             -- exact words from the document, holding the date
    verdict           text NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found',
                                                       'date_not_in_quote', 'not_verified')),
    verdict_reason    text,
    extractor_model   text,
    verifier_model    text,
    run_id            uuid,
    dedup_key         text NOT NULL UNIQUE,
    supersedes        bigint UNIQUE REFERENCES topic_events(id),
    correction_reason text,
    CHECK ((supersedes IS NULL) = (correction_reason IS NULL))
);
DROP TRIGGER IF EXISTS topic_events_no_change ON topic_events;
CREATE TRIGGER topic_events_no_change BEFORE UPDATE OR DELETE ON topic_events
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Visible events: verified, latest version, from an approved and current document.
CREATE OR REPLACE VIEW approved_topic_events AS
    SELECT e.id, e.topic_key, t.name AS topic, e.event_type, e.event_date, e.title, e.quote, e.source_id, e.chunk_id,
           s.publisher, s.title AS document, s.url, s.published_at, s.fetched_at AS learned_at, e.verdict_reason
    FROM topic_events e JOIN topics t ON t.key = e.topic_key JOIN approved_sources s ON s.id = e.source_id
    WHERE e.verdict = 'supported'
      AND NOT (e.event_type = 'publication'                       -- its own publication date (any time zone)
               AND abs(e.event_date - (s.published_at AT TIME ZONE 'Europe/Brussels')::date) <= 1)
      AND e.source_id IN (SELECT id FROM current_document_sources)
      AND NOT EXISTS (SELECT 1 FROM topic_events n WHERE n.supersedes = e.id);

-- Watches may follow topics by key (in addition to the free-text "topics" words).
ALTER TABLE watches ADD COLUMN IF NOT EXISTS topic_keys text[] NOT NULL DEFAULT '{}';

-- Alerts from the Topics agent.
INSERT INTO change_rules (name, params, description) VALUES
 ('topic_deadline', '{"days_ahead":14}',
  'A verified deadline, consultation closing or date of effect in the next 14 days (notable).'),
 ('topic_decision', '{"max_age_days":60}',
  'A verified new decision in a document published in the last 60 days (notable).')
ON CONFLICT (name) DO NOTHING;

ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check
    CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic'));

GRANT SELECT ON topics, document_topics, approved_document_topics, topic_events, approved_topic_events
    TO market_agent, market_api;
GRANT INSERT ON document_topics, topic_events TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
