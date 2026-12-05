-- Migration 04 (block 4): documents (news, publications) next to the data fetches.
-- sources gets the fields a document has; chunks gets a keyword index next to the vector index.
ALTER TABLE sources ADD COLUMN IF NOT EXISTS title        text;
ALTER TABLE sources ADD COLUMN IF NOT EXISTS published_at timestamptz;  -- when the publisher dated it
ALTER TABLE sources ADD COLUMN IF NOT EXISTS kind         text;         -- 'data' | 'publication' | 'news'

-- Full-text search: a tsvector is the text broken into normalised words. 'simple' = no
-- language-specific stemming, because the corpus mixes English, French and Dutch.
-- GENERATED ... STORED: Postgres keeps it up to date by itself.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED;
CREATE INDEX IF NOT EXISTS chunks_tsv ON chunks USING gin (tsv);

CREATE INDEX IF NOT EXISTS sources_url ON sources (url);
