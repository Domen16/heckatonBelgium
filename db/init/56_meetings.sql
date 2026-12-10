-- 56: Meetings for Key Account / Stakeholder Managers (Domen, 2026-12-10): one flow from "I meet ENGIE on Monday"
-- to a saved, checked brief, notes and follow-ups.
--   meetings        owner, company (a tracked organisation), date, topic
--   meeting_notes   notes and follow-ups (a follow-up can be ticked off; text is never rewritten)
--   meeting_briefs  (migration 24, append-only) gains: kind ('positions' = the Companies agent's briefing,
--                   'outlook' = Ask's meeting brief), the meeting it belongs to, and the full Ask result it showed.
-- Briefs are still written only by the agent role (it runs inside the API process as market_agent).
-- Safe to re-run.

CREATE TABLE IF NOT EXISTS meetings (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner       text NOT NULL REFERENCES app_users(username),
    company_id  bigint NOT NULL REFERENCES entities(id),
    meeting_on  date NOT NULL,
    topic       text CHECK (topic IS NULL OR length(topic) <= 200),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS meetings_owner_idx ON meetings (owner, meeting_on);

CREATE TABLE IF NOT EXISTS meeting_notes (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    meeting_id  bigint NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    kind        text NOT NULL CHECK (kind IN ('note', 'follow_up')),
    text        text NOT NULL CHECK (length(text) BETWEEN 1 AND 2000),
    done        boolean NOT NULL DEFAULT false,
    done_at     timestamptz,
    created_by  text NOT NULL REFERENCES app_users(username),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS meeting_notes_meeting_idx ON meeting_notes (meeting_id, id);

-- notes keep their words: only a follow-up's done flag may change
CREATE OR REPLACE FUNCTION meeting_notes_only_done() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.text IS DISTINCT FROM OLD.text OR NEW.kind IS DISTINCT FROM OLD.kind
       OR NEW.meeting_id IS DISTINCT FROM OLD.meeting_id OR NEW.created_by IS DISTINCT FROM OLD.created_by THEN
        RAISE EXCEPTION 'meeting notes are not rewritten: add a new note instead';
    END IF;
    NEW.done_at := CASE WHEN NEW.done THEN coalesce(OLD.done_at, now()) END;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS meeting_notes_only_done ON meeting_notes;
CREATE TRIGGER meeting_notes_only_done BEFORE UPDATE ON meeting_notes
    FOR EACH ROW EXECUTE FUNCTION meeting_notes_only_done();

ALTER TABLE meeting_briefs ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'positions'
    CHECK (kind IN ('positions', 'outlook'));
ALTER TABLE meeting_briefs ADD COLUMN IF NOT EXISTS meeting_id bigint REFERENCES meetings(id);
ALTER TABLE meeting_briefs ADD COLUMN IF NOT EXISTS result jsonb;      -- the Ask result as shown (outlook briefs)

GRANT SELECT, INSERT, DELETE ON meetings TO market_api;
GRANT SELECT, INSERT, UPDATE (done) ON meeting_notes TO market_api;
GRANT SELECT ON meetings TO market_agent;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_api, market_agent;

-- the grid event the meeting is about (e.g. Monday's price spike); the brief is written about this day
ALTER TABLE meetings ADD COLUMN IF NOT EXISTS event_day date;
-- the API writes the brief it got from Ask (it already writes Ask's other results); briefs stay append-only
GRANT INSERT ON meeting_briefs TO market_api;
