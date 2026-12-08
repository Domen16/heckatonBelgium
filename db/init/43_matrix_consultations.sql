-- 43: stakeholder matrix cleanup and consultation respondents.
--
-- 1. One topic per meaning. Positions keep the model's own wording ('Tariffs', 'Network tariffs', 'Storage' ...);
--    positions are append-only, so nothing is rewritten. position_topic_key() maps each one to ONE key of the Topics
--    table, by code:
--      a. the wording IS a topic (its name or key, punctuation and case ignored): 'Network tariffs', 'Grid technology'
--      b. the wording IS one of a topic's keywords: 'Tariffs' -> tariffs, 'Balancing' -> balancing, 'cybersecurity'
--      c. the key the positions agent chose (checked against the Topics table when it was stored), unless 'other'
--      d. a topic keyword inside the wording: 'cybersecurity performance in electricity networks' -> cybersecurity
--      e. otherwise 'other'
--    matrix_positions = approved_company_positions (supported, not superseded, entity not flagged) + that key.
-- 2. A Cybersecurity topic (Network Code on Cybersecurity, ACER guidance): positions already talk about it.
-- 3. consultation_respondents: who answered a public consultation, as the regulator's page lists them
--    ("Commentaires reçus (6): Elia, Febeg ...", "See the responses received: EDF, Eurelectric ..."). Found by code
--    in the stored page text, the quote is that list; NO stance is inferred (the answers themselves are separate
--    files that are not collected).

INSERT INTO topics (key, name, description, keywords, parent, products) VALUES
 ('cybersecurity', 'Cybersecurity', 'Cybersecurity of electricity networks: Network Code on Cybersecurity (NCCS), '
  'cyber risk, operational reliability indicators',
  ARRAY['cybersecurity','cyber security','cyber-security','NCCS','network code on cybersecurity','cyber attack',
        'cyberattack'], 'network_codes', '{}')
ON CONFLICT (key) DO NOTHING;

CREATE OR REPLACE FUNCTION topic_norm(s text) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT btrim(regexp_replace(lower(regexp_replace(coalesce(s, ''), '[^[:alnum:]]+', ' ', 'g')), '\s+', ' ', 'g'))
$$;

CREATE OR REPLACE FUNCTION position_topic_key(k text, label text) RETURNS text LANGUAGE sql STABLE AS $$
    WITH l AS (SELECT topic_norm(split_part(coalesce(label, ''), ':', 1)) AS w)
    SELECT coalesce(
        (SELECT t.key FROM topics t, l WHERE l.w <> 'other' AND l.w IN (topic_norm(t.name), topic_norm(t.key))
         ORDER BY t.key LIMIT 1),
        (SELECT t.key FROM topics t, l, unnest(t.keywords) kw WHERE l.w <> '' AND l.w = topic_norm(kw)
         ORDER BY t.parent IS NOT NULL, t.key LIMIT 1),
        (SELECT t.key FROM topics t WHERE t.key = k AND k <> 'other'),
        (SELECT t.key FROM topics t, l, unnest(t.keywords) kw
         WHERE length(kw) >= 4 AND (' ' || l.w || ' ') LIKE ('% ' || topic_norm(kw) || ' %')
         ORDER BY length(kw) DESC, t.key LIMIT 1),
        'other')
$$;

CREATE OR REPLACE VIEW matrix_positions AS
    SELECT p.*, position_topic_key(p.topic_key, p.topic) AS matrix_topic_key, t.name AS matrix_topic
    FROM approved_company_positions p
    JOIN topics t ON t.key = position_topic_key(p.topic_key, p.topic);

GRANT SELECT ON matrix_positions TO market_agent, market_api;

CREATE TABLE IF NOT EXISTS consultation_respondents (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    found_at        timestamptz NOT NULL DEFAULT now(),
    consultation_id bigint NOT NULL REFERENCES consultations(id),
    source_id       bigint NOT NULL REFERENCES sources(id),     -- the page version the list was read from
    name            text NOT NULL,                              -- as the regulator wrote it
    company_id      bigint REFERENCES entities(id),             -- a tracked organisation with that name, if any
    quote           text NOT NULL,                              -- the respondents list, exact text of the page
    UNIQUE (consultation_id, source_id, name)
);
DROP TRIGGER IF EXISTS consultation_respondents_no_change ON consultation_respondents;
CREATE TRIGGER consultation_respondents_no_change BEFORE UPDATE OR DELETE ON consultation_respondents
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
GRANT SELECT, INSERT ON consultation_respondents TO market_agent;

-- Respondents of approved consultations, from the CURRENT page version, with the consultation's topics. The name is
-- matched to a graph organisation (organisation / TSO / regulator, by name or alias, case ignored) when it is read,
-- so a company added later is linked without rewriting rows. Unmatched names stay, with company_id NULL.
-- Rows that do not start with a capital or digit are not names (parser misses before the fix) and are left out.
CREATE OR REPLACE VIEW approved_consultation_respondents AS
    SELECT r.id, r.consultation_id, c.publisher, c.code, c.title, c.url, c.status, c.deadline, c.opened_at,
           r.name, m.id AS company_id, coalesce(e.name, r.name) AS company, r.quote, r.source_id,
           coalesce((SELECT array_agg(DISTINCT dt.topic_key) FROM approved_document_topics dt
                     WHERE dt.source_id = c.source_id AND dt.topic_key <> 'other'), '{}') AS topic_keys
    FROM consultation_respondents r
    JOIN approved_consultations c ON c.id = r.consultation_id AND c.source_id = r.source_id
    LEFT JOIN LATERAL (
        SELECT canonical_entity(x.id) AS id FROM (
            SELECT id FROM entities WHERE lower(name) = lower(r.name) AND kind IN ('organisation', 'tso', 'regulator')
            UNION ALL
            SELECT a.entity_id FROM entity_aliases a JOIN entities e2 ON e2.id = a.entity_id
            WHERE lower(a.alias) = lower(r.name) AND e2.kind IN ('organisation', 'tso', 'regulator')) x
        ORDER BY (x.id = r.company_id) DESC NULLS LAST LIMIT 1) m ON true
    LEFT JOIN entities e ON e.id = m.id
    WHERE r.name ~ '^[[:upper:][:digit:]]';

GRANT SELECT ON approved_consultation_respondents TO market_agent, market_api;
