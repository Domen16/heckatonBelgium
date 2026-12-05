-- Migration 05: the approved-source registry (Domen's design).
-- Rule: nothing is collected unless a person approved the source. The DATABASE enforces
-- the rules below, so they hold no matter which program (collector, suggester, a human
-- in psql) touches the tables.
--
-- Who is acting: every change must say who does it, with
--   SET LOCAL app.actor = 'Domen';   SET LOCAL app.reason = 'why';   (inside a transaction)
-- There are no logins yet, so app.actor is a typed name, not a verified identity.

-- ------------------------------------------------------------ registry
CREATE TABLE IF NOT EXISTS source_registry (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             text NOT NULL UNIQUE,                    -- 'CREG publications (EN)'
    publisher        text NOT NULL,                           -- 'CREG'
    type             text NOT NULL CHECK (type IN ('rss','api_json','page_listing','sitemap','custom')),
    start_url        text NOT NULL,
    status           text NOT NULL DEFAULT 'proposed'
                     CHECK (status IN ('proposed','approved','rejected','disabled')),
    config           jsonb NOT NULL DEFAULT '{}',             -- per-type settings (selectors, paging, ...)
    allowed_domains  text[] NOT NULL,                         -- collector refuses any other host
    schedule         text NOT NULL DEFAULT 'manual'
                     CHECK (schedule IN ('hourly','daily','weekly','manual')),
    legal_notes      text,                                    -- why collecting this is okay
    terms_checked_on date,
    owner            text,                                    -- who is responsible
    max_items        int     NOT NULL DEFAULT 30 CHECK (max_items BETWEEN 1 AND 1000),
    min_interval_s   numeric NOT NULL DEFAULT 1.5 CHECK (min_interval_s >= 0.5),
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    -- the start URL itself must be on an allowed domain
    CONSTRAINT start_url_on_allowed_domain
        CHECK (substring(start_url FROM '^https?://([^/:]+)') = ANY (allowed_domains))
);

-- ------------------------------------------------------------ approval log (append-only)
CREATE TABLE IF NOT EXISTS source_approval_log (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id        bigint NOT NULL REFERENCES source_registry(id),
    old_status       text,                                    -- NULL = the row was just created
    new_status       text NOT NULL,
    actor            text NOT NULL,
    reason           text,
    at               timestamptz NOT NULL DEFAULT now(),
    config_snapshot  jsonb NOT NULL                           -- exactly what was approved/changed
);

-- ------------------------------------------------------------ collector runs
CREATE TABLE IF NOT EXISTS collector_runs (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id        bigint NOT NULL REFERENCES source_registry(id),
    started_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    status           text NOT NULL DEFAULT 'running' CHECK (status IN ('running','ok','error','refused')),
    items_new        int NOT NULL DEFAULT 0,
    items_unchanged  int NOT NULL DEFAULT 0,
    error            text
);

-- Provenance: which registry entry produced each fetched source document.
ALTER TABLE sources ADD COLUMN IF NOT EXISTS registry_id bigint REFERENCES source_registry(id);

-- ------------------------------------------------------------ rules (triggers)
-- Generic "never edit history" guard, same idea as on claims.
CREATE OR REPLACE FUNCTION append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP;
END $$;

DROP TRIGGER IF EXISTS approval_log_append_only ON source_approval_log;
CREATE TRIGGER approval_log_append_only BEFORE UPDATE OR DELETE ON source_approval_log
    FOR EACH ROW EXECUTE FUNCTION append_only();

-- What counts as "the thing that was approved". Changing any of these on an approved
-- source sends it back to 'proposed'. (owner / legal notes can change freely.)
CREATE OR REPLACE FUNCTION registry_approved_part(r source_registry) RETURNS jsonb
LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_object('type', r.type, 'start_url', r.start_url, 'config', r.config,
                              'allowed_domains', r.allowed_domains, 'schedule', r.schedule,
                              'max_items', r.max_items, 'min_interval_s', r.min_interval_s)
$$;

CREATE OR REPLACE FUNCTION registry_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    actor text := nullif(current_setting('app.actor', true), '');
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'sources are never deleted; set status to disabled or rejected';
    END IF;
    IF actor IS NULL THEN
        RAISE EXCEPTION 'say who you are first: SET LOCAL app.actor = ''your name''';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'proposed' THEN
            RAISE EXCEPTION 'a new source always starts as proposed (got %)', NEW.status;
        END IF;
        RETURN NEW;
    END IF;

    -- UPDATE: an approved source whose approved part changed needs approval again.
    IF OLD.status = 'approved' AND NEW.status = 'approved'
       AND registry_approved_part(NEW) IS DISTINCT FROM registry_approved_part(OLD) THEN
        NEW.status := 'proposed';
        RAISE NOTICE 'source % changed after approval -> back to proposed', NEW.name;
    END IF;

    IF NEW.status <> OLD.status AND NOT (
           (OLD.status = 'proposed' AND NEW.status IN ('approved','rejected'))
        OR (OLD.status = 'approved' AND NEW.status IN ('disabled','proposed'))
        OR (OLD.status = 'disabled' AND NEW.status IN ('approved','proposed'))
        OR (OLD.status = 'rejected' AND NEW.status = 'proposed')) THEN
        RAISE EXCEPTION 'status change % -> % is not allowed', OLD.status, NEW.status;
    END IF;

    NEW.updated_at := now();
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION registry_log() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' OR NEW.status IS DISTINCT FROM OLD.status
       OR registry_approved_part(NEW) IS DISTINCT FROM registry_approved_part(OLD) THEN
        INSERT INTO source_approval_log (source_id, old_status, new_status, actor, reason, config_snapshot)
        VALUES (NEW.id, CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END, NEW.status,
                current_setting('app.actor'), nullif(current_setting('app.reason', true), ''),
                registry_approved_part(NEW));
    END IF;
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS registry_guard ON source_registry;
CREATE TRIGGER registry_guard BEFORE INSERT OR UPDATE OR DELETE ON source_registry
    FOR EACH ROW EXECUTE FUNCTION registry_guard();
DROP TRIGGER IF EXISTS registry_log ON source_registry;
CREATE TRIGGER registry_log AFTER INSERT OR UPDATE ON source_registry
    FOR EACH ROW EXECUTE FUNCTION registry_log();
