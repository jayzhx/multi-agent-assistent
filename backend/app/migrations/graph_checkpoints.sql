-- 完整图状态与节点写入保存在同一检查点行。
CREATE TABLE IF NOT EXISTS graph_checkpoints (
    thread_id TEXT NOT NULL,
    checkpoint_ns TEXT NOT NULL DEFAULT '',
    checkpoint_id TEXT NOT NULL,
    parent_checkpoint_id TEXT,
    checkpoint_type TEXT,
    checkpoint_data BYTEA,
    metadata JSONB NOT NULL DEFAULT '{}',
    pending_writes JSONB NOT NULL DEFAULT '{}',
    format_version SMALLINT NOT NULL DEFAULT 1,
    created_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id),
    CHECK ((checkpoint_type IS NULL) = (checkpoint_data IS NULL))
);
