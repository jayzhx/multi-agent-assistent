ALTER TABLE users ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active';
ALTER TABLE users ADD COLUMN IF NOT EXISTS roles TEXT[] NOT NULL DEFAULT ARRAY['user'];

CREATE TABLE IF NOT EXISTS admin_resources (
    id TEXT PRIMARY KEY,
    resource_type TEXT NOT NULL,
    data JSONB NOT NULL,
    credentials TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_admin_resources_type ON admin_resources(resource_type);
UPDATE admin_resources SET id='agent-' || id WHERE resource_type='agents' AND id NOT LIKE 'agent-%';

CREATE TABLE IF NOT EXISTS admin_documents (
    id TEXT PRIMARY KEY,
    knowledge_id TEXT NOT NULL REFERENCES admin_resources(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    source BYTEA NOT NULL,
    parse_status TEXT NOT NULL DEFAULT 'pending',
    index_status TEXT NOT NULL DEFAULT 'pending',
    error TEXT,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS admin_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES admin_documents(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    chunk_index INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_admin_chunks_document ON admin_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_admin_chunks_text ON admin_chunks USING gin(to_tsvector('simple', content));

CREATE TABLE IF NOT EXISTS admin_audit (
    id BIGSERIAL PRIMARY KEY,
    actor_id BIGINT,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT 'success',
    summary TEXT NOT NULL DEFAULT '',
    before_data JSONB,
    after_data JSONB,
    details JSONB,
    request_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_admin_audit_created ON admin_audit(created_at DESC);
