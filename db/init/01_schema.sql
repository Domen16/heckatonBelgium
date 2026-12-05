-- market-radar schema (block 1). Runs once, on first `docker compose up`.
-- Three tables:
--   sources : every document we fetched (the evidence)
--   claims  : atomic facts pulled out of sources, APPEND-ONLY, three dates each
--   chunks  : text slices of sources with an embedding, for semantic search

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------- sources
CREATE TABLE sources (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    url           text        NOT NULL,
    publisher     text,                       -- e.g. 'Elia', 'ENTSO-E', 'CREG'
    fetched_at    timestamptz NOT NULL DEFAULT now(),
    content_hash  text        NOT NULL UNIQUE, -- sha256 of the raw bytes: same doc twice = one row
    raw_text      text,                       -- small docs inline ...
    file_path     text,                       -- ... big ones (PDF, CSV) on disk
    CHECK (raw_text IS NOT NULL OR file_path IS NOT NULL)
);

-- ---------------------------------------------------------------- claims
-- A claim is one fact: (subject, predicate, value) + unit, always tied to a source.
-- Three dates on every fact:
--   happened_at  : when it was true in the world   (e.g. the hour the price applied)
--   published_at : when the source said it          (press release date)
--   learned_at   : when WE ingested it              (set by the DB)
-- We never edit a claim. A correction is a NEW row; the old one stays as history.
CREATE TABLE claims (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject       text        NOT NULL,        -- e.g. 'BE day-ahead price'
    predicate     text        NOT NULL,        -- e.g. 'average'
    object_value  text        NOT NULL,        -- value as written in the source
    value_num     numeric,                     -- parsed number, if it is one
    unit          text,                        -- e.g. 'EUR/MWh', 'MW'
    source_id     bigint      NOT NULL REFERENCES sources(id),
    happened_at   timestamptz NOT NULL,
    published_at  timestamptz,                 -- some sources have no date
    learned_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX claims_subject_time ON claims (subject, predicate, happened_at DESC, learned_at DESC);

-- Append-only guard: any UPDATE, DELETE or TRUNCATE on claims raises an error.
-- (A trigger works even for the table owner; REVOKE alone would not stop the owner.)
CREATE FUNCTION claims_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'claims is append-only: % is not allowed. Insert a correcting claim instead.', TG_OP;
END $$;

CREATE TRIGGER claims_no_update_delete
    BEFORE UPDATE OR DELETE ON claims
    FOR EACH ROW EXECUTE FUNCTION claims_append_only();

CREATE TRIGGER claims_no_truncate
    BEFORE TRUNCATE ON claims
    FOR EACH STATEMENT EXECUTE FUNCTION claims_append_only();

-- ---------------------------------------------------------------- chunks
-- 1024 dims must match the embedding model chosen in block 3 (see .env.example).
CREATE TABLE chunks (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id     bigint      NOT NULL REFERENCES sources(id),
    chunk_index   int         NOT NULL DEFAULT 0, -- position inside the source
    text          text        NOT NULL,
    embedding     vector(1024),
    published_at  timestamptz,
    learned_at    timestamptz NOT NULL DEFAULT now()
);

-- HNSW = graph index for fast approximate nearest-neighbour search (cosine distance, `<=>`).
CREATE INDEX chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_source ON chunks (source_id);

-- ---------------------------------------------------------------- helper
-- "What was the latest value of each fact, as known on date X?"
-- Only claims that had happened AND that we had learned by X count.
-- If two rows describe the same moment, the later-learned one (the correction) wins.
CREATE FUNCTION claims_as_of(as_of timestamptz)
RETURNS SETOF claims LANGUAGE sql STABLE AS $$
    SELECT DISTINCT ON (subject, predicate) *
    FROM claims
    WHERE happened_at <= as_of
      AND learned_at  <= as_of
    ORDER BY subject, predicate, happened_at DESC, learned_at DESC;
$$;
