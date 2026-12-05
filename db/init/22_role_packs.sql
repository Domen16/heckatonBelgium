-- 22: role starter packs. A new person picks (or is given) their job role and is useful on day one:
-- default watches, a digest in the style their job needs, 5 starter questions and a default channel.
-- They can change everything afterwards. Later the pack can be chosen from their AD/Entra group.

-- ---------------------------------------------------------------- more watch templates
INSERT INTO watch_templates (key, name, description, topics, publishers, products, regions, rules, overrides, min_severity) VALUES
 ('reg-affairs', 'Regulatory affairs default',
  'New and changed regulator documents, consultations, decisions and fines (verified graph facts).',
  '{consultation,decision,"network code",tariff,REMIT,balancing,methodology}', '{}', '{}', '{BE,EU}',
  '{new_document,document_version,graph_fact}', '{}', 'notable'),
 ('exec', 'Management default',
  'Only the major items: big price events, fines and major regulatory facts.',
  '{}', '{}', '{}', '{}', '{}', '{}', 'major'),
 ('trading', 'Trading desk default',
  'Price spikes, negative prices, extreme imbalances and revised values, as they happen. No documents.',
  '{}', '{}', '{}', '{BE}',
  '{price_spike,negative_price,imbalance_extreme,revision}', '{}', 'notable'),
 ('comms', 'Communications default',
  'Major market events and who said or decided what: material for briefings and press questions.',
  '{}', '{}', '{}', '{BE,EU}',
  '{price_spike,negative_price,graph_fact,new_document}', '{}', 'major')
ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, description = EXCLUDED.description, topics = EXCLUDED.topics,
    publishers = EXCLUDED.publishers, products = EXCLUDED.products, regions = EXCLUDED.regions,
    rules = EXCLUDED.rules, overrides = EXCLUDED.overrides, min_severity = EXCLUDED.min_severity;

-- ---------------------------------------------------------------- the packs
CREATE TABLE IF NOT EXISTS role_packs (
    key               text PRIMARY KEY,
    job_title         text NOT NULL,
    description       text NOT NULL,
    products          text[] NOT NULL DEFAULT '{}',
    regions           text[] NOT NULL DEFAULT '{}',
    watches           jsonb  NOT NULL,     -- [{"template","name","channel","timing"}]
    digest            jsonb  NOT NULL,     -- {"headlines": n, "period": daily|weekly, "style": "..."}
    starter_questions text[] NOT NULL,
    default_channel   text   NOT NULL DEFAULT 'feed'
        CHECK (default_channel IN ('feed', 'log', 'email', 'teams', 'whatsapp')),
    auth_group        text                 -- later: the AD/Entra group that selects this pack
);

INSERT INTO role_packs (key, job_title, description, products, regions, watches, digest, starter_questions, default_channel) VALUES
 ('afrr-po', 'aFRR product owner', 'Owns the aFRR product: prices, product rules, regulator documents.',
  '{aFRR,imbalance}', '{BE}',
  '[{"template":"afrr-po","name":"My aFRR watch","channel":"feed","timing":"instant"}]',
  '{"headlines":5,"period":"daily","style":"Lead with the numbers (price, time, date), then what it means for the aFRR product."}',
  '{"What was the highest imbalance price on 3 December 2026, and at what time?","Which documents concern aFRR?","What did ACER report about the E-Control REMIT fine?","What was the average imbalance price on 1 December 2026?","What is CREG''s balancing philosophy about?"}',
  'feed'),
 ('bsp-am', 'BSP account manager', 'Looks after balancing service providers: the events they will call about.',
  '{aFRR,mFRR,imbalance}', '{BE}',
  '[{"template":"bsp-am","name":"BSP client alerts","channel":"email","timing":"daily"}]',
  '{"headlines":5,"period":"daily","style":"Lead with the events a BSP will call about (negative prices, extreme imbalances, revisions), with times."}',
  '{"What was the lowest imbalance price between 30 November and 4 December 2026, and when?","What was the largest negative system imbalance between 30 November and 4 December 2026?","Which regulator fined a BSP, and for what?","Were any published values revised this week?","What was the imbalance price at 07:45 UTC on 3 December 2026?"}',
  'email'),
 ('analyst', 'Market analyst', 'Follows the whole market in detail.',
  '{imbalance,day-ahead}', '{BE,EU}',
  '[{"template":"analyst","name":"Everything notable","channel":"feed","timing":"daily"}]',
  '{"headlines":8,"period":"daily","style":"Detailed: every number with its time and unit; compare days where the items allow."}',
  '{"What was the average imbalance price on each day from 30 November to 4 December 2026?","What was the largest positive system imbalance this week, and when?","According to CREG, what record level did the Belgian day-ahead price reach on 24 June 2026?","How much did the EU spend on electricity support measures in 2025, according to ACER?","Which days had negative imbalance prices?"}',
  'feed'),
 ('reg-affairs', 'Regulatory affairs', 'Tracks regulators: consultations, decisions, methodologies, fines.',
  '{aFRR,mFRR,FCR,imbalance}', '{BE,EU}',
  '[{"template":"reg-affairs","name":"Regulator watch","channel":"email","timing":"weekly"}]',
  '{"headlines":5,"period":"weekly","style":"Lead with who decided, consulted on or fined what, and when; use the documents'' own words in short quotes."}',
  '{"What is ACER consulting stakeholders on, and until when can they respond?","Who was fined under REMIT, by whom, and how much?","What did CREG publish recently about balancing?","Which documents concern aFRR?","What does the Electricity Market Design reform ask ACER to do?"}',
  'email'),
 ('exec', 'Management', 'Needs the few things that matter, in plain words.',
  '{}', '{BE,EU}',
  '[{"template":"exec","name":"Major items only","channel":"email","timing":"weekly"}]',
  '{"headlines":3,"period":"weekly","style":"Plain words for a manager: no jargon, no codes, one short sentence per item, the business impact first."}',
  '{"What were the biggest imbalance price events this week?","Were there any regulatory fines in our market recently?","What is ACER consulting on right now?","What was the highest imbalance price this week?","What changed in the regulator documents we follow?"}',
  'email'),
 ('trading', 'Trading desk', 'Needs price events the moment they happen.',
  '{imbalance,day-ahead}', '{BE}',
  '[{"template":"trading","name":"Live price events","channel":"teams","timing":"instant"}]',
  '{"headlines":5,"period":"daily","style":"Numbers only: value, unit, quarter-hour (UTC). No interpretation beyond one short line."}',
  '{"What was the highest imbalance price on 3 December 2026, and at what time?","What was the imbalance price at 07:45 UTC on 3 December 2026?","What were the 5 lowest imbalance prices this week?","What was the largest negative system imbalance this week?","What was the average imbalance price yesterday?"}',
  'teams'),
 ('comms', 'Communications', 'Answers press and stakeholder questions; needs facts with sources.',
  '{}', '{BE,EU}',
  '[{"template":"comms","name":"Major events and statements","channel":"email","timing":"weekly"}]',
  '{"headlines":4,"period":"weekly","style":"Plain words a journalist could reuse: who, what, when, and the source, no jargon; never speculate on causes."}',
  '{"What were the biggest market events this week?","Who was fined under REMIT, by whom, and how much?","What record did the Belgian day-ahead price reach in June 2026, according to CREG?","What is ACER consulting on right now?","Why did the imbalance price spike on 3 December 2026?"}',
  'email')
ON CONFLICT (key) DO UPDATE SET job_title = EXCLUDED.job_title, description = EXCLUDED.description,
    products = EXCLUDED.products, regions = EXCLUDED.regions, watches = EXCLUDED.watches, digest = EXCLUDED.digest,
    starter_questions = EXCLUDED.starter_questions, default_channel = EXCLUDED.default_channel;

ALTER TABLE app_users ADD COLUMN IF NOT EXISTS role_pack text REFERENCES role_packs(key);
UPDATE app_users SET role_pack = 'afrr-po' WHERE username = 'ana' AND role_pack IS NULL;
UPDATE app_users SET role_pack = 'bsp-am' WHERE username = 'bram' AND role_pack IS NULL;
UPDATE app_users SET role_pack = 'analyst' WHERE username = 'chloe' AND role_pack IS NULL;

-- ---------------------------------------------------------------- onboarding: one function for CLI and API
-- Creates the user (if new) with the pack's job, products and regions, and the pack's watches (skipping a
-- watch the person already has by name). Only someone with manage_users may do it, and a pack never grants
-- admin. Every onboarding is logged.
CREATE TABLE IF NOT EXISTS user_onboarding_log (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at        timestamptz NOT NULL DEFAULT now(),
    by_user   text NOT NULL,
    username  text NOT NULL,
    pack      text NOT NULL,
    created   boolean NOT NULL,
    watches   bigint[] NOT NULL DEFAULT '{}'
);

CREATE OR REPLACE FUNCTION onboard_user(p_by text, p_username text, p_display text, p_pack text,
                                        p_access text DEFAULT 'viewer')
RETURNS TABLE (username text, created boolean, watch_ids bigint[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    pk role_packs%ROWTYPE;
    w jsonb;
    t watch_templates%ROWTYPE;
    is_new boolean := false;
    ids bigint[] := '{}';
    new_id bigint;
    u text := lower(trim(p_username));
BEGIN
    IF NOT user_can(p_by, 'manage_users') THEN
        RAISE EXCEPTION '% may not onboard users (needs manage_users)', p_by;
    END IF;
    IF p_access NOT IN ('viewer', 'proposer', 'approver') THEN
        RAISE EXCEPTION 'access must be viewer, proposer or approver (admins are made by hand)';
    END IF;
    IF u !~ '^[a-z][a-z0-9._-]{1,30}$' THEN
        RAISE EXCEPTION 'username must be 2-31 characters: lowercase letters, digits, . _ -';
    END IF;
    SELECT * INTO pk FROM role_packs WHERE key = p_pack;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'no role pack %', p_pack;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app_users a WHERE a.username = u) THEN
        INSERT INTO app_users (username, display_name, role, job_title, products, regions, role_pack)
        VALUES (u, coalesce(nullif(p_display, ''), u), p_access, pk.job_title, pk.products, pk.regions, pk.key);
        is_new := true;
    ELSE
        UPDATE app_users a SET role_pack = pk.key, job_title = coalesce(a.job_title, pk.job_title)
        WHERE a.username = u;
    END IF;
    FOR w IN SELECT * FROM jsonb_array_elements(pk.watches) LOOP
        CONTINUE WHEN EXISTS (SELECT 1 FROM watches x WHERE x.owner = u AND x.name = w->>'name' AND x.active);
        SELECT * INTO t FROM watch_templates WHERE key = w->>'template';
        INSERT INTO watches (owner, name, template, topics, publishers, products, regions, rules, overrides,
                             min_severity, channel, timing)
        VALUES (u, w->>'name', t.key, t.topics, t.publishers, t.products, t.regions, t.rules, t.overrides,
                t.min_severity, coalesce(w->>'channel', pk.default_channel), coalesce(w->>'timing', 'daily'))
        RETURNING id INTO new_id;
        ids := ids || new_id;
    END LOOP;
    INSERT INTO user_onboarding_log (by_user, username, pack, created, watches) VALUES (lower(p_by), u, pk.key, is_new, ids);
    RETURN QUERY SELECT u, is_new, ids;
END $$;

REVOKE ALL ON FUNCTION onboard_user(text, text, text, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION onboard_user(text, text, text, text, text) TO market_api;
GRANT SELECT ON role_packs, user_onboarding_log TO market_api, market_agent;
GRANT SELECT (role_pack) ON app_users TO market_api, market_agent;

-- Demo people for the new packs (demo accounts, identity not verified), onboarded by the admin account.
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT * FROM (VALUES ('rita', 'Rita', 'reg-affairs'), ('marc', 'Marc', 'exec'),
                                   ('tom', 'Tom', 'trading'), ('cora', 'Cora', 'comms')) AS v(u, d, p) LOOP
        IF NOT EXISTS (SELECT 1 FROM app_users WHERE username = r.u) THEN
            PERFORM onboard_user('admin', r.u, r.d, r.p);
        END IF;
    END LOOP;
END $$;
