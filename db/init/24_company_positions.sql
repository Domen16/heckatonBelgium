-- 24: company sources, positions and pre-meeting briefings. Companies only: never people.
--
-- Flow: a user adds a company and its own links (portal, news, press, consultation answers, position papers).
--   1. each link goes through the onboarding check and lands as a PROPOSED registry source, tied to the company
--      here (company_sources); someone else approves it (four-eyes, enforced by the registry trigger)
--   2. the normal collector fetches approved sources (documents keep registry_id, so we know whose they are)
--   3. the positions agent reads those documents: company, topic, stance, exact quote, date, source;
--      the quote must be in the text (code) and the verifier must agree (gpt-5-mini); only then is it visible
--   4. a pre-meeting briefing per company + meeting topic, every sentence citation-checked

-- Which registry sources belong to which company (insert-only: a link is ended by a new row with active=false).
CREATE TABLE IF NOT EXISTS company_sources (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at           timestamptz NOT NULL DEFAULT now(),
    company_id   bigint NOT NULL REFERENCES entities(id),
    registry_id  bigint NOT NULL REFERENCES source_registry(id),
    kind         text NOT NULL CHECK (kind IN ('portal', 'news', 'press', 'consultation', 'positions')),
    active       boolean NOT NULL DEFAULT true,
    added_by     text NOT NULL,
    note         text
);
DROP TRIGGER IF EXISTS company_sources_no_change ON company_sources;
CREATE TRIGGER company_sources_no_change BEFORE UPDATE OR DELETE ON company_sources
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE OR REPLACE VIEW current_company_sources AS
    SELECT * FROM (SELECT DISTINCT ON (company_id, registry_id) * FROM company_sources
                   ORDER BY company_id, registry_id, id DESC) x
    WHERE active;

-- The same links with their registry status (the agent and API roles may not read the registry table itself).
CREATE OR REPLACE VIEW company_source_links AS
    SELECT l.id, l.at, l.company_id, l.registry_id, l.kind, l.added_by, r.name, r.publisher, r.type, r.start_url,
           r.status, (SELECT count(*) FROM sources s WHERE s.registry_id = r.id) AS documents
    FROM current_company_sources l JOIN source_registry r ON r.id = l.registry_id;

-- Positions: what a company says it wants, opposes or worries about, in its own published words.
CREATE TABLE IF NOT EXISTS positions (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at              timestamptz NOT NULL DEFAULT now(),
    company_id      bigint NOT NULL REFERENCES entities(id),
    topic           text NOT NULL,                  -- short, e.g. 'aFRR', 'demand-side flexibility', 'cybersecurity'
    stance          text NOT NULL CHECK (stance IN ('supports', 'opposes', 'asks_for', 'concerned', 'neutral')),
    statement       text NOT NULL,                  -- one plain sentence: "smartEn asks for ..."
    quote           text NOT NULL,                  -- exact words from the document
    source_id       bigint NOT NULL REFERENCES sources(id),
    chunk_id        bigint,
    published_at    timestamptz,
    verdict         text NOT NULL CHECK (verdict IN ('supported', 'partially_supported', 'unsupported',
                                                     'contradicted', 'quote_not_found', 'by_code')),
    verdict_reason  text,
    extractor_model text,
    verifier_model  text,
    run_id          uuid,
    dedup_key       text NOT NULL UNIQUE
);
DROP TRIGGER IF EXISTS positions_no_change ON positions;
CREATE TRIGGER positions_no_change BEFORE UPDATE OR DELETE ON positions
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Visible positions: verified, from an approved source, about a tracked (not flagged) company.
CREATE OR REPLACE VIEW approved_positions AS
    SELECT p.id, p.at, canonical_entity(p.company_id) AS company_id, e.name AS company, p.topic, p.stance,
           p.statement, p.quote, p.source_id, s.publisher, s.title, s.url, coalesce(p.published_at, s.published_at)
           AS published_at, s.fetched_at AS learned_at, p.verdict, p.verdict_reason, p.chunk_id
    FROM positions p
    JOIN approved_sources s ON s.id = p.source_id
    JOIN entities e ON e.id = canonical_entity(p.company_id)
    WHERE p.verdict = 'supported'
      AND NOT EXISTS (SELECT 1 FROM flagged_entities f WHERE f.entity_id = canonical_entity(p.company_id));

-- Pre-meeting briefings (kept: what the user was told, with what was removed by the checks).
CREATE TABLE IF NOT EXISTS meeting_briefs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    owner       text NOT NULL,
    company_id  bigint NOT NULL REFERENCES entities(id),
    topic       text,
    markdown    text NOT NULL,
    sentences   jsonb NOT NULL DEFAULT '[]',
    dropped     jsonb NOT NULL DEFAULT '[]',
    cost_usd    numeric NOT NULL DEFAULT 0
);
DROP TRIGGER IF EXISTS meeting_briefs_no_change ON meeting_briefs;
CREATE TRIGGER meeting_briefs_no_change BEFORE UPDATE OR DELETE ON meeting_briefs
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Adding a company someone wants to follow (not yet in the graph): needs 'propose'. Typed by a person (review).
CREATE OR REPLACE FUNCTION add_company(p_by text, p_name text, p_country text DEFAULT NULL,
                                       p_description text DEFAULT NULL)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE eid bigint;
BEGIN
    IF NOT user_can(p_by, 'propose') THEN
        RAISE EXCEPTION '% may not add companies (needs the propose permission)', p_by;
    END IF;
    IF p_name ~* '\m(mr|mrs|ms|dr)\.?\s' THEN
        RAISE EXCEPTION 'companies only: "%" looks like a person', p_name;
    END IF;
    SELECT canonical_entity(e.id) INTO eid FROM entities e
     WHERE e.kind IN ('organisation', 'tso', 'regulator') AND lower(e.name) = lower(p_name) LIMIT 1;
    IF eid IS NULL THEN
        SELECT canonical_entity(a.entity_id) INTO eid FROM entity_aliases a WHERE lower(a.alias) = lower(p_name) LIMIT 1;
    END IF;
    IF eid IS NULL THEN
        INSERT INTO entities (kind, name, country, description, created_by)
        VALUES ('organisation', p_name, p_country, p_description, p_by) RETURNING id INTO eid;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM current_org_types WHERE entity_id = eid AND org_type IN ('company', 'public_body')) THEN
        INSERT INTO org_types (entity_id, org_type, method, actor, reason)
        VALUES (eid, 'company', 'review', p_by, 'added by a user to follow its positions');
    END IF;
    RETURN eid;
END $$;

-- Tie a (proposed or approved) registry source to a company. Needs 'onboard' (the onboarding agent ran first).
CREATE OR REPLACE FUNCTION link_company_source(p_by text, p_company bigint, p_registry bigint, p_kind text,
                                               p_note text DEFAULT NULL)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE lid bigint;
BEGIN
    IF NOT user_can(p_by, 'onboard') THEN
        RAISE EXCEPTION '% may not link sources (needs the onboard permission)', p_by;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM companies WHERE id = p_company) THEN
        RAISE EXCEPTION 'bubble % is not a tracked company', p_company;
    END IF;
    SELECT id INTO lid FROM current_company_sources WHERE company_id = p_company AND registry_id = p_registry;
    IF lid IS NULL THEN
        INSERT INTO company_sources (company_id, registry_id, kind, added_by, note)
        VALUES (p_company, p_registry, p_kind, p_by, p_note) RETURNING id INTO lid;
    END IF;
    RETURN lid;
END $$;

ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check
    CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic'));   -- 27 adds 'topic'

GRANT SELECT ON company_sources, current_company_sources, company_source_links, positions, approved_positions, meeting_briefs
    TO market_agent, market_api;
GRANT INSERT ON positions, meeting_briefs TO market_agent;
GRANT EXECUTE ON FUNCTION add_company(text, text, text, text), link_company_source(text, bigint, bigint, text, text)
    TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
