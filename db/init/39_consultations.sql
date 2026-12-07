-- 39: public consultations (adapter 'consultations': CREG and ACER) with their deadline and status.
--   consultations           one row per consultation, CURRENT status and deadline (each page version is kept in
--                           sources as a 'consultation' document; source_id points to the latest)
--   approved_consultations  only consultations whose registry source is approved now (what the agent reads)
--   change rules            consultation_open: a new open consultation; consultation_deadline: an open
--                           consultation closing within days_before days
CREATE TABLE IF NOT EXISTS consultations (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    registry_id  bigint NOT NULL REFERENCES source_registry(id),
    publisher    text NOT NULL,
    code         text,
    title        text NOT NULL,
    url          text NOT NULL UNIQUE,
    language     text,
    status       text NOT NULL CHECK (status IN ('open', 'closed', 'unknown')),
    opened_at    timestamptz,
    deadline     timestamptz,
    published_at timestamptz,
    policy_area  text,
    source_id    bigint REFERENCES sources(id),
    first_seen   timestamptz NOT NULL DEFAULT now(),
    last_seen    timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS consultations_deadline ON consultations (deadline);

CREATE OR REPLACE VIEW approved_consultations AS
    SELECT c.* FROM consultations c JOIN source_registry r ON r.id = c.registry_id WHERE r.status = 'approved';

GRANT SELECT ON approved_consultations TO market_agent, market_api;

INSERT INTO change_rules (name, params, description) VALUES
 ('consultation_open', '{"max_age_days":30}',
  'A new public consultation is open (CREG, ACER): who consults, on what, until when.'),
 ('consultation_deadline', '{"days_before":14}',
  'An open public consultation closes within days_before days.')
ON CONFLICT (name) DO NOTHING;

-- Watches that follow regulator documents or deadlines also get the consultation rules.
UPDATE watches SET rules = rules || ARRAY['consultation_open', 'consultation_deadline']
WHERE rules && ARRAY['new_document', 'topic_deadline'] AND NOT 'consultation_open' = ANY(rules);
