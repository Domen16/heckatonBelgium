-- Migration 19: the resolver agent (Domen, 2026-12-05: "lets finish the resolver").
--
-- One thing, one bubble: "BSP" = "balancing service provider", "Commission de Régulation ..." = CREG.
-- Nothing is overwritten. A merge is a ROW in entity_merges (who, what, why, how sure). Undoing it is a
-- NEW row that points to the merge it undoes. The graph reads every entity through canonical_entity().
--
-- Certain matches (same name after normalising, acronym, bracket form) may be merged by the agent itself.
-- Uncertain matches go to a review queue: a person with the 'approve' permission accepts or rejects them.
-- The LLM only writes a suggestion next to a queued pair; it never merges anything.

CREATE TABLE IF NOT EXISTS entity_merges (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    actor      text NOT NULL,                 -- 'resolver-agent' or the approver's username
    action     text NOT NULL CHECK (action IN ('merge', 'undo')),
    from_id    bigint NOT NULL REFERENCES entities(id),   -- the bubble that disappears into ...
    into_id    bigint NOT NULL REFERENCES entities(id),   -- ... this one
    method     text NOT NULL,                 -- normalised | acronym | bracket | review
    score      numeric(4, 3),
    reason     text NOT NULL,
    undoes     bigint UNIQUE REFERENCES entity_merges(id),
    proposal_id bigint,
    CHECK (from_id <> into_id),
    CHECK ((action = 'undo') = (undoes IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS resolver_proposals (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at    timestamptz NOT NULL DEFAULT now(),
    entity_a      bigint NOT NULL REFERENCES entities(id),   -- would disappear into ...
    entity_b      bigint NOT NULL REFERENCES entities(id),   -- ... this one
    score         numeric(4, 3) NOT NULL,
    method        text NOT NULL,              -- spelling | words | kind
    evidence      text NOT NULL,              -- why the code thinks they may be the same
    pair_key      text NOT NULL UNIQUE        -- 'smaller id:larger id': a pair is proposed once
);
DROP VIEW IF EXISTS resolver_queue;          -- recreated below, without the columns dropped here
ALTER TABLE resolver_proposals DROP COLUMN IF EXISTS llm_suggestion;
ALTER TABLE resolver_proposals DROP COLUMN IF EXISTS llm_reason;
ALTER TABLE resolver_proposals DROP COLUMN IF EXISTS llm_model;

-- The LLM's advice next to a queued pair. Advice only: it never merges.
CREATE TABLE IF NOT EXISTS resolver_suggestions (
    proposal_id  bigint PRIMARY KEY REFERENCES resolver_proposals(id),
    at           timestamptz NOT NULL DEFAULT now(),
    suggestion   text NOT NULL CHECK (suggestion IN ('same', 'different', 'unsure')),
    reason       text,
    model        text NOT NULL
);
DROP TRIGGER IF EXISTS resolver_suggestions_no_change ON resolver_suggestions;
CREATE TRIGGER resolver_suggestions_no_change BEFORE UPDATE OR DELETE ON resolver_suggestions
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
GRANT SELECT, INSERT ON resolver_suggestions TO market_agent;
GRANT SELECT ON resolver_suggestions TO market_api;

CREATE TABLE IF NOT EXISTS resolver_decisions (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proposal_id  bigint NOT NULL UNIQUE REFERENCES resolver_proposals(id),
    at           timestamptz NOT NULL DEFAULT now(),
    actor        text NOT NULL,
    decision     text NOT NULL CHECK (decision IN ('accept', 'reject')),
    reason       text NOT NULL
);

-- Append-only, like everything else here.
DROP TRIGGER IF EXISTS entity_merges_no_change ON entity_merges;
CREATE TRIGGER entity_merges_no_change BEFORE UPDATE OR DELETE ON entity_merges
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
DROP TRIGGER IF EXISTS resolver_proposals_no_change ON resolver_proposals;
CREATE TRIGGER resolver_proposals_no_change BEFORE UPDATE OR DELETE ON resolver_proposals
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();
DROP TRIGGER IF EXISTS resolver_decisions_no_change ON resolver_decisions;
CREATE TRIGGER resolver_decisions_no_change BEFORE UPDATE OR DELETE ON resolver_decisions
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- Who may merge: the agent only for certain matches; anything else needs the 'approve' permission.
CREATE OR REPLACE FUNCTION resolver_check_actor() RETURNS trigger LANGUAGE plpgsql
    SECURITY DEFINER SET search_path = public AS $$   -- reads role_permissions, which the logins cannot
BEGIN
    IF NEW.actor = 'resolver-agent' THEN
        IF TG_TABLE_NAME = 'entity_merges' THEN
            IF NEW.action = 'merge' AND NEW.method IN ('normalised', 'acronym', 'bracket') THEN
                RETURN NEW;
            END IF;
        END IF;
        RAISE EXCEPTION 'the resolver agent may only merge certain matches (normalised, acronym, bracket); '
                        'everything else needs a person with the approve permission';
    END IF;
    IF NOT user_can(NEW.actor, 'approve') THEN
        RAISE EXCEPTION '% may not decide merges: that needs an approver', NEW.actor;
    END IF;
    IF NEW.actor <> lower(coalesce(nullif(current_setting('app.actor', true), ''), '')) THEN
        RAISE EXCEPTION 'actor % does not match the logged-in user (app.actor)', NEW.actor;
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS entity_merges_actor ON entity_merges;
CREATE TRIGGER entity_merges_actor BEFORE INSERT ON entity_merges
    FOR EACH ROW EXECUTE FUNCTION resolver_check_actor();
DROP TRIGGER IF EXISTS resolver_decisions_actor ON resolver_decisions;
CREATE TRIGGER resolver_decisions_actor BEFORE INSERT ON resolver_decisions
    FOR EACH ROW EXECUTE FUNCTION resolver_check_actor();

-- Merges that are in force: not undone.
CREATE OR REPLACE VIEW active_merges AS
    SELECT m.* FROM entity_merges m
    WHERE m.action = 'merge' AND NOT EXISTS (SELECT 1 FROM entity_merges u WHERE u.undoes = m.id);

-- The bubble an entity belongs to now (follows chains: A -> B -> C).
CREATE OR REPLACE FUNCTION canonical_entity(p_id bigint) RETURNS bigint LANGUAGE plpgsql STABLE AS $$
DECLARE
    cur bigint := p_id;
    nxt bigint;
BEGIN
    FOR i IN 1..20 LOOP
        SELECT into_id INTO nxt FROM active_merges WHERE from_id = cur ORDER BY id DESC LIMIT 1;
        EXIT WHEN nxt IS NULL;
        cur := nxt;
    END LOOP;
    RETURN cur;
END $$;

-- The graph as people see it: verified lines, both ends replaced by their current bubble.
CREATE OR REPLACE VIEW graph_lines AS
    SELECT r.*, canonical_entity(r.subject_id) AS subject_cid, canonical_entity(r.object_id) AS object_cid
    FROM approved_relations r;

-- Open queue: proposals nobody decided yet, whose two bubbles are still separate.
CREATE OR REPLACE VIEW resolver_queue AS
    SELECT p.* FROM resolver_proposals p
    WHERE NOT EXISTS (SELECT 1 FROM resolver_decisions d WHERE d.proposal_id = p.id)
      AND canonical_entity(p.entity_a) <> canonical_entity(p.entity_b);

GRANT SELECT, INSERT ON entity_merges, resolver_proposals, resolver_decisions TO market_agent, market_api;
GRANT SELECT ON active_merges, graph_lines, resolver_queue TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;

-- More names in French and Dutch for the bubbles we know.
INSERT INTO entity_aliases (alias_norm, alias, entity_id)
SELECT a.norm, a.alias, e.id FROM (VALUES
  ('commission europeenne', 'Commission européenne', 'regulator', 'European Commission'),
  ('europese commissie', 'Europese Commissie', 'regulator', 'European Commission'),
  ('agence de l union europeenne pour la cooperation des regulateurs de l energie',
   'Agence de l''Union européenne pour la coopération des régulateurs de l''énergie', 'regulator', 'ACER'),
  ('agentschap van de europese unie voor de samenwerking tussen energieregulators',
   'Agentschap van de Europese Unie voor de samenwerking tussen energieregulators', 'regulator', 'ACER'),
  ('reserve de restauration de la frequence automatique', 'réserve de restauration de la fréquence automatique', 'product', 'aFRR'),
  ('reserve de stabilisation de la frequence', 'réserve de stabilisation de la fréquence', 'product', 'FCR'),
  ('desequilibre', 'déséquilibre', 'product', 'imbalance'),
  ('onbalans', 'onbalans', 'product', 'imbalance'),
  ('day ahead markt', 'day-ahead markt', 'product', 'day-ahead'),
  ('balancing service provider', 'balancing service provider', 'organisation', 'balancing service provider')
) AS a(norm, alias, kind, name)
JOIN entities e ON e.kind = a.kind AND e.name = a.name
ON CONFLICT DO NOTHING;

-- Not a thing: names that are values ("€150,000", "0.49 GW", "July 2027", "8 countries") are flagged by the
-- resolver and leave the graph; the amount belongs in a line's detail, not in a bubble. Append-only;
-- a flag is lifted by a new row with lifted = true.
CREATE TABLE IF NOT EXISTS entity_flags (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    entity_id  bigint NOT NULL REFERENCES entities(id),
    flag       text NOT NULL CHECK (flag IN ('not_an_entity')),
    lifted     boolean NOT NULL DEFAULT false,
    actor      text NOT NULL,
    reason     text NOT NULL
);
DROP TRIGGER IF EXISTS entity_flags_no_change ON entity_flags;
CREATE TRIGGER entity_flags_no_change BEFORE UPDATE OR DELETE ON entity_flags
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE OR REPLACE VIEW flagged_entities AS
    SELECT DISTINCT ON (entity_id) entity_id, flag, actor, reason, at FROM entity_flags
    ORDER BY entity_id, id DESC;

CREATE OR REPLACE VIEW graph_lines AS
    SELECT r.*, canonical_entity(r.subject_id) AS subject_cid, canonical_entity(r.object_id) AS object_cid
    FROM approved_relations r
    WHERE NOT EXISTS (SELECT 1 FROM entity_flags f WHERE f.entity_id IN (r.subject_id, r.object_id)
                        AND f.id = (SELECT max(id) FROM entity_flags x WHERE x.entity_id = f.entity_id)
                        AND NOT f.lifted);

GRANT SELECT, INSERT ON entity_flags TO market_agent, market_api;
GRANT SELECT ON flagged_entities, graph_lines TO market_agent, market_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_agent, market_api;
