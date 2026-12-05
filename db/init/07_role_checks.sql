-- Migration 07 (platform step 2): the registry rules now check WHO is acting.
--   - the actor must be a known, active user (app_users)
--   - proposing or editing a source needs the 'propose' permission
--   - approving, rejecting or disabling needs 'approve'
--   - FOUR-EYES: you cannot approve a source you proposed or last changed yourself
-- Same trigger as migration 05, extended; everything else (allowed moves,
-- re-approval after a config change, no deletes) stays as it was.

CREATE OR REPLACE FUNCTION registry_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    actor     text := lower(nullif(current_setting('app.actor', true), ''));
    proposer  text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'sources are never deleted; set status to disabled or rejected';
    END IF;
    IF actor IS NULL THEN
        RAISE EXCEPTION 'say who you are first: SET LOCAL app.actor = ''your username''';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app_users WHERE username = actor AND active) THEN
        RAISE EXCEPTION 'unknown or inactive user "%"', actor;
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NOT user_can(actor, 'propose') THEN
            RAISE EXCEPTION '% (role %) may not propose sources', actor,
                (SELECT role FROM app_users WHERE username = actor);
        END IF;
        IF NEW.status <> 'proposed' THEN
            RAISE EXCEPTION 'a new source always starts as proposed (got %)', NEW.status;
        END IF;
        RETURN NEW;
    END IF;

    -- UPDATE ---------------------------------------------------------------
    -- any edit of the row's content needs 'propose'
    IF (to_jsonb(NEW) - 'status' - 'updated_at') IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'updated_at')
       AND NOT user_can(actor, 'propose') THEN
        RAISE EXCEPTION '% (role %) may not edit sources', actor,
            (SELECT role FROM app_users WHERE username = actor);
    END IF;

    -- an approved source whose approved part changed needs approval again
    IF OLD.status = 'approved' AND NEW.status = 'approved'
       AND registry_approved_part(NEW) IS DISTINCT FROM registry_approved_part(OLD) THEN
        NEW.status := 'proposed';
        RAISE NOTICE 'source % changed after approval -> back to proposed', NEW.name;
    END IF;

    IF NEW.status <> OLD.status THEN
        IF NOT (   (OLD.status = 'proposed' AND NEW.status IN ('approved','rejected'))
                OR (OLD.status = 'approved' AND NEW.status IN ('disabled','proposed'))
                OR (OLD.status = 'disabled' AND NEW.status IN ('approved','proposed'))
                OR (OLD.status = 'rejected' AND NEW.status = 'proposed')) THEN
            RAISE EXCEPTION 'status change % -> % is not allowed', OLD.status, NEW.status;
        END IF;

        IF NEW.status IN ('approved','rejected','disabled') AND NOT user_can(actor, 'approve') THEN
            RAISE EXCEPTION '% (role %) may not % sources: that needs an approver', actor,
                (SELECT role FROM app_users WHERE username = actor),
                CASE NEW.status WHEN 'approved' THEN 'approve' WHEN 'rejected' THEN 'reject' ELSE 'disable' END;
        END IF;
        IF NEW.status = 'proposed' AND NOT user_can(actor, 'propose') THEN
            RAISE EXCEPTION '% may not reopen sources', actor;
        END IF;

        -- four-eyes: whoever last put it into 'proposed' may not approve it
        IF NEW.status = 'approved' THEN
            SELECT l.actor INTO proposer FROM source_approval_log l
            WHERE l.source_id = NEW.id AND l.new_status = 'proposed'
            ORDER BY l.id DESC LIMIT 1;
            IF lower(proposer) = actor THEN
                RAISE EXCEPTION 'four-eyes rule: % proposed this source, so someone else must approve it', actor;
            END IF;
        END IF;
    END IF;

    NEW.updated_at := now();
    RETURN NEW;
END $$;

-- log the normalised (lower-case) username
CREATE OR REPLACE FUNCTION registry_log() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' OR NEW.status IS DISTINCT FROM OLD.status
       OR registry_approved_part(NEW) IS DISTINCT FROM registry_approved_part(OLD) THEN
        INSERT INTO source_approval_log (source_id, old_status, new_status, actor, reason, config_snapshot)
        VALUES (NEW.id, CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END, NEW.status,
                lower(current_setting('app.actor')), nullif(current_setting('app.reason', true), ''),
                registry_approved_part(NEW));
    END IF;
    RETURN NULL;
END $$;
