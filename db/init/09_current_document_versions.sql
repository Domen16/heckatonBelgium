-- Migration 09: documents are versioned by URL; the agent searches only the CURRENT version.
--
-- When a document's text changes (the publisher edited it, or our extraction changed),
-- the collector stores a new sources row + new chunks and keeps the old ones (history).
-- Search must not return both versions, so approved_chunks keeps only chunks from the
-- most recently fetched version of each URL. Data fetches (Elia) are unaffected: each
-- day has its own URL, and revised values are handled by the claims history.

CREATE OR REPLACE VIEW current_document_sources AS
    SELECT DISTINCT ON (url) id
    FROM sources
    ORDER BY url, fetched_at DESC, id DESC;

CREATE OR REPLACE VIEW approved_chunks AS
    SELECT ch.* FROM chunks ch
    WHERE ch.source_id IN (SELECT id FROM approved_sources)
      AND ch.source_id IN (SELECT id FROM current_document_sources);
