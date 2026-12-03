import uuid
from functools import lru_cache

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import UnexpectedResponse

from backend.app.core.settings import get_settings


class KnowledgeIndex:
    """管理端文档共享集合，所有读写均限制知识库范围。"""

    def __init__(self, client=None, embeddings=None):
        settings = get_settings()
        self.collection_name = settings.QDRANT_KNOWLEDGE_COLLECTION
        self.client = client if client is not None else QdrantClient(
            url=settings.QDRANT_URL, api_key=settings.QDRANT_KEY or None, timeout=60)
        self._embeddings = embeddings

    @property
    def embeddings(self):
        if self._embeddings is None:
            from langchain_openai import OpenAIEmbeddings
            settings = get_settings()
            self._embeddings = OpenAIEmbeddings(
                model=settings.KNOWLEDGE_EMBEDDING_MODEL, api_key=settings.EMBEDDING_API_KEY,
                base_url=settings.EMBEDDING_BASE_URL or None, request_timeout=60, max_retries=2,
                check_embedding_ctx_length=False)
        return self._embeddings

    @staticmethod
    def _scope(knowledge_ids, document_ids=None, cities=None):
        conditions = [models.FieldCondition(key="knowledge_id", match=models.MatchAny(any=knowledge_ids))]
        if document_ids is not None:
            conditions.append(models.FieldCondition(key="document_id", match=models.MatchAny(any=document_ids)))
        if cities:
            conditions.append(models.FieldCondition(key="city", match=models.MatchAny(any=cities)))
        return models.Filter(must=conditions)

    def _ensure_collection(self, dimensions):
        if not self.client.collection_exists(self.collection_name):
            try:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=models.VectorParams(size=dimensions, distance=models.Distance.COSINE))
            except UnexpectedResponse as error:
                # 并发首次上传时允许另一个请求已创建集合，不删除或重建现有集合。
                if error.status_code != 409:
                    raise
        collection = self.client.get_collection(self.collection_name)
        vectors = collection.config.params.vectors
        if not isinstance(vectors, models.VectorParams) or vectors.size != dimensions:
            raise ValueError("知识库向量维度与当前模型不一致，请恢复原模型或配置新的知识库集合。")
        for field in ("knowledge_id", "document_id", "city"):
            if field not in collection.payload_schema:
                self.client.create_payload_index(
                    collection_name=self.collection_name, field_name=field,
                    field_schema=models.PayloadSchemaType.KEYWORD, wait=True)

    def replace_document(self, knowledge_id, document_id, city, chunks):
        if not chunks:
            raise ValueError("文档没有可索引的文本块。")
        vectors = []
        for offset in range(0, len(chunks), 10):
            vectors.extend(self.embeddings.embed_documents(chunks[offset:offset + 10]))
        if len(vectors) != len(chunks) or not vectors[0] or any(len(vector) != len(vectors[0]) for vector in vectors):
            raise ValueError("向量模型返回的数量或维度不正确。")
        self._ensure_collection(len(vectors[0]))
        points = [models.PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowledge:{knowledge_id}:{document_id}:{index}")),
            vector=vector, payload={"knowledge_id": knowledge_id, "document_id": document_id,
                                    "city": city, "chunk_index": index, "content": chunk})
            for index, (chunk, vector) in enumerate(zip(chunks, vectors))]
        # 先完成全部向量生成和校验，再替换单份文档；固定点 ID 保证重试不重复。
        self.delete_document(knowledge_id, document_id)
        for offset in range(0, len(points), 64):
            self.client.upsert(collection_name=self.collection_name, points=points[offset:offset + 64], wait=True)

    def search(self, query, knowledge_ids, cities=None, document_ids=None, limit=5):
        if not knowledge_ids or document_ids == [] or not self.client.collection_exists(self.collection_name):
            return []
        return self.client.query_points(
            collection_name=self.collection_name, query=self.embeddings.embed_query(query),
            query_filter=self._scope(knowledge_ids, document_ids, cities), limit=limit,
            with_payload=True, with_vectors=False).points

    def delete_document(self, knowledge_id, document_id):
        if self.client.collection_exists(self.collection_name):
            self.client.delete(collection_name=self.collection_name,
                               points_selector=models.FilterSelector(filter=self._scope([knowledge_id], [document_id])),
                               wait=True)

    def delete_knowledge(self, knowledge_id):
        if self.client.collection_exists(self.collection_name):
            self.client.delete(collection_name=self.collection_name,
                               points_selector=models.FilterSelector(filter=self._scope([knowledge_id])), wait=True)


@lru_cache(maxsize=1)
def get_knowledge_index():
    return KnowledgeIndex()
