-- 35: tighter TED scope (grid only) and one row per tender (corrected notices merged). Plain code, $0.
--   procurement_scope       append-only decisions: is a notice about the grid? (in_scope, reason, rule version).
--                           Written by `collector ted scope` (code in collector/ted.py: scope()). Nothing is deleted:
--                           an out-of-scope notice stays stored and searchable, it only leaves cards and alerts.
--   current_procurement_notices
--                           approved, in-scope notices, newest version only. TED publishes a correction or a
--                           re-publication as a NEW notice; the versions of one tender are grouped by buyer + title
--                           + stage (call or award). `first_notice_id` is the oldest version (stable alert key),
--                           `versions` / `version_ids` say what was merged.

CREATE TABLE IF NOT EXISTS procurement_scope (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    notice_id   text NOT NULL REFERENCES procurement_notices(notice_id),
    rule        text NOT NULL,                       -- rule version, e.g. grid-v1
    in_scope    boolean NOT NULL,
    reason      text NOT NULL,
    decided_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (notice_id, rule)
);
DROP TRIGGER IF EXISTS procurement_scope_no_change ON procurement_scope;
CREATE TRIGGER procurement_scope_no_change BEFORE UPDATE OR DELETE ON procurement_scope
    FOR EACH ROW EXECUTE FUNCTION graph_append_only();

CREATE OR REPLACE VIEW current_procurement_notices AS
    WITH s AS (
        SELECT DISTINCT ON (notice_id) notice_id, in_scope, reason, rule
        FROM procurement_scope ORDER BY notice_id, decided_at DESC, id DESC),
    g AS (
        SELECT p.*, CASE WHEN p.notice_type LIKE 'can%' OR p.notice_type = 'veat' THEN 'award' ELSE 'call' END AS stage,
               md5(lower(p.buyer) || '|' || lower(p.title) || '|' ||
                   CASE WHEN p.notice_type LIKE 'can%' OR p.notice_type = 'veat' THEN 'award' ELSE 'call' END) AS tender_key
        FROM approved_procurement_notices p),
    v AS (
        SELECT g.*, first_value(notice_id) OVER w_old AS first_notice_id, count(*) OVER w_all AS versions,
               array_agg(notice_id) OVER w_all AS version_ids,
               row_number() OVER (PARTITION BY tender_key ORDER BY published_at DESC NULLS LAST, id DESC) AS rn
        FROM g
        WINDOW w_old AS (PARTITION BY tender_key ORDER BY published_at NULLS LAST, id
                         ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING),
               w_all AS (PARTITION BY tender_key))
    SELECT v.id, v.notice_id, v.notice_type, v.buyer, v.buyer_group, v.country, v.title, v.cpv_codes, v.value_eur,
           v.currency, v.deadline, v.award_date, v.winner, v.matched, v.url, v.published_at, v.source_id, v.stage,
           v.tender_key, v.first_notice_id, v.versions, v.version_ids, s.reason AS scope_reason, s.rule AS scope_rule
    FROM v JOIN s ON s.notice_id = v.notice_id
    WHERE v.rn = 1 AND s.in_scope;

GRANT SELECT ON procurement_scope, current_procurement_notices TO market_agent, market_api;
