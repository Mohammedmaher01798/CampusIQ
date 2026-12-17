-- CampusIQ PoC schema (PostgreSQL 16 + pgvector)
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id                   SERIAL PRIMARY KEY,
    file                 TEXT UNIQUE NOT NULL,
    title                TEXT NOT NULL,
    doc_type             TEXT,
    allowed_roles        TEXT[] NOT NULL,
    status               TEXT NOT NULL DEFAULT 'active'
                         CHECK (status IN ('active', 'inactive')),
    catalog_years        INT[],
    program              TEXT DEFAULT 'ALL',
    responsible_office   TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_versions (
    id              SERIAL PRIMARY KEY,
    document_id     INT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_label   TEXT,
    checksum        TEXT,
    page_count      INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
    id                SERIAL PRIMARY KEY,
    document_id       INT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_id        INT NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
    page              INT NOT NULL,
    chunk_index       INT NOT NULL,
    text              TEXT NOT NULL,
    section_label     TEXT,
    course_codes      TEXT[] DEFAULT '{}',
    tsv               TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    embedding_minilm  vector(384),
    embedding_bge     vector(768),
    -- copied filter fields, refreshed whenever the document metadata changes
    allowed_roles     TEXT[] NOT NULL,
    status            TEXT NOT NULL,
    program           TEXT,
    catalog_years     INT[],
    UNIQUE (document_id, page, chunk_index)
);

CREATE INDEX IF NOT EXISTS chunks_tsv_gin ON chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS chunks_document_idx ON chunks (document_id);
