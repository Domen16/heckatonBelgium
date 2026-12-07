-- 42: the News agent. The week's news, grouped into stories and ranked for Elia; one checked line per top story.
--   ranking (rules, $0): Belgium / neighbours / EU named, tracked companies named, grid topics, regulator or EU
--     publisher, and how many publishers carry the story. The reasons are stored with the score, so "why it is
--     here" is always a rule a person can read, never a model's guess.
--   stories ($0): articles about the same event are grouped by the local embedding model on title + opening text
--     (site template removed): similarity >= 0.93, or >= 0.89 when the publishers differ.
--   brief (LLM): for each top story, the small model writes a headline and one "what happened" sentence with an
--     exact quote; code checks the quote and every number, then the verifier (gpt-5-mini) checks the meaning.

-- One row per story per ranking run (append-only; the latest run is the current ranking).
CREATE TABLE IF NOT EXISTS news_stories (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id           uuid NOT NULL,
    at               timestamptz NOT NULL DEFAULT now(),
    lead_source_id   bigint NOT NULL REFERENCES sources(id),   -- the member the brief is written from
    member_ids       bigint[] NOT NULL,
    publishers       text[] NOT NULL,
    first_published  timestamptz,
    last_published   timestamptz,
    score            int NOT NULL,
    reasons          text[] NOT NULL,
    regions          text[] NOT NULL DEFAULT '{}',
    company_ids      bigint[] NOT NULL DEFAULT '{}',
    topics           text[] NOT NULL DEFAULT '{}',
    rank             int NOT NULL,
    agent_version    int NOT NULL,
    UNIQUE (run_id, lead_source_id)
);
DROP TRIGGER IF EXISTS news_stories_no_change ON news_stories;
CREATE TRIGGER news_stories_no_change BEFORE UPDATE OR DELETE ON news_stories
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- The checked line for a story, written once per lead document and agent version.
CREATE TABLE IF NOT EXISTS news_briefs (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    source_id         bigint NOT NULL REFERENCES sources(id),
    chunk_id          bigint,
    headline          text NOT NULL,
    what              text NOT NULL,
    quote             text NOT NULL,
    verdict           text NOT NULL CHECK (verdict IN ('supported', 'partly', 'not_supported', 'quote_not_found',
                          'number_not_in_quote', 'not_verified')),
    verdict_reason    text,
    extractor_model   text,
    verifier_model    text,
    run_id            uuid,
    agent_version     int NOT NULL,
    dedup_key         text NOT NULL UNIQUE,
    supersedes        bigint UNIQUE REFERENCES news_briefs(id),
    correction_reason text,
    CHECK ((supersedes IS NULL) = (correction_reason IS NULL))
);
DROP TRIGGER IF EXISTS news_briefs_no_change ON news_briefs;
CREATE TRIGGER news_briefs_no_change BEFORE UPDATE OR DELETE ON news_briefs
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- The current top stories: the latest ranking run, each story with its brief when the NEWEST brief written for its
-- lead article (latest agent version, then latest) was verified; an older brief never stands in for a newer one that
-- failed. Lead document approved and current. A story without a verified brief still shows, with its title only.
CREATE OR REPLACE VIEW approved_news AS
    WITH latest AS (SELECT run_id FROM news_stories ORDER BY at DESC, id DESC LIMIT 1)
    SELECT st.id AS story_id, st.rank, st.score, st.reasons, st.regions, st.company_ids, st.topics,
           st.member_ids, st.publishers, st.first_published, st.last_published, st.lead_source_id,
           s.title AS lead_title, s.publisher AS lead_publisher, s.url AS lead_url, s.published_at AS lead_published,
           b.id AS brief_id, b.headline, b.what, b.quote, b.chunk_id, st.at AS ranked_at
    FROM news_stories st
    JOIN latest l ON l.run_id = st.run_id
    JOIN approved_sources s ON s.id = st.lead_source_id
    LEFT JOIN LATERAL (
        SELECT y.* FROM (
            SELECT x.* FROM news_briefs x
            WHERE x.source_id = st.lead_source_id
              AND NOT EXISTS (SELECT 1 FROM news_briefs n WHERE n.supersedes = x.id)
            ORDER BY x.agent_version DESC, x.at DESC, x.id DESC LIMIT 1) y
        WHERE y.verdict = 'supported') b ON true
    WHERE st.lead_source_id IN (SELECT id FROM current_document_sources);

INSERT INTO change_rules (name, params, description) VALUES
 ('news_story', '{"max_age_days":7,"min_score":6}',
  'A top news story for Elia with a verified one-line brief, ranked by rules (Belgium / neighbours named, tracked '
  'companies, grid topics, regulator publisher, number of publishers). Notable when it names Belgium or a tracked '
  'company; info otherwise. Once per story lead document.')
ON CONFLICT (name) DO NOTHING;

INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity)
VALUES ('news', 'Top news for Elia',
        'The week''s energy news grouped into stories and ranked for Elia, each with a checked one-line brief.',
        '{}', '{}', '{}', '{}', '{news_story}', '{}', 'info')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE verifier_log DROP CONSTRAINT IF EXISTS verifier_log_kind_check;
ALTER TABLE verifier_log ADD CONSTRAINT verifier_log_kind_check
    CHECK (kind IN ('ask', 'digest', 'trap', 'graph', 'position', 'meeting', 'topic', 'technology', 'financial',
                    'news'));

GRANT SELECT ON news_stories, news_briefs, approved_news TO market_agent, market_api;
GRANT INSERT ON news_stories, news_briefs TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
