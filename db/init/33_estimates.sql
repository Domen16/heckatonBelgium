-- 33: "What this may mean for Elia": a short interpretation by the small model, ALWAYS labelled as an estimate.
-- One model call per digest (or per summary refresh). It must cite the verified cards it rests on; code checks
-- that every cited card exists and that every number in it appears in those cards, else nothing is stored.
-- Append-only.
CREATE TABLE IF NOT EXISTS intel_estimates (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    scope       text NOT NULL CHECK (scope IN ('summary', 'digest')),
    digest_id   bigint REFERENCES digests(id),
    owner       text,
    status      text NOT NULL DEFAULT 'estimate' CHECK (status = 'estimate'),   -- never a fact
    text        text NOT NULL,
    card_ids    text[] NOT NULL CHECK (cardinality(card_ids) >= 1),          -- the verified cards it rests on
    cards       jsonb NOT NULL DEFAULT '[]',                                 -- their titles and sources, as shown
    model       text NOT NULL,
    tokens_in   int, tokens_out int, cost_usd numeric
);
DROP TRIGGER IF EXISTS intel_estimates_no_change ON intel_estimates;
CREATE TRIGGER intel_estimates_no_change BEFORE UPDATE OR DELETE ON intel_estimates
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

GRANT SELECT, INSERT ON intel_estimates TO market_agent, market_api;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_class WHERE relname = 'intel_estimates_id_seq') THEN
        GRANT USAGE ON SEQUENCE intel_estimates_id_seq TO market_agent, market_api;
    END IF;
END $$;
