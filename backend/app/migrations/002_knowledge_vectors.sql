-- 升级已有知识库文档；原始文件和分块不变，历史文档可通过重建补充向量。
ALTER TABLE travel.knowledge_doc ADD COLUMN IF NOT EXISTS city text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS idx_knowledge_doc_knowledge_city ON travel.knowledge_doc USING btree (knowledge_id, city);
