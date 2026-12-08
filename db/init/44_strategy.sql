-- 44: Strategic Impact Intelligence. Turns the verified intel cards (every agent's output, cards.py) into business
-- intelligence for a TSO (Elia Group and peers): business impact areas, cross-source patterns, risks and opportunities,
-- recommendations per significant item, and an executive briefing.
--
-- What is what (every item says it, the web shows it):
--   facts        the cards themselves: verified by the agent that made them, each with its source        (verified)
--   links        why cards were grouped: shared topic / organisation / day, found by code               (inferred)
--   impact       which business areas a card touches: transparent keyword and topic rules, rule named   (inferred)
--   departments  generic TSO functions that usually own such an area; NOT Elia's org chart             (assumption)
--   narrative    'why it matters', 'what could happen next', 'what to look into': small model, checked:
--                cites the cards it rests on, no number that is not in them, cautious words            (prediction)
-- Nothing here estimates money: no euro exposure is computed or asked from the model.
--
--   strategy_runs        one row per run (python -m agent strategy run): cards read, items made, cost
--   strategy_items       risks / opportunities / patterns of one run, with their evidence (the cards, frozen as they
--                        were) and the rules that fired; the API shows the latest finished run
--   strategy_narratives  model text per evidence set (key = hash of the card ids): a later run with the same evidence
--                        reuses it, so nothing is paid twice

CREATE TABLE IF NOT EXISTS strategy_runs (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    cards_read  integer NOT NULL DEFAULT 0,
    items       integer NOT NULL DEFAULT 0,
    narratives  integer NOT NULL DEFAULT 0,      -- new model texts this run (reused ones are not counted)
    cost_usd    numeric(12, 6) NOT NULL DEFAULT 0,
    window_days integer NOT NULL,
    notes       jsonb NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS strategy_narratives (
    key          text PRIMARY KEY,               -- md5 of the sorted card ids + prompt version
    created_at   timestamptz NOT NULL DEFAULT now(),
    why          text,                           -- why it matters to a TSO like Elia (cautious, cited)
    next         text,                           -- what could happen next (cautious, cited)
    consider     jsonb NOT NULL DEFAULT '[]',    -- [{department, action}] things to look into, cited
    card_ids     text[] NOT NULL,
    status       text NOT NULL CHECK (status IN ('checked', 'rejected')),
    reason       text,                           -- why it was rejected, if it was
    model        text,
    tokens_in    integer,
    tokens_out   integer,
    cost_usd     numeric(12, 8)
);

CREATE TABLE IF NOT EXISTS strategy_items (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        bigint NOT NULL REFERENCES strategy_runs(id),
    kind          text NOT NULL CHECK (kind IN ('risk', 'opportunity', 'watch')),
    pattern       text NOT NULL,                 -- topic_cluster | company_cluster | same_day | single
    title         text NOT NULL,
    summary       text NOT NULL,                 -- what happened, built by code from the cards
    severity      text NOT NULL CHECK (severity IN ('high', 'medium', 'low')),
    confidence    text NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    horizon       text NOT NULL CHECK (horizon IN ('now', 'months', 'years')),
    score         numeric NOT NULL,
    impact        jsonb NOT NULL,                -- {area: [rule that fired, ...]}
    departments   text[] NOT NULL,
    topics        text[] NOT NULL DEFAULT '{}',
    company_ids   bigint[] NOT NULL DEFAULT '{}',
    evidence      jsonb NOT NULL,                -- the cards as they were: id, category, title, text, sources ...
    links         jsonb NOT NULL DEFAULT '[]',   -- why the cards are grouped (inferred, by code)
    rationale     jsonb NOT NULL DEFAULT '{}',   -- why this kind / severity / confidence / horizon (rules)
    narrative_key text REFERENCES strategy_narratives(key),
    first_seen    timestamptz,                   -- earliest card date
    last_seen     timestamptz,                   -- latest card date
    dedup_key     text NOT NULL,
    UNIQUE (run_id, dedup_key)
);
CREATE INDEX IF NOT EXISTS strategy_items_run ON strategy_items (run_id, score DESC);

DROP TRIGGER IF EXISTS strategy_items_no_change ON strategy_items;
CREATE TRIGGER strategy_items_no_change BEFORE UPDATE OR DELETE ON strategy_items
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

-- The latest finished run's items, with their narrative (only checked narratives are shown).
CREATE OR REPLACE VIEW current_strategy_items AS
    SELECT i.*, n.why, n.next, n.consider, n.model AS narrative_model
    FROM strategy_items i
    LEFT JOIN strategy_narratives n ON n.key = i.narrative_key AND n.status = 'checked'
    WHERE i.run_id = (SELECT max(id) FROM strategy_runs WHERE finished_at IS NOT NULL);

GRANT SELECT, INSERT, UPDATE ON strategy_runs TO market_agent;
GRANT SELECT, INSERT ON strategy_items, strategy_narratives TO market_agent;
GRANT SELECT ON strategy_runs, strategy_items, strategy_narratives, current_strategy_items TO market_api, market_agent;
